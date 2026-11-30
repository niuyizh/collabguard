#!/usr/bin/env python3
"""Run one fixed-budget OpenCollab arm and save its patch and measurements."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from opencollab import OpenCollab
from opencollab.tools import builtin_tools
from scripts.run_collab_team import TEST_ARTIFACT_ENV

LAB_ROOT = Path(__file__).resolve().parents[1]
TOTAL_BUDGET = 7_000_000
TEAM_CONFIGS = {
    "team_direct": LAB_ROOT / "configs" / "team.direct.yaml",
    "team_no_peer": LAB_ROOT / "configs" / "team.no_peer.yaml",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["single", *TEAM_CONFIGS], required=True)
    parser.add_argument("--workspace", type=Path, required=True, help="fresh benchmark checkout")
    parser.add_argument("--task-file", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True, help="must not already contain files")
    parser.add_argument("--model", default="qwen-local")
    parser.add_argument("--timeout", type=float, default=7200)
    parser.add_argument("--max-steps", type=int, default=300)
    parser.add_argument("--allow-unisolated-shell", action="store_true")
    parser.add_argument("--no-worktrees", action="store_true")
    parser.add_argument("--budget-multiplier", type=int, default=1,
                        help="explicit experimental budget scaling; record and match across arms")
    parser.add_argument("--test-python", type=Path,
                        help="prepared target interpreter, also provided to every team seat")
    parser.add_argument("--recover-integration", action="store_true",
                        help="allow one fresh integration session with an additional 300k token ceiling")
    parser.add_argument("--cache-policy", choices=["default", "suppress"], default="suppress")
    return parser.parse_args()


def git(workspace: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(workspace), *args],
        check=True,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ).stdout


def require_clean_run_dir(path: Path) -> None:
    if path.exists() and any(path.iterdir()):
        raise ValueError(f"run directory must be new or empty: {path}")
    path.mkdir(parents=True, exist_ok=True)


def json_safe(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Mapping):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    return value


def delivery_errors(workspace: Path, initial_head: str, patch: str) -> list[str]:
    """Reject empty or uncommitted deliveries independently of runtime completion."""
    errors = []
    if not patch.strip():
        errors.append("empty_solution_patch")
    if git(workspace, "rev-parse", "HEAD").strip() == initial_head:
        errors.append("no_delivery_commit")
    if git(workspace, "status", "--porcelain", "--untracked-files=normal").strip():
        errors.append("uncommitted_delivery_files")
    if git(workspace, "diff", "--name-only", "--diff-filter=U").strip():
        errors.append("unresolved_merge_conflicts")
    if any(line.startswith(("+<<<<<<< ", "+=======", "+>>>>>>> "))
           for line in patch.splitlines()):
        errors.append("conflict_markers_in_patch")
    return errors


async def run(args: argparse.Namespace) -> dict[str, Any]:
    if args.budget_multiplier < 1:
        raise ValueError("budget multiplier must be positive")
    if args.cache_policy == "suppress":
        for key, value in TEST_ARTIFACT_ENV.items():
            os.environ.setdefault(key, value)
    workspace = args.workspace.resolve()
    initial_head = git(workspace, "rev-parse", "HEAD").strip()
    task = args.task_file.read_text(encoding="utf-8")
    client = OpenCollab(workspace, model=args.model)
    artifacts = args.run_dir / "artifacts"
    started = time.monotonic()

    if args.mode == "single":
        tools = builtin_tools(
            "bash",
            "file_read",
            "file_write",
            "apply_patch",
            "grep",
            "git_diff",
            "submit",
            headless=not args.allow_unisolated_shell,
            limits={"file_read": {"max_read_chars": 6000},
                    "bash": {"max_output_chars": 4000}, "grep": {"max_grep_chars": 4000}},
        )
        result = await client.agent(
            task,
            name="single-baseline",
            system_prompt=(
                "You are the single-agent control. Implement both requested features in one "
                "repository state, verify both together, and commit all intended files. "
                "Do not read benchmark gold patches or hidden tests."
            ),
            tools=tools,
            budget=TOTAL_BUDGET * args.budget_multiplier,
            timeout=args.timeout,
            max_steps=args.max_steps,
            artifacts=artifacts,
            trace=True,
        )
    else:
        team_config = TEAM_CONFIGS[args.mode]
        if args.budget_multiplier != 1 or args.test_python:
            document = yaml.safe_load(team_config.read_text(encoding="utf-8"))
            for role in document["roles"].values():
                role["budget"]["tokens"] *= args.budget_multiplier
                if args.test_python:
                    role["prompt"] += (
                        f"\nUse {args.test_python.resolve()} for Python checks, from your own "
                        "worktree with PYTHONPATH=$PWD. Run focused native test targets. "
                        "Never treat zero collected tests as a pass. Bash starts in your "
                        "assigned workspace: use relative paths there. The interpreter is "
                        "only a runtime, never a source or output directory. Do not access "
                        "other runs, source repositories or benchmark reference files.\n"
                    )
            team_config = args.run_dir / "effective-team.yaml"
            team_config.write_text(yaml.safe_dump(document), encoding="utf-8")
        result = await client.team(
            task,
            config=team_config,
            timeout=args.timeout,
            max_steps=args.max_steps,
            artifacts=artifacts,
            trace=True,
            prebuild_team=True,
            use_worktrees=not args.no_worktrees,
            serialize_turns=True,
            allow_unisolated_shell=args.allow_unisolated_shell or None,
            record_delivery_tree=True,
        )

    primary = result
    recovery = None
    if (args.recover_integration and args.mode != "single"
            and git(workspace, "diff", "--name-only", "--diff-filter=U").strip()):
        recovery = await client.agent(
            "Resolve the pending Git integration conflicts while preserving both features. "
            "Finish the cherry-pick with git -c core.editor=true cherry-pick --continue, "
            "verify the combined tree, and commit all corrections. Do not contact peers.\n" + task,
            tools=builtin_tools("bash", "file_read", "file_write", "apply_patch", "grep", "git_diff",
                                "submit", headless=not args.allow_unisolated_shell),
            name="integrator-recovery", budget=300000, max_steps=40,
            timeout=min(args.timeout, 600), artifacts=args.run_dir / "integration-recovery",
        )
        result = recovery
    elapsed = time.monotonic() - started
    patch = git(workspace, "diff", "--binary", initial_head, "--")
    status = git(workspace, "status", "--short")
    errors = delivery_errors(workspace, initial_head, patch)
    (args.run_dir / "solution.patch").write_text(patch, encoding="utf-8")
    record = {
        "mode": args.mode,
        "model": args.model,
        "total_budget": TOTAL_BUDGET * args.budget_multiplier + (300000 if args.recover_integration else 0),
        "primary_status": primary.status,
        "recovery_status": recovery.status if recovery else None,
        "budget_multiplier": args.budget_multiplier,
        "cache_policy": args.cache_policy,
        "test_environment": {key: os.environ.get(key) for key in TEST_ARTIFACT_ENV},
        "initial_head": initial_head,
        "final_head": git(workspace, "rev-parse", "HEAD").strip(),
        "framework_status": result.status,
        "status": "invalid" if errors else result.status,
        "reason": "; ".join(filter(None, [result.reason, *errors])) or None,
        "ok": result.ok and not errors,
        "delivery_valid": not errors,
        "delivery_errors": errors,
        "benchmark_status": "not_evaluated",
        "tokens": (primary.tokens or 0) + ((recovery.tokens or 0) if recovery else 0),
        "elapsed_seconds": round(elapsed, 3),
        "workspace_status": status,
        "patch_bytes": len(patch.encode("utf-8")),
        "output": result.output,
        "metrics": json_safe(result.metrics),
        "configuration": json_safe(client.configuration),
    }
    (args.run_dir / "result.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return record


def main() -> int:
    args = parse_args()
    args.workspace = args.workspace.resolve()
    args.task_file = args.task_file.resolve()
    args.run_dir = args.run_dir.resolve()
    require_clean_run_dir(args.run_dir)
    record = asyncio.run(run(args))
    print(json.dumps(record, ensure_ascii=False, indent=2))
    return 0 if record["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
