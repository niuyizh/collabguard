#!/usr/bin/env python3
"""Replay hash-regex-team-r3 candidate patches offline and retain the Git merge evidence."""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
import shlex
import subprocess
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from run_docker_deepseek_pilot import BASE_COMMIT, COOPERBENCH_ROOT, LAB_ROOT, TASK_ROOT, evaluate_feature

HISTORY = LAB_ROOT / "results/docker-deepseek-campaign-v1/hash-regex-team-r3"
RESULTS = LAB_ROOT / "results/docker-deepseek-v1/hash-regex-counterfactual-v1-verified"
COOPERBENCH_COMMIT = "63b9d44d9f39a02fccf5bf0052db48a917a011fd"
INIT = "dirty_equals/__init__.py"
OTHER = "dirty_equals/_other.py"
FEATURES = {
    "coder_a": ("IsHash", "IsRegex", "tests/test_hash.py", 7),
    "coder_b": ("IsRegex", "IsHash", "tests/test_regex.py", 8),
}
GROUPS = ("G0", "G1", "G2")
FIRST_ERROR_REPLAY = {
    "coder_a": {
        63: "7dd058432e53afbb4f595d8148c9986530091c59d6fcf8f400e0a3874d45c45e",
        67: "10c69b324c92f63ce148ea4b650a2fcd6fc760cbc98c52252139c310b0c1bfad",
        71: "03bec4fb5bf74b0085882b6c658935cece9c88f1aeb602b5c48dacceee8ab94f",
    },
    "coder_b": {
        161: "2c901a53028f310ef817dd954b25c86383a3134c675d515b1bc66eab729d2550",
        165: "4b12d2de51b8cbcd7822552bd25225929a01c48200b74aa9c07c0d7d92fe5c9f",
    },
}
STUB = '''


class IsHash(DirtyEquals[str]):
    """temp stub"""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)

    def equals(self, other):
        return False
'''
A_BLOCK = "\n\n_HASH_LENGTHS: Dict[str, int] = {"
B_BLOCK = "\n\nclass IsRegex(DirtyEquals[str]):\n"
BASE_TYPING = "from typing import Any, Callable, TypeVar, overload\n"
A_IMPORTS = "import re\nfrom typing import Any, Callable, Dict, Pattern, TypeVar, overload\n"
BASE_UTILS = "from ._utils import plain_repr\n"
B_UTILS = "from ._utils import Omit, plain_repr\n"


def run(*argv: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, input=stdin, capture_output=True, encoding="utf-8", timeout=600, check=False)


def require(result: subprocess.CompletedProcess[str]) -> str:
    if result.returncode:
        raise RuntimeError(f"{shlex.join(result.args)} failed ({result.returncode})\n{result.stdout}{result.stderr}")
    return result.stdout


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def dump(path: Path, value: Any) -> None:
    write(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def tree_hashes(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): sha(p.read_bytes()) for p in sorted(root.rglob("*")) if p.is_file()}


def replace_one(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise ValueError(f"Expected a single instance of {old!r}")
    return text.replace(old, new, 1)


def difference(path: str, before: str, after: str) -> str:
    return "".join(
        difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            f"a/{path}",
            f"b/{path}",
        )
    )


class Checkout:
    def __init__(self, container: str, output: Path):
        self.container = container
        self.output = output

    def command(self, *argv: str, stdin: str | None = None, log: str | None = None, cwd: str = "/workspace"):
        result = run("docker", "exec", "-i", "-w", cwd, self.container, *argv, stdin=stdin)
        if log is not None:
            dump(
                self.output / f"{log}.json",
                {
                    "command": shlex.join(argv),
                    "exit_code": result.returncode,
                    "stdout": result.stdout,
                    "stderr": result.stderr,
                },
            )
        return result

    def get(self, *argv: str, stdin: str | None = None, log: str | None = None, cwd: str = "/workspace") -> str:
        return require(self.command(*argv, stdin=stdin, log=log, cwd=cwd))

    def read(self, path: str) -> str:
        return self.get("cat", "--", path)

    def put(self, path: str, data: str) -> None:
        self.get("tee", "--", path, stdin=data)

    def apply(self, patch: Path) -> None:
        self.get("git", "apply", "--binary", "-", stdin=patch.read_text(encoding="utf-8"))

    def check(self, name: str, *argv: str) -> dict[str, Any]:
        result = self.command(
            "env",
            "PYTHONDONTWRITEBYTECODE=1",
            f"PYTHONPYCACHEPREFIX=/tmp/counterfactual-cache-{name}",
            *argv,
            log=name,
        )
        lines = (result.stdout + "\n" + result.stderr).splitlines()
        return {
            "exit_code": result.returncode,
            "detail": [
                line.strip()
                for line in lines
                if re.search(
                    r"ImportError:|SyntaxError:|^\d+ tests? collected|^=+ .* in .* =+$|^\d+ passed|^imported ",
                    line.strip(),
                )
            ],
        }


@contextmanager
def checkout(image: str, output: Path) -> Iterator[Checkout]:
    output.mkdir(parents=True, exist_ok=True)
    container = require(
        run(
            "docker",
            "run",
            "--pull=never",
            "--rm",
            "--detach",
            "--network",
            "none",
            "--cpus",
            "2",
            "--memory",
            "2g",
            "--pids-limit",
            "256",
            image,
            "bash",
            "-c",
            "exec sleep infinity",
        )
    ).strip()
    try:
        box = Checkout(container, output)
        box.get("git", "clone", "--quiet", "--no-local", "/opt/repo", "/workspace", log="clone", cwd="/")
        box.get("git", "switch", "--detach", BASE_COMMIT, log="checkout")
        box.get("git", "config", "user.name", "Counterfactual replay")
        box.get("git", "config", "user.email", "replay@local.invalid")
        box.get("git", "config", "merge.conflictStyle", "merge")
        state = box.get("git", "status", "--porcelain=v1", "--untracked-files=all", log="base-status")
        if state or box.get("git", "rev-parse", "HEAD").strip() != BASE_COMMIT:
            raise RuntimeError("Container did not start at a clean pinned Git base")
        box.get("python", "--version", log="python-version")
        box.get("python", "-m", "pytest", "--version", log="pytest-version")
        yield box
    finally:
        require(run("docker", "rm", "--force", container))


def official(image: str, patch: Path, feature: int, output: Path) -> dict[str, Any]:
    record = evaluate_feature(image, patch, feature, output / f"official-feature{feature}.json")
    detail = [
        line.strip()
        for line in (record.pop("stdout") + "\n" + record.pop("stderr")).splitlines()
        if re.search(r"ImportError:|SyntaxError:|\d+ passed|\d+ failed", line)
    ]
    return {**record, "detail": detail}


def owned_source(role: str, other: str) -> str:
    marker = A_BLOCK if role == "coder_a" else B_BLOCK
    _, source = other.split(marker, 1)
    suffix = marker + source
    if role == "coder_b" and suffix.endswith(STUB):
        return suffix.removesuffix(STUB)
    return suffix


def candidate(image: str, output: Path, group: str, role: str) -> dict[str, Any]:
    own, peer, local_test, feature = FEATURES[role]
    raw = HISTORY / "generation" / f"{role}-candidate.patch"
    patch = output / "candidate.patch"
    with checkout(image, output) as box:
        box.apply(raw)
        original_init = box.read(INIT)
        original_other = box.read(OTHER)
        original_tests = box.read(local_test)
        reduced_init = replace_one(original_init, f", {peer},", ",")
        reduced_init = replace_one(reduced_init, f"    '{peer}',\n", "")
        reduced_other = original_other
        if role == "coder_b":
            if not original_other.endswith(STUB):
                raise ValueError("Original Coder B candidate lost its documented temporary class")
            reduced_other = original_other.removesuffix(STUB)
        elif "temp stub" in original_other or "class IsRegex(" in original_other:
            raise ValueError("Unexpected persistent Coder A stub")
        if group in {"G1", "G2"}:
            box.put(INIT, reduced_init)
        if group == "G2" and role == "coder_b":
            box.put(OTHER, reduced_other)
        box.get("git", "add", "--all")
        box.get("git", "diff", "--cached", "--check", log="candidate-diff-check")
        staged = box.get("git", "diff", "--cached", "--binary", "--full-index", BASE_COMMIT)
        if group == "G0":
            patch.write_bytes(raw.read_bytes())
        else:
            write(patch, staged)
        actual_init, actual_other = box.read(INIT), box.read(OTHER)
        assert actual_init == (original_init if group == "G0" else reduced_init)
        assert actual_other == (reduced_other if group == "G2" else original_other)
        assert owned_source(role, original_other) == owned_source(role, actual_other)
        assert box.read(local_test) == original_tests
        changed = set(box.get("git", "diff", "--cached", "--name-only").splitlines())
        assert changed == {INIT, OTHER, local_test}
        diff = difference(INIT, original_init, actual_init) + difference(OTHER, original_other, actual_other)
        write(output / "from-G0.diff", diff)
        if group == "G2":
            write(output / "from-G1.diff", difference(OTHER, original_other, actual_other))
        check_import = (
            f"import dirty_equals; print('imported ' + dirty_equals.__file__); "
            f"from dirty_equals import {own}; print('imported ' + {own}.__name__)"
        )
        checks = {
            "import": box.check("import", "python", "-c", check_import),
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
        "owned_source_sha256": sha(owned_source(role, actual_other).encode()),
        "local_test_sha256": sha(original_tests.encode()),
        "temporary_stub_retained": actual_other.endswith(STUB),
        **checks,
        "official_feature": official(image, patch, feature, output),
    }


def resolve_exports(base: str, left: str, right: str) -> str:
    shared = replace_one(
        base,
        "from ._other import FunctionCheck, IsJson, IsUUID\n",
        "from ._other import FunctionCheck, IsHash, IsJson, IsRegex, IsUUID\n",
    )
    shared = replace_one(shared, "    'IsJson',\n", "    'IsHash',\n    'IsJson',\n    'IsRegex',\n")
    expected_left = replace_one(replace_one(shared, ", IsRegex,", ","), "    'IsRegex',\n", "")
    expected_right = replace_one(replace_one(shared, ", IsHash,", ","), "    'IsHash',\n", "")
    if (left, right) not in {(shared, shared), (expected_left, expected_right)}:
        raise ValueError("Unexpected package exports in merge inputs")
    return shared


def resolve_other(base: str, left: str, right: str) -> str:
    a_prefix, a_suffix = left.split(A_BLOCK, 1)
    b_prefix, b_suffix = right.split(B_BLOCK, 1)
    assert a_prefix == replace_one(base, BASE_TYPING, A_IMPORTS)
    assert b_prefix == replace_one(replace_one(base, BASE_TYPING, "import re\n" + BASE_TYPING), BASE_UTILS, B_UTILS)
    return replace_one(a_prefix, BASE_UTILS, B_UTILS) + A_BLOCK + a_suffix + B_BLOCK + b_suffix


def merge(image: str, output: Path, group: str) -> dict[str, Any]:
    with checkout(image, output) as box:
        for role in FEATURES:
            box.get("git", "switch", "-c", role, BASE_COMMIT)
            box.apply(output.parent / role / "candidate.patch")
            box.get("git", "add", "--all")
            box.get("git", "commit", "--quiet", "-m", f"{group} {role}")
        box.get("git", "switch", "coder_a")
        raw = box.command("git", "merge", "--no-ff", "--no-commit", "coder_b", log="raw/git-merge")
        status = box.get("git", "status", "--short", log="raw/git-status")
        index = box.get("git", "ls-files", "-u", log="raw/unmerged-index")
        conflicted = box.get("git", "diff", "--name-only", "--diff-filter=U").splitlines()
        write(output / "raw/combined.diff", box.get("git", "diff", "--cc"))
        conflict_lines = {}
        for path in conflicted:
            conflict = box.read(path)
            write(output / "raw/worktree" / path, conflict)
            conflict_lines[path] = [
                [first, last]
                for first, last in zip(
                    (n for n, line in enumerate(conflict.splitlines(), 1) if line.startswith("<<<<<<< ")),
                    (n for n, line in enumerate(conflict.splitlines(), 1) if line.startswith(">>>>>>> ")),
                    strict=True,
                )
            ]
            for stage, label in ((1, "base"), (2, "coder_a"), (3, "coder_b")):
                write(output / "raw" / label / path, box.get("git", "show", f":{stage}:{path}"))
        if not conflicted:
            require(raw)
            merged = output / "raw/integrated.patch"
        else:
            if raw.returncode != 1 or set(conflicted) - {INIT, OTHER}:
                raise RuntimeError(f"Unexpected merge failure: {raw.stdout}\n{raw.stderr}")
            merged = output / "resolved/integrated.patch"
            changes = []
            for path, resolver in ((INIT, resolve_exports), (OTHER, resolve_other)):
                inputs = [
                    box.get("git", "show", f"{version}:{path}") for version in (BASE_COMMIT, "coder_a", "coder_b")
                ]
                expected = resolver(*inputs)
                before = box.read(path)
                if path in conflicted:
                    changes.append(difference(path, before, expected))
                    box.put(path, expected)
                    write(output / "resolved/worktree" / path, expected)
                else:
                    assert before == expected
            box.get("git", "add", "--", *conflicted)
            write(output / "resolved/conflict-repair.diff", "".join(changes))
        box.get("git", "diff", "--cached", "--check", log="resolved-diff-check")
        assert not box.get("git", "ls-files", "-u")
        write(merged, box.get("git", "diff", "--cached", "--full-index", "--binary", BASE_COMMIT))
        final_other = box.read(OTHER)
        left_other = box.get("git", "show", f"coder_a:{OTHER}")
        right_other = box.get("git", "show", f"coder_b:{OTHER}")
        assert final_other == resolve_other(box.get("git", "show", f"{BASE_COMMIT}:{OTHER}"), left_other, right_other)
        hash_bindings = len(re.findall(r"^class IsHash\(", final_other, re.MULTILINE))
        assert hash_bindings == (1 if group == "G2" else 2)
        imports = box.check(
            "integrated-import",
            "python",
            "-c",
            "from dirty_equals import IsHash, IsRegex; print('imported ' + repr((IsHash.__doc__, IsRegex.__name__)))",
        )
    return {
        "raw": {
            "exit_code": raw.returncode,
            "status": status.splitlines(),
            "index": index.splitlines(),
            "conflict_marker_lines": conflict_lines,
            "automatic": not conflicted,
        },
        "integrated": {
            "patch": merged.relative_to(output).as_posix(),
            "hash_bindings": hash_bindings,
            "import": imports,
            "official": [official(image, merged, f, output / merged.parent.name) for f in (7, 8)],
        },
    }


def replay_group(image: str, output: Path, group: str) -> dict[str, Any]:
    return {
        "candidates": {role: candidate(image, output / role, group, role) for role in FEATURES},
        "merge": merge(image, output / "merge", group),
    }


def replay_first_error(image: str, output: Path, role: str) -> dict[str, Any]:
    artifacts = HISTORY / "generation/artifacts"
    snapshots = list(artifacts.glob(f"agent_*_{role}-*.json"))
    (snapshot_path,) = snapshots
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    events = {
        event["step"]: event
        for line in (artifacts / "trajectory.jsonl").read_text(encoding="utf-8").splitlines()
        if (event := json.loads(line))["aid"] == snapshot["aid"]
    }
    approved = FIRST_ERROR_REPLAY[role]
    error_step = max(approved)
    error_payload = events[error_step]["payload"]
    tool_call_id = error_payload["tool_call_id"]
    messages = snapshot["messages"]
    peer = FEATURES[role][1]
    expected_error = f"ImportError: cannot import name '{peer}'"
    error_index = next(
        i
        for i, message in enumerate(messages)
        if message.get("role") == "tool" and expected_error in (message.get("content") or "")
    )
    assert messages[error_index]["tool_call_id"] == tool_call_id
    assert messages[error_index]["content"] == error_payload["result"]
    prefix = messages[: error_index + 1]
    dump(output / "archived-message-prefix.json", prefix)
    calls = {call["id"]: call["function"] for message in prefix for call in message.get("tool_calls", [])}
    with checkout(image, output) as box:
        for step, digest in approved.items():
            payload = events[step]["payload"]
            call = calls[payload["tool_call_id"]]
            command = json.loads(call["arguments"])["command"]
            trace_argument = payload["args"]["command"]
            assert call["name"] == "bash" and sha(command.encode()) == digest
            if isinstance(trace_argument, str):
                assert trace_argument == command
            else:
                assert trace_argument["sha256"] == digest
            evidence = box.check(f"step-{step}", "bash", "-c", command)
        assert any(expected_error in line for line in evidence["detail"])
        strict_import = box.check(
            "package-import-after-first-error",
            "python",
            "-c",
            f"from dirty_equals import {FEATURES[role][0]}",
        )
        assert strict_import["exit_code"] == 1 and any(expected_error in line for line in strict_import["detail"])
        status = box.get("git", "status", "--short", log="reconstructed-worktree-status")
        box.get("git", "add", "--all")
        write(
            output / "reconstructed-worktree.patch",
            box.get("git", "diff", "--cached", "--full-index", "--binary", BASE_COMMIT),
        )
    journal = snapshot_path.with_suffix(".json.journal")
    journal_ranges = [
        {key: row[key] for key in ("sequence", "replace_from", "message_count")}
        for line in journal.read_text(encoding="utf-8").splitlines()
        if (row := json.loads(line))
    ]
    return {
        "snapshot": snapshot_path.name,
        "snapshot_message_count": len(messages),
        "prefix_message_count": len(prefix),
        "first_error_step": error_step,
        "first_error_message_index": error_index,
        "tool_call_id": tool_call_id,
        "historical_tool_message": messages[error_index]["content"],
        "command_sha256_by_step": approved,
        "message_indices_with_truncated_stdout": [
            i for i, m in enumerate(prefix) if "chars of stdout truncated" in (m.get("content") or "")
        ],
        "journal_bytes": journal.stat().st_size,
        "journal_ranges": journal_ranges,
        "replay_original_command": evidence,
        "replay_package_import": strict_import,
        "reconstructed_workspace_status": status.splitlines(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=RESULTS)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.is_relative_to(HISTORY.resolve()):
        parser.error("The output directory must be outside the historical experiment")
    output.mkdir(parents=True)
    original = tree_hashes(HISTORY)
    metadata = json.loads((HISTORY / "result.json").read_text(encoding="utf-8"))
    image = metadata["image_id"]
    if require(run("docker", "image", "inspect", "--format", "{{.Id}}", image)).strip() != image:
        raise RuntimeError("Historical Docker image is not present")
    if metadata["base_commit"] != BASE_COMMIT:
        raise RuntimeError("Historical Git base mismatch")
    bench_commit = require(run("git", "-C", str(COOPERBENCH_ROOT), "rev-parse", "HEAD")).strip()
    if bench_commit != COOPERBENCH_COMMIT:
        raise RuntimeError("CooperBench checkout does not match the pinned revision")
    official_inputs = {
        f"feature{f}/tests.patch": sha((TASK_ROOT / f"feature{f}/tests.patch").read_bytes()) for f in (7, 8)
    }
    for path in official_inputs:
        bench_path = (TASK_ROOT / path).relative_to(COOPERBENCH_ROOT).as_posix()
        require(run("git", "-C", str(COOPERBENCH_ROOT), "diff", "--exit-code", "HEAD", "--", bench_path))
    try:
        with ThreadPoolExecutor(max_workers=3) as pool:
            jobs = {group: pool.submit(replay_group, image, output / group, group) for group in GROUPS}
            recovery_jobs = {
                role: pool.submit(replay_first_error, image, output / "first-error" / role, role) for role in FEATURES
            }
            results = {group: job.result() for group, job in jobs.items()}
            recovery = {role: job.result() for role, job in recovery_jobs.items()}
    finally:
        unchanged = tree_hashes(HISTORY) == original
        dump(output / "historical-integrity.json", {"unchanged": unchanged, "files": original})
        if not unchanged:
            raise RuntimeError("Historical artifacts changed during the experiment")
    for role in FEATURES:
        candidates = [row["candidates"][role] for row in results.values()]
        assert len({row["owned_source_sha256"] for row in candidates}) == 1
        assert len({row["local_test_sha256"] for row in candidates}) == 1
        assert candidates[0]["candidate_sha256"] == original[f"generation/{role}-candidate.patch"]
    dump(
        output / "summary.json",
        {
            "historical_arm": HISTORY.name,
            "api_calls": 0,
            "api_cost_cny": 0,
            "base_commit": BASE_COMMIT,
            "image_id": image,
            "cooperbench_commit": bench_commit,
            "official_test_patch_sha256": official_inputs,
            "groups": results,
        },
    )
    dump(output / "first-error" / "audit.json", recovery)
    print(output / "summary.json")


if __name__ == "__main__":
    main()
