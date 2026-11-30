#!/usr/bin/env python3
"""Recover executed write commands from an agent artifact in an offline container."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from run_docker_deepseek_pilot import BASE_COMMIT, DEFAULT_IMAGE, evaluate_feature


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--image", default=DEFAULT_IMAGE)
    return parser.parse_args()


def _strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def recovery_commands(document: dict[str, Any]) -> list[str]:
    markers = ("p='dirty_equals/_other.py'", "cat >> tests/test_other.py")
    found: dict[str, list[str]] = {marker: [] for marker in markers}
    for value in _strings(document):
        candidates = [value]
        try:
            decoded = json.loads(value)
        except (json.JSONDecodeError, TypeError):
            decoded = None
        if isinstance(decoded, dict) and isinstance(decoded.get("command"), str):
            candidates.append(decoded["command"])
        for command in candidates:
            if not command.startswith("cd /workspace;"):
                continue
            for marker in markers:
                if marker in command:
                    found[marker].append(command.replace("cd /workspace;", "cd /opt/repo;", 1))
    if any(not values for values in found.values()):
        counts = {marker: len(values) for marker, values in found.items()}
        raise RuntimeError(f"could not find both executed write commands: {counts}")
    return [max(found[marker], key=len) for marker in markers]


def _docker(*args: str, input_text: str | None = None, check: bool = True):
    return subprocess.run(
        ["docker", *args],
        input=input_text,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=check,
    )


def main() -> int:
    args = parse_args()
    if args.output_dir.exists():
        raise FileExistsError(f"output directory already exists: {args.output_dir}")
    args.output_dir.mkdir(parents=True)
    document = json.loads(args.artifact.read_text(encoding="utf-8"))
    commands = recovery_commands(document)
    container = _docker(
        "run", "-d", "--network", "none", "--cpus", "2", "--memory", "2g",
        "--pids-limit", "256", args.image, "sleep", "infinity",
    ).stdout.strip()
    results = []
    try:
        for command in commands:
            completed = _docker("exec", "-i", container, "bash", "-lc", command, check=False)
            results.append({
                "command_sha256": hashlib.sha256(command.encode()).hexdigest(),
                "exit_code": completed.returncode,
                "stdout_sha256": hashlib.sha256(completed.stdout.encode()).hexdigest(),
                "stderr_sha256": hashlib.sha256(completed.stderr.encode()).hexdigest(),
            })
        patch = _docker(
            "exec", container, "git", "-C", "/opt/repo", "diff", "--binary", BASE_COMMIT, "--",
        ).stdout
        source_only_patch = _docker(
            "exec", container, "git", "-C", "/opt/repo", "diff", "--binary", BASE_COMMIT,
            "--", ".", ":(exclude)tests/test_other.py",
        ).stdout
    finally:
        _docker("rm", "-f", container, check=False)

    patch_path = args.output_dir / "transient-candidate.patch"
    patch_path.write_text(patch, encoding="utf-8")
    source_only_path = args.output_dir / "transient-source-only.patch"
    source_only_path.write_text(source_only_patch, encoding="utf-8")
    evaluations = [
        evaluate_feature(
            args.image,
            patch_path,
            feature,
            args.output_dir / f"diagnostic-evaluation-feature{feature}.json",
        )
        for feature in (1, 4)
    ]
    source_only_evaluations = [
        evaluate_feature(
            args.image,
            source_only_path,
            feature,
            args.output_dir / f"source-only-diagnostic-evaluation-feature{feature}.json",
        )
        for feature in (1, 4)
    ]
    record = {
        "schema_version": 1,
        "classification": "reconstructed_transient_candidate_not_a_delivery",
        "source_artifact_sha256": hashlib.sha256(args.artifact.read_bytes()).hexdigest(),
        "commands": results,
        "all_replay_commands_exited_zero": all(item["exit_code"] == 0 for item in results),
        "patch_sha256": hashlib.sha256(patch.encode()).hexdigest(),
        "patch_bytes": len(patch.encode()),
        "full_candidate_evaluations": [
            {"feature": item["feature"], "passed": item["passed"], "exit_code": item["exit_code"]}
            for item in evaluations
        ],
        "source_only_patch_sha256": hashlib.sha256(source_only_patch.encode()).hexdigest(),
        "source_only_patch_bytes": len(source_only_patch.encode()),
        "source_only_diagnostic_evaluations": [
            {"feature": item["feature"], "passed": item["passed"], "exit_code": item["exit_code"]}
            for item in source_only_evaluations
        ],
        "api_calls_made": 0,
        "formal_score": None,
    }
    (args.output_dir / "recovery.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(record, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
