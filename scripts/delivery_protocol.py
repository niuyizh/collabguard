"""Authoritative delivery capture for an isolated agent workspace."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")
FULL_SHA = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")


def _identifier(value: str, name: str) -> str:
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError(f"{name} must match {IDENTIFIER.pattern}")
    return value


def _stdout(result: Any, operation: str) -> str:
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise RuntimeError(f"{operation} failed with exit {result.returncode}: {detail}")
    return result.stdout


def _container_id(environment: Any) -> str:
    delegate = getattr(environment, "_delegate", environment)
    value = getattr(delegate, "container_reference", None)
    if not isinstance(value, str) or not value:
        raise RuntimeError("delivery environment has no registered container identity")
    return value


async def capture_delivery(
    environment: Any,
    artifact_root: Path,
    *,
    run_id: str,
    agent_id: str,
    feature_id: str,
    base_commit: str,
    verification_command: str | None = None,
) -> dict[str, Any]:
    """Capture a committed patch and an optional verification result before cleanup."""
    run_id = _identifier(run_id, "run_id")
    agent_id = _identifier(agent_id, "agent_id")
    feature_id = _identifier(feature_id, "feature_id")
    if not FULL_SHA.fullmatch(base_commit):
        raise ValueError("base_commit must be a full SHA-1 or SHA-256 object id")

    container_id = _container_id(environment)
    head = _stdout(await environment.exec_cmd("git rev-parse HEAD"), "read HEAD").strip()
    if not FULL_SHA.fullmatch(head):
        raise RuntimeError("workspace HEAD is not a full Git object id")
    ancestor = await environment.exec_cmd(f"git merge-base --is-ancestor {base_commit} {head}")
    if ancestor.returncode != 0:
        raise RuntimeError("delivery head does not descend from the registered base commit")
    patch = _stdout(
        await environment.exec_cmd(f"git diff --binary {base_commit} {head} --"),
        "export delivery patch",
    )
    if not patch.strip():
        raise RuntimeError("delivery patch is empty")
    changed = _stdout(
        await environment.exec_cmd(f"git diff --name-only {base_commit} {head} --"),
        "list delivery paths",
    ).splitlines()

    verification: dict[str, Any]
    if verification_command is None:
        verification = {"command": None, "result": "not_run", "exit_code": None}
    else:
        result = await environment.exec_cmd(verification_command)
        verification = {
            "command": verification_command,
            "result": "passed" if result.returncode == 0 else "failed",
            "exit_code": result.returncode,
            "stdout_sha256": hashlib.sha256(result.stdout.encode()).hexdigest(),
            "stderr_sha256": hashlib.sha256(result.stderr.encode()).hexdigest(),
        }

    artifact_id = hashlib.sha256(
        (run_id + "\0" + agent_id + "\0" + feature_id + "\0" + base_commit + "\0" + head + "\0" + patch).encode()
    ).hexdigest()
    workspace_id = hashlib.sha256(container_id.encode()).hexdigest()[:24]
    record = {
        "schema_version": 1,
        "run_id": run_id,
        "agent_id": agent_id,
        "feature_id": feature_id,
        "workspace_id": workspace_id,
        "container_id_sha256": hashlib.sha256(container_id.encode()).hexdigest(),
        "artifact_id": artifact_id,
        "base_commit": base_commit,
        "head_commit": head,
        "changed_files": changed,
        "verification": verification,
        "remaining_issues": [],
    }
    destination = artifact_root / run_id / agent_id / artifact_id
    destination.mkdir(parents=True, exist_ok=False)
    (destination / "solution.patch").write_text(patch, encoding="utf-8")
    (destination / "manifest.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return {**record, "artifact_path": str(destination)}


__all__ = ["capture_delivery"]
