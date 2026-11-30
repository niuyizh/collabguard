#!/usr/bin/env python3
"""Derive a read-only workspace-boundary audit from saved trajectories.

The raw JSONL files remain the source of truth.  This script only records
explicit absolute paths supplied to tools; it does not claim that the absence
of a finding proves isolation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path, PurePosixPath
from typing import Any

LAB_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CAMPAIGN = LAB_ROOT / "results" / "focused5-v1"
DEFAULT_OUTPUT = LAB_ROOT / "results" / "audits" / "workspace-boundary-v1.json"
ABSOLUTE_PATH = re.compile(r"(?<![A-Za-z0-9_.-])/(?:[^\s\"'`;|&<>])+" )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--campaign", type=Path, default=DEFAULT_CAMPAIGN)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def _command_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict) and value.get("__opencollab_truncated__") is True:
        preview = value.get("preview")
        return preview if isinstance(preview, str) else ""
    return ""


def _absolute_paths(tool: str, args: dict[str, Any]) -> list[str]:
    values: list[str] = []
    if tool in {"file_read", "file_write", "apply_patch", "grep"}:
        values.extend(value for value in args.values() if isinstance(value, str))
    command = _command_text(args.get("command"))
    if command:
        values.append(command)
    paths: set[str] = set()
    for value in values:
        for match in ABSOLUTE_PATH.findall(value):
            candidate = match.rstrip(",:)]}")
            try:
                normalized = str(PurePosixPath(candidate))
            except ValueError:
                continue
            if normalized.startswith("/"):
                paths.add(normalized)
    return sorted(paths)


def _inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("/") + "/")


def _exit_code(result: Any) -> int | None:
    if not isinstance(result, str):
        return None
    match = re.match(r"Exit code: (-?\d+)", result)
    return int(match.group(1)) if match else None


def _classification(path: str) -> str:
    if "/runtime/bin/python" in path or path.startswith(("/usr/", "/opt/")):
        return "external_runtime"
    if "/cooperbench-workspaces/" in path and (
        "/repair-" in path or "/focused5-v1/" in path
    ):
        return "other_run_workspace"
    if path.startswith("/tmp/opencollab-wt-"):
        return "unregistered_worktree"
    return "external_absolute_path"


def audit_trajectory(path: Path) -> dict[str, Any]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    run_name = path.parents[2].name
    workspaces: dict[int, str] = {}
    declared_workspaces: set[str] = set()
    for row in rows:
        if row.get("type") != "assigned.topology_nodes":
            continue
        for node in row.get("payload", {}).get("nodes", []):
            aid, workspace = node.get("aid"), node.get("workspace")
            if isinstance(aid, int) and isinstance(workspace, str):
                workspaces[aid] = workspace.rstrip("/")
                declared_workspaces.add(workspace.rstrip("/"))

    findings: list[dict[str, Any]] = []
    for row in rows:
        if row.get("type") != "tool_exec":
            continue
        payload = row.get("payload", {})
        args = payload.get("args")
        tool = payload.get("tool")
        if not isinstance(args, dict) or not isinstance(tool, str):
            continue
        aid = row.get("aid")
        assigned = workspaces.get(aid) if isinstance(aid, int) else None
        command = _command_text(args.get("command"))
        for absolute in _absolute_paths(tool, args):
            if f"/focused5-v1/{run_name}/" in absolute:
                continue
            if assigned and _inside(absolute, assigned):
                continue
            if any(_inside(absolute, root) for root in declared_workspaces):
                continue
            classification = _classification(absolute)
            findings.append(
                {
                    "step": row.get("step"),
                    "aid": aid,
                    "role": row.get("role"),
                    "tool": tool,
                    "path": absolute,
                    "classification": classification,
                    "exit_code": _exit_code(payload.get("result")),
                    "command_sha256": hashlib.sha256(command.encode()).hexdigest() if command else None,
                    "command_preview": command[:240] if command else None,
                }
            )

    confirmed = [
        item for item in findings
        if item["classification"] == "other_run_workspace" and item["exit_code"] == 0
    ]
    validity = (
        "invalid_confirmed_workspace_escape"
        if confirmed
        else "needs_review_external_paths"
        if findings
        else "no_explicit_escape_detected"
    )
    return {
        "run": run_name,
        "trajectory": str(path.relative_to(path.parents[3])),
        "rows": len(rows),
        "validity": validity,
        "finding_count": len(findings),
        "confirmed_escape_steps": [item["step"] for item in confirmed],
        "findings": findings,
    }


def audit_campaign(campaign: Path) -> dict[str, Any]:
    trajectories = sorted(campaign.glob("*/generation/artifacts/trajectory.jsonl"))
    runs = [audit_trajectory(path) for path in trajectories]
    return {
        "schema_version": 1,
        "campaign": campaign.name,
        "source_trajectories": len(trajectories),
        "raw_files_modified": False,
        "scope": "explicit absolute paths in saved tool arguments only",
        "limitation": (
            "No finding is not proof of isolation; relative paths and implicit "
            "filesystem access need separate review."
        ),
        "status_counts": {
            status: sum(run["validity"] == status for run in runs)
            for status in sorted({run["validity"] for run in runs})
        },
        "runs": runs,
    }


def main() -> int:
    args = parse_args()
    report = audit_campaign(args.campaign.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["status_counts"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
