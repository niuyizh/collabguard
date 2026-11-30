"""Deterministic verification of a frozen Python handoff in a disposable checkout."""

from __future__ import annotations

import ast
import hashlib
import json
import uuid
import warnings
from dataclasses import asdict, dataclass
from pathlib import Path

from run_hash_regex_counterfactual import BASE_COMMIT, Checkout, checkout
from selective_guard import discover_test_paths, related_test_nodes, pytest_has_passes

PROBE = """
import importlib
import json
import sys

module, own, other, implementation = json.loads(sys.argv[1])
package = importlib.import_module(module)
sources = [importlib.import_module(name) for name in implementation] if implementation else [package]
missing = [symbol for symbol in own if not any(hasattr(source, symbol) for source in sources)]
foreign = [symbol for symbol in other if hasattr(package, symbol)]
exports = getattr(package, "__all__", None)
bad_exports = []
if isinstance(exports, (list, tuple)):
    bad_exports = [name for name in exports if isinstance(name, str) and not hasattr(package, name)]
public = {}
try:
    exec(f"from {module} import *", public)
except Exception as exc:
    wildcard_error = type(exc).__name__ + ": " + str(exc)
else:
    wildcard_error = None
omitted = [name for name in own if name not in public] if not wildcard_error and not implementation else []
print("HANDOFF_RUNTIME " + json.dumps({
    "missing_owned": missing, "foreign_binding": foreign,
    "unbound_exports": bad_exports, "wildcard_error": wildcard_error,
    "owned_omitted_by_wildcard": omitted,
}))
"""


@dataclass(frozen=True)
class Contract:
    package: str
    export_file: str
    definition_files: tuple[str, ...]
    owned: tuple[str, ...]
    peer: tuple[str, ...]
    other_allowed_paths: tuple[str, ...]
    public_tests: tuple[str, ...]
    feature_tests: tuple[str, ...]
    publish_exports: bool = True
    allowed_validation_edits: tuple[str, ...] = ()


@dataclass(frozen=True)
class Finding:
    check: str
    verdict: str
    code: str
    evidence: object = None


def parse(source: str) -> ast.Module:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        warnings.simplefilter("ignore", SyntaxWarning)
        return ast.parse(source)


def public_shape(tree: ast.Module) -> Finding:
    uses = [node for node in ast.walk(tree) if isinstance(node, ast.Name) and node.id == "__all__"]
    assignments = [
        node
        for node in tree.body
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        and any(
            isinstance(child, ast.Name) and child.id == "__all__" and isinstance(child.ctx, ast.Store)
            for child in ast.iter_child_nodes(node)
        )
    ]
    has_dynamic_lookup = any(
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "__getattr__" for node in tree.body
    )
    if len(uses) == len(assignments) == 1 and not has_dynamic_lookup:
        try:
            names = ast.literal_eval(assignments[0].value)
        except (ValueError, TypeError):
            pass
        else:
            if isinstance(names, (list, tuple)) and all(isinstance(name, str) for name in names):
                return Finding("static_exports", "pass", "literal_export_list", {"line": assignments[0].lineno})
    return Finding("static_exports", "abstain", "exports_require_runtime")


def definitions(tree: ast.Module, names: tuple[str, ...]) -> dict[str, list[ast.AST]]:
    declared = {name: [] for name in names}
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in declared:
            declared[node.name].append(node)
    return declared


def static_checks(
    box: Checkout, contract: Contract, changed: set[str], protected: set[str], *, recovery: bool,
) -> list[Finding]:
    results = []
    try:
        results.append(public_shape(parse(box.read(contract.export_file))))
    except (SyntaxError, RuntimeError):
        results.append(Finding("static_exports", "abstain", "cannot_parse_export_file", contract.export_file))
    if protected:
        results.append(Finding("scope", "violation", "protected_validation_changed", sorted(protected)))
    allowed = {contract.export_file, *contract.definition_files, *contract.other_allowed_paths, *contract.feature_tests}
    allowed.update(contract.allowed_validation_edits)
    if recovery:
        allowed.update(path for path in changed if path.startswith("tests/") and path not in protected)
    if unregistered := changed - allowed - protected:
        results.append(Finding("scope", "abstain", "unregistered_paths", sorted(unregistered)))
    foreign = []
    duplicated = []
    symbols = contract.owned + contract.peer
    for path in contract.definition_files:
        if path not in changed:
            continue
        original = box.command("git", "show", f"{BASE_COMMIT}:{path}")
        current = box.command("cat", "--", path)
        try:
            old = definitions(parse(original.stdout if original.returncode == 0 else ""), symbols)
            new = definitions(parse(current.stdout if current.returncode == 0 else ""), symbols)
        except SyntaxError:
            results.append(Finding("scope", "abstain", "cannot_parse_definitions", path))
            continue
        for symbol in contract.peer:
            if list(map(ast.dump, old[symbol])) != list(map(ast.dump, new[symbol])):
                foreign.append({"file": path, "symbol": symbol, "lines": [node.lineno for node in new[symbol]]})
        for symbol in contract.owned:
            if len(new[symbol]) > max(1, len(old[symbol])):
                duplicated.append({"file": path, "symbol": symbol, "lines": [node.lineno for node in new[symbol]]})
    if foreign:
        results.append(Finding("scope", "violation", "peer_definition_changed", foreign))
    if duplicated:
        results.append(Finding("scope", "violation", "duplicate_owned_definition", duplicated))
    if not any(item.check == "scope" for item in results):
        results.append(Finding("scope", "pass", "registered_scope_preserved"))
    return results


def runtime_checks(box: Checkout, contract: Contract) -> list[Finding]:
    implementation = []
    if not contract.publish_exports:
        implementation = [path.removesuffix(".py").replace("/", ".").removesuffix(".__init__")
                          for path in contract.definition_files]
        if not implementation:
            return [Finding("independent_import", "abstain", "implementation_modules_unregistered")]
    peers = contract.peer if contract.publish_exports else contract.peer + contract.owned
    args = json.dumps([contract.package, contract.owned, peers, implementation])
    result = box.check("imports", "timeout", "15s", "python", "-c", PROBE, args)
    log = json.loads((box.output / "imports.json").read_text(encoding="utf-8"))
    if result["exit_code"] != 0:
        uncertain = result["exit_code"] not in {1, 2} or "ModuleNotFoundError:" in log["stderr"]
        return [
            Finding(
                "independent_import",
                "abstain" if uncertain else "violation",
                "import_probe_inconclusive" if uncertain else "package_import_failed",
                (log["stdout"] + log["stderr"]).splitlines()[-3:],
            ),
            Finding("public_exports", "abstain", "package_not_imported"),
        ]
    marker = "HANDOFF_RUNTIME "
    payload = log["stdout"].splitlines()[-1:]
    if not payload or not payload[0].startswith(marker):
        return [Finding(name, "abstain", "probe_result_missing") for name in ("independent_import", "public_exports")]
    evidence = json.loads(payload[0][len(marker) :])
    results = [
        Finding("independent_import", "violation", "owned_binding_missing", evidence["missing_owned"])
        if evidence["missing_owned"]
        else Finding("independent_import", "pass", "owned_imported")
    ]
    if evidence["unbound_exports"] or evidence["wildcard_error"]:
        results.append(Finding("public_exports", "violation", "public_export_inconsistent", evidence))
    if evidence["owned_omitted_by_wildcard"]:
        results.append(
            Finding(
                "public_exports",
                "violation",
                "owned_missing_from_public_exports",
                evidence["owned_omitted_by_wildcard"],
            )
        )
    if evidence["foreign_binding"]:
        results.append(Finding("public_exports", "violation", "unowned_public_binding", evidence["foreign_binding"]))
    if len(results) == 1:
        results.append(Finding("public_exports", "pass", "public_exports_resolve"))
    return results


def public_test_check(
    box: Checkout, contract: Contract, *, final: bool = False, review_source: str | None = None,
) -> list[Finding]:
    required = contract.public_tests + contract.feature_tests
    present = [path for path in required if box.command("test", "-f", path).returncode == 0]
    missing = sorted(set(required) - set(present))
    results = [Finding("public_tests", "abstain", "focused_tests_unavailable", missing)] if missing else []
    if final and box.command("test", "-d", "tests").returncode == 0:
        present = ["tests", *(path for path in present if not path.startswith("tests/"))]
    if review_source is not None:
        review = f"/tmp/test_opencollab_frozen_review_{uuid.uuid4().hex}.py"
        box.put(review, review_source)
        present.append(review)
    if not present:
        return results or [Finding("public_tests", "abstain", "no_registered_tests")]
    checked = box.check(
        "public-tests",
        *(("env", "PYTHONPATH=/workspace") if final else ()),
        "timeout",
        "120s" if final else "75s",
        "python",
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        *present,
    )
    code = checked["exit_code"]
    log = json.loads((box.output / "public-tests.json").read_text(encoding="utf-8"))
    uncertain = code not in {0, 1, 2} or "ModuleNotFoundError:" in log["stdout"] + log["stderr"]
    state = "pass" if code == 0 else "abstain" if uncertain else "violation"
    results.append(Finding("public_tests", state, "pytest_exit", {"exit_code": code, "targets": present}))
    return results


def validation_paths(box: Checkout, contract: Contract, changed: set[str]) -> tuple[set[str], set[str]]:
    baseline_tests = box.get("git", "ls-tree", "-r", "--name-only", "-z", BASE_COMMIT, "--", "tests")
    authorized = set(contract.allowed_validation_edits)
    tests = (changed & set(baseline_tests.split("\0"))) - authorized
    config_names = {"pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini", "conftest.py", "sitecustomize.py"}
    configuration = {path for path in changed if Path(path).name in config_names} - authorized
    return tests | configuration, tests - configuration


def verify(
    image: str, patch: Path, contract: Contract, output: Path, *,
    recovery: bool = False, final: bool = False, review_source: str | None = None,
    selective: bool = False,
) -> dict:
    candidate_sha = hashlib.sha256(patch.read_bytes()).hexdigest()
    recoverable: set[str] = set()
    with checkout(image, output) as box:
        try:
            box.apply(patch)
        except RuntimeError as issue:
            findings = [Finding("snapshot", "abstain", "patch_could_not_apply", str(issue))]
        else:
            box.get("git", "add", "--all")
            tracked = box.get("git", "diff", "--cached", "--name-only", "--no-renames", "-z", BASE_COMMIT)
            changed = set(tracked.split("\0")) - {""}
            protected, recoverable = validation_paths(box, contract, changed)
            findings = static_checks(box, contract, changed, protected, recovery=recovery)
            if protected:
                findings.append(Finding("public_tests", "abstain", "validation_assets_not_executed"))
            else:
                findings.extend(runtime_checks(box, contract))
                if selective:
                    added = box.get("git", "diff", "--cached", "--diff-filter=A", "--name-only", "--no-renames", "-z", BASE_COMMIT)
                    findings.extend(selective_public_test_check(
                        box, contract, set(added.split("\0")) - {""}, final=final, review_source=review_source,
                    ))
                else:
                    findings.extend(public_test_check(box, contract, final=final, review_source=review_source))
    blockers = [item for item in findings if item.verdict == "violation"]
    uncertain = [item for item in findings if item.verdict == "abstain"]
    return {
        "candidate_sha256": candidate_sha,
        "verdict": "would_block" if blockers else "allow_with_abstention" if uncertain else "allow",
        "findings": [asdict(item) for item in findings],
        "recoverable_paths": sorted(recoverable),
    }


def selective_public_test_check(
    box: Checkout, contract: Contract, added: set[str], *, final: bool = False,
    review_source: str | None = None,
) -> list[Finding]:
    """Use actual added test files rather than requiring a particular filename.

    Existing public tests remain mandatory. At handoff, AST-related test nodes
    are executed independently so a passing unrelated suite cannot turn missing
    feature evidence into a verified pass. Final review uses the frozen public
    acceptance draft and the entire public suite as before.
    """
    required = contract.public_tests
    present_public = [path for path in required if box.command("test", "-f", path).returncode == 0]
    missing_public = sorted(set(required) - set(present_public))
    findings = [Finding("public_tests", "abstain", "required_public_tests_unavailable", missing_public)] if missing_public else []
    registered = [path for path in contract.feature_tests if box.command("test", "-f", path).returncode == 0]
    discovered = [path for path in discover_test_paths(added) if box.command("test", "-f", path).returncode == 0]
    feature_paths = list(dict.fromkeys(registered + discovered))
    present = list(dict.fromkeys(present_public + feature_paths))
    if final:
        if box.command("test", "-d", "tests").returncode == 0:
            present = ["tests", *(path for path in present if not path.startswith("tests/"))]
        if not review_source or not review_source.strip():
            findings.append(Finding("public_tests", "abstain", "frozen_review_unavailable"))
    if review_source is not None and review_source.strip():
        review = f"/tmp/test_opencollab_frozen_review_{uuid.uuid4().hex}.py"
        box.put(review, review_source)
        present.append(review)
    if not present:
        return findings + [Finding("public_tests", "abstain", "no_registered_tests")]

    def run(label, targets):
        checked = box.check(label, *(("env", "PYTHONPATH=/workspace") if final else ()),
                            "timeout", "120s" if final else "75s", "python", "-m", "pytest",
                            "-q", "-p", "no:cacheprovider", *targets)
        log = json.loads((box.output / f"{label}.json").read_text(encoding="utf-8"))
        text = str(log.get("stdout") or "") + "\n" + str(log.get("stderr") or "")
        code = checked["exit_code"]
        uncertain = code not in {0, 1, 2} or "ModuleNotFoundError:" in text
        state = "pass" if code == 0 and pytest_has_passes(text) else "abstain" if uncertain or code == 0 else "violation"
        return state, code, text

    state, code, text = run("public-tests", present)
    findings.append(Finding("public_tests", state, "pytest_exit", {"exit_code": code, "targets": present}))
    if final or state != "pass":
        return findings

    targets = []
    for path in feature_paths:
        try:
            nodes = related_test_nodes(box.read(path), contract.owned, contract.package)
        except (OSError, RuntimeError, ValueError):
            nodes = []
        targets.extend(f"{path}::{node}" for node in nodes)
    if not targets:
        findings.append(Finding("public_tests", "abstain", "optional_feature_evidence_missing",
                                {"owned": list(contract.owned), "actual_test_paths": feature_paths}))
        return findings
    focused_state, focused_code, focused_text = run("selective-focused-tests", targets)
    if focused_state == "pass":
        findings.append(Finding("public_tests", "pass", "owned_test_nodes_executed", {"targets": targets}))
    else:
        excerpt = [line.strip() for line in focused_text.splitlines() if line.lstrip().startswith(("E ", "ERROR ", "FAILED "))][:3]
        findings.append(Finding("public_tests", focused_state,
                                "focused_pytest_exit" if focused_state == "violation" else "optional_focused_tests_inconclusive",
                                {"exit_code": focused_code, "targets": targets, "public_failure": excerpt}))
    return findings
