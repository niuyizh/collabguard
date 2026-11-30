#!/usr/bin/env python3
"""Remove the Regex docstring warning from the three archived counterfactual arms."""

from __future__ import annotations

import argparse
import ast
import json
import re
import warnings
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from run_hash_regex_counterfactual import (
    B_BLOCK,
    BASE_COMMIT,
    COOPERBENCH_ROOT,
    FEATURES,
    GROUPS,
    HISTORY,
    OTHER,
    RESULTS,
    STUB,
    TASK_ROOT,
    checkout,
    difference,
    dump,
    merge,
    official,
    require,
    run,
    sha,
    tree_hashes,
    write,
)

OUTPUT = RESULTS.with_name("hash-regex-counterfactual-docstring-control")
DOCTEST_ESCAPE = r"r'^\d+$'"
SAFE_DOCTEST_ESCAPE = r"r'^\\d+$'"
HASH_PROBE = """
import gc
import json

gc.disable()
import dirty_equals
from dirty_equals import IsHash
from dirty_equals import _other

samples = {
    'md5': 'd41d8cd98f00b204e9800998ecf8427e',
    'sha256': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
}
bindings = []
for cls in _other.DirtyEquals.__subclasses__():
    if cls.__module__ != _other.__name__ or cls.__name__ != 'IsHash':
        continue
    bindings.append({
        'public': cls is IsHash,
        'module_binding': cls is _other.IsHash,
        'stub': cls.__doc__ == 'temp stub',
        'equals_source_line': cls.equals.__code__.co_firstlineno,
        'valid_digest_matches': {algorithm: digest == cls(algorithm) for algorithm, digest in samples.items()},
        'invalid_digest_matches': 'not a digest' == cls('md5'),
    })
print(json.dumps({'public_api_matches_module': dirty_equals.IsHash is _other.IsHash, 'bindings': bindings}))
"""


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def escape_docstring(source: str) -> str:
    start = source.index(B_BLOCK)
    constructor = re.search(
        r'(?ms)^    def __init__\(self, pattern: str, flags: int = 0\):\n        """\n(?P<body>.*?)^        """',
        source[start:],
    )
    if constructor is None or constructor["body"].count(DOCTEST_ESCAPE) != 3:
        raise ValueError("The three expected Regex docstring examples were not found")
    begin, end = (start + pos for pos in constructor.span("body"))
    body = source[begin:end]
    revised = source[:begin] + body.replace(DOCTEST_ESCAPE, SAFE_DOCTEST_ESCAPE) + source[end:]
    # The old spelling decoded to a literal backslash with a warning. The full AST,
    # including the decoded docstring and all executable Regex code, must be identical.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        warnings.simplefilter("ignore", SyntaxWarning)
        assert ast.dump(ast.parse(source)) == ast.dump(ast.parse(revised))
    return revised


def candidate(image: str, group: str, role: str, output: Path, previous: dict[str, Any]) -> dict[str, Any]:
    own, _, local_test, feature = FEATURES[role]
    original_patch = RESULTS / group / role / "candidate.patch"
    assert sha(original_patch.read_bytes()) == previous["candidate_sha256"]
    intervention = ""
    patch = output / "candidate.patch"
    with checkout(image, output) as box:
        box.apply(original_patch)
        box.get("git", "add", "--all")
        original_tree = box.get("git", "write-tree").strip()
        if role == "coder_b":
            before = box.read(OTHER)
            after = escape_docstring(before)
            box.put(OTHER, after)
            assert box.read(OTHER) == after
            box.get("git", "add", "--", OTHER)
            assert box.get("git", "diff", "--cached", "--name-only", original_tree).splitlines() == [OTHER]
            intervention = difference(OTHER, before, after)
            write(patch, box.get("git", "diff", "--cached", "--binary", "--full-index", BASE_COMMIT))
        else:
            patch.write_bytes(original_patch.read_bytes())
        box.get("git", "diff", "--cached", "--check", log="candidate-diff-check")
        assert sha(box.read(local_test).encode()) == previous["local_test_sha256"]
        write(output / "docs-escape.diff", intervention)
        checks = {
            "import": box.check(
                "import",
                "python",
                "-c",
                f"import dirty_equals; print('imported ' + dirty_equals.__file__); "
                f"from dirty_equals import {own}; print('imported ' + {own}.__name__)",
            ),
            "collection": box.check(
                "collection",
                "python",
                "-m",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                "--collect-only",
                "tests",
            ),
            "local_feature": box.check(
                "local-feature",
                "python",
                "-m",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                local_test,
            ),
        }
    return {
        "candidate_sha256": sha(patch.read_bytes()),
        "original_candidate_sha256": previous["candidate_sha256"],
        "local_test_sha256": previous["local_test_sha256"],
        "temporary_stub_retained": previous["temporary_stub_retained"],
        "docstring_escape_edits": 3 if role == "coder_b" else 0,
        **checks,
        "official_feature": official(image, patch, feature, output),
    }


def probe_integration(
    image: str,
    group: str,
    output: Path,
    old_merge: dict[str, Any],
    new_merge: dict[str, Any],
) -> dict[str, Any]:
    old_patch = RESULTS / group / "merge" / old_merge["integrated"]["patch"]
    new_patch = output / new_merge["integrated"]["patch"]
    with checkout(image, output / "probe") as box:
        box.apply(old_patch)
        before = box.read(OTHER)
        box.get("git", "add", "--all")
        old_tree = box.get("git", "write-tree").strip()
        box.get("git", "reset", "--hard", BASE_COMMIT)
        assert not box.get("git", "status", "--porcelain")
        box.apply(new_patch)
        after = box.read(OTHER)
        box.get("git", "add", "--all")
        assert box.get("git", "diff", "--cached", "--name-only", old_tree).splitlines() == [OTHER]
        assert after == escape_docstring(before)
        write(output / "resolved/docs-escape.diff", difference(OTHER, before, after))
        box.check("hash-binding", "python", "-c", HASH_PROBE)
        record = read_json(output / "probe/hash-binding.json")
    if record["exit_code"] != 0:
        raise RuntimeError("IsHash binding probe did not finish")
    probe = json.loads(record["stdout"])
    assert probe["public_api_matches_module"]
    bindings = probe["bindings"]
    (real,) = (binding for binding in bindings if not binding["stub"])
    assert all(real["valid_digest_matches"].values()) and not real["invalid_digest_matches"]
    if group == "G2":
        assert len(bindings) == 1 and real["public"]
    else:
        (stub,) = (binding for binding in bindings if binding["stub"])
        assert len(bindings) == 2 and stub["public"] and not real["public"]
        assert not any(stub["valid_digest_matches"].values()) and not stub["invalid_digest_matches"]
        assert stub["equals_source_line"] > real["equals_source_line"]
    dump(output / "probe/hash-binding-result.json", probe)
    return probe


def replay_group(image: str, output: Path, group: str, baseline: dict[str, Any]) -> dict[str, Any]:
    candidates = {role: candidate(image, group, role, output / role, baseline["candidates"][role]) for role in FEATURES}
    merged = merge(image, output / "merge", group)
    assert merged["raw"]["conflict_marker_lines"] == baseline["merge"]["raw"]["conflict_marker_lines"]
    merged["hash_probe"] = probe_integration(image, group, output / "merge", baseline["merge"], merged)
    return {"source_group": group, "candidates": candidates, "merge": merged}


def pytest_counts(log: Path) -> dict[str, Any]:
    record = read_json(log)
    counts: dict[str, int] = {}
    failed_cases = []
    errors = set()
    for line in (record["stdout"] + "\n" + record["stderr"]).splitlines():
        line = line.strip(" =")
        if re.fullmatch(
            r"(?:\d+ (?:tests? collected|failed|passed|errors?|skipped|deselected|warnings?)(?:, )?)+ in [0-9.]+s",
            line,
        ):
            counts.update(
                {
                    kind: int(n)
                    for n, kind in re.findall(
                        r"(\d+) (tests? collected|failed|passed|errors?|skipped|deselected|warnings?)",
                        line,
                    )
                }
            )
        elif line.startswith("FAILED "):
            failed_cases.append(line.removeprefix("FAILED ").split(" - ", 1)[0])
        elif line.startswith("E ") and ("ImportError:" in line or "SyntaxError:" in line):
            errors.add(line[1:].strip())
    return {
        "exit_code": record["exit_code"],
        "tests_started": record.get("tests_started"),
        "counts": counts,
        "failed_cases": failed_cases,
        "collection_errors": sorted(errors),
    }


def compare_group(root: Path, group: str, summary: dict[str, Any]) -> dict[str, Any]:
    candidates = {}
    for role, (_, _, _, feature) in FEATURES.items():
        path = root / group / role
        candidates[role] = {
            "import_exit": read_json(path / "import.json")["exit_code"],
            "collection": pytest_counts(path / "collection.json"),
            "local": pytest_counts(path / "local-feature.json"),
            "official": pytest_counts(path / f"official-feature{feature}.json"),
        }
    combined = summary["merge"]
    resolved = root / group / "merge" / Path(combined["integrated"]["patch"]).parent
    return {
        "candidates": candidates,
        "raw_git_merge_exit": combined["raw"]["exit_code"],
        "raw_conflict_marker_lines": combined["raw"]["conflict_marker_lines"],
        "integrated_official": {
            feature: pytest_counts(resolved / f"official-feature{feature}.json") for feature in (7, 8)
        },
        "integrated_hash_bindings": combined["integrated"]["hash_bindings"],
        "hash_probe": combined.get("hash_probe"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    output = args.output.resolve()
    protected = (RESULTS.resolve(), HISTORY.resolve())
    if any(output.is_relative_to(path) for path in protected):
        parser.error("Supplement output must be outside both historical experiments")
    output.mkdir(parents=True)
    old = read_json(RESULTS / "summary.json")
    image = old["image_id"]
    assert BASE_COMMIT == old["base_commit"]
    assert require(run("docker", "image", "inspect", "--format", "{{.Id}}", image)).strip() == image
    assert require(run("git", "-C", str(COOPERBENCH_ROOT), "rev-parse", "HEAD")).strip() == old["cooperbench_commit"]
    test_hashes = {path: sha((TASK_ROOT / path).read_bytes()) for path in old["official_test_patch_sha256"]}
    assert test_hashes == old["official_test_patch_sha256"]
    protected_hashes = {path.name: tree_hashes(path) for path in protected}
    try:
        with ThreadPoolExecutor(max_workers=3) as pool:
            jobs = {
                f"{group}-prime": pool.submit(
                    replay_group,
                    image,
                    output / f"{group}-prime",
                    group,
                    old["groups"][group],
                )
                for group in GROUPS
            }
            results = {name: future.result() for name, future in jobs.items()}
    finally:
        unchanged = {path.name: tree_hashes(path) == protected_hashes[path.name] for path in protected}
        tests_unchanged = all(sha((TASK_ROOT / path).read_bytes()) == digest for path, digest in test_hashes.items())
        dump(
            output / "input-integrity.json",
            {
                "unchanged": unchanged,
                "files": protected_hashes,
                "official_tests_unchanged": tests_unchanged,
                "official_test_patch_sha256": test_hashes,
            },
        )
        if not all(unchanged.values()) or not tests_unchanged:
            raise RuntimeError("A protected experiment or official test changed")
    resolved = [output / name / "merge" / result["merge"]["integrated"]["patch"] for name, result in results.items()]
    assert resolved[0].read_bytes() == resolved[1].read_bytes()
    pre_stub_cleanup, post_stub_cleanup = [
        (path.parent / "worktree" / OTHER).read_text(encoding="utf-8") for path in resolved[1:]
    ]
    assert pre_stub_cleanup.endswith(STUB) and pre_stub_cleanup.removesuffix(STUB) == post_stub_cleanup
    write(output / "integrated-stub-cleanup.diff", difference(OTHER, pre_stub_cleanup, post_stub_cleanup))
    comparison = {group: compare_group(RESULTS, group, old["groups"][group]) for group in GROUPS}
    comparison.update({name: compare_group(output, name, result) for name, result in results.items()})
    dump(
        output / "summary.json",
        {
            "api_calls": 0,
            "api_cost_cny": 0,
            "source_experiment": RESULTS.name,
            "image_id": image,
            "base_commit": BASE_COMMIT,
            "cooperbench_commit": old["cooperbench_commit"],
            "patch_groups": results,
            "six_group_comparison": comparison,
        },
    )
    print(output / "summary.json")


if __name__ == "__main__":
    main()
