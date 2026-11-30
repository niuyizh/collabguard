"""Opt-in project prototype for validating structured dispatch before enqueue."""

from __future__ import annotations

import asyncio
import json
from dataclasses import asdict, dataclass, field
from pathlib import PurePosixPath
from typing import Any

from selective_guard import normalize_dispatch_writes

from opencollab.adapters.tools.base import Tool
from opencollab.application.tool_execution import ToolRuntime


@dataclass(frozen=True)
class Write:
    kind: str
    path: str
    symbol: str = ""

    def overlaps(self, other: Write) -> bool:
        return self.path == other.path and (
            self.kind == "file" or other.kind == "file" or (self.kind, self.symbol) == (other.kind, other.symbol)
        )


@dataclass(frozen=True)
class HostState:
    revision: str
    integrator_aid: int
    roles: dict[str, int]
    scopes: dict[str, str]
    owners: dict[Write, str]
    dependencies: dict[tuple[str, str], str]  # ready / pending / unknown by (scope, public capability)
    role_revisions: dict[str, str] = field(default_factory=dict)
    required_writes: dict[str, tuple[Write, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class Finding:
    verdict: str
    code: str
    resource: object


def parse_writes(items: list[dict[str, Any]]) -> tuple[Write, ...]:
    result = []
    for item in items:
        entry = Write(**item)
        path = PurePosixPath(entry.path)
        if (
            not path.parts
            or path.is_absolute()
            or ".." in path.parts
            or "\\" in entry.path
            or path.as_posix() != entry.path
            or entry.kind not in {"file", "definition", "export"}
            or (entry.kind == "file" and entry.symbol)
            or (entry.kind != "file" and not entry.symbol.isidentifier())
        ):
            raise ValueError("Invalid write resource")
        result.append(entry)
    return tuple(result)


def validate_dispatch(
    host: HostState,
    sender: int,
    role: str,
    scope: str,
    revision: str,
    writes: tuple[Write, ...],
    requires: tuple[str, ...],
) -> list[Finding]:
    findings = []
    if sender != host.integrator_aid or role not in host.roles or role == "integrator":
        return [Finding("fail", "invalid_dispatch_sender_or_recipient", role)]
    expected_revision = host.role_revisions.get(role, host.revision)
    if revision != expected_revision:
        findings.append(Finding("fail", "stale_host_revision", {"required": expected_revision, "received": revision}))
    if scope != host.scopes.get(role):
        findings.append(Finding("fail", "wrong_workspace_scope", scope))
    for claim in writes:
        exact_owner = host.owners.get(claim)
        overlaps = {owner for resource, owner in host.owners.items() if resource.overlaps(claim)}
        if overlaps - {role}:
            findings.append(
                Finding(
                    "fail",
                    "ownership_collision",
                    {
                        "claim": asdict(claim),
                        "other_owners": sorted(overlaps - {role}),
                    },
                )
            )
        elif exact_owner is None and not (claim.kind != "file" and host.owners.get(Write("file", claim.path)) == role):
            findings.append(Finding("abstain", "unregistered_write_claim", asdict(claim)))
    for artifact in requires:
        state = host.dependencies.get((scope, artifact), "unknown")
        if state == "pending":
            findings.append(Finding("fail", "dependency_not_ready_in_scope", artifact))
        elif state != "ready":
            findings.append(Finding("abstain", "dependency_state_unknown", artifact))
    missing = set(host.required_writes.get(role, ())) - set(writes)
    if missing:
        findings.append(Finding("fail", "missing_assigned_writes", [asdict(item) for item in sorted(
            missing, key=lambda item: (item.kind, item.path, item.symbol),
        )]))
    return findings or [Finding("pass", "registered_contract_valid", None)]


class DispatchTask(Tool):
    name = "dispatch_task"
    description = (
        "Integrator only. Dispatch declared write resources and dependencies required at task start. "
        "Use the host revision and recipient workspace scope. Add prose as a note."
    )
    parameters = {
        "type": "object",
        "properties": {
            "to_role": {"type": "string"},
            "scope": {"type": "string"},
            "revision": {"type": "string"},
            "writes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "kind": {"type": "string", "enum": ["file", "definition", "export"]},
                        "path": {"type": "string"},
                        "symbol": {"type": "string"},
                    },
                    "required": ["kind", "path"],
                    "additionalProperties": False,
                },
            },
            "requires": {"type": "array", "items": {"type": "string"}},
            "note": {"type": "string"},
        },
        "required": ["to_role", "scope", "revision", "writes", "requires", "note"],
        "additionalProperties": False,
    }

    def __init__(self, scheduler: Any, read_host: Any, stage: Any = None, *, selective: bool = False) -> None:
        self.scheduler = scheduler
        self.read_host = read_host
        self.stage = stage
        if selective and stage is None:
            raise ValueError("Selective normalization requires authoritative staged host briefs")
        self.selective = selective
        self.events: list[dict[str, Any]] = []
        self._lock = asyncio.Lock()

    async def execute_with_runtime(self, params: dict[str, Any], runtime: ToolRuntime) -> str:
        try:
            if not isinstance(params["writes"], list) or not isinstance(params["requires"], list):
                raise ValueError("Writes and requires must be arrays")
            writes = parse_writes(params["writes"])
            role, scope, revision = (params[key] for key in ("to_role", "scope", "revision"))
            requires, note = tuple(params["requires"]), params["note"]
            if not all(isinstance(value, str) for value in (role, scope, revision, note, *requires)):
                raise ValueError("Dispatch fields must be strings")
        except (KeyError, ValueError, TypeError, AttributeError) as issue:
            return f"Error: invalid structured dispatch ({type(issue).__name__})."
        async with self._lock:
            host = await self.read_host() if self.stage is not None else self.read_host()
            normalized = []
            if self.selective:
                writes, normalized = normalize_dispatch_writes(host, runtime.aid, role, scope, revision, writes)
                params = {**params, "writes": [asdict(write) for write in writes]}
            checks = validate_dispatch(host, runtime.aid, role, scope, revision, writes, requires)
            status = (
                "fail"
                if any(f.verdict == "fail" for f in checks)
                else ("abstain" if any(f.verdict == "abstain" for f in checks) else "pass")
            )
            event = {"status": status, "findings": [asdict(f) for f in checks], "enqueued": False}
            if self.selective:
                event["normalizations"] = normalized
                event["effective_writes"] = [asdict(write) for write in writes]
                event["policy_action"] = "block" if status == "fail" else (
                    "warn" if status == "abstain" else "normalize" if normalized else "pass"
                )
            self.events.append(event)
            if status == "fail":
                return "Error: dispatch rejected. " + json.dumps(event["findings"], ensure_ascii=False)
            if self.stage is not None:
                receipt = self.stage(role, runtime.aid, params, status, event)
                event["receipt"] = receipt
                return receipt
            payload = {
                "status": status,
                "scope": scope,
                "revision": revision,
                "writes": [asdict(w) for w in writes],
                "requires": requires,
                "note": note,
            }
            receipt = await self.scheduler.send_message(
                runtime.aid,
                host.roles[role],
                "Structured task dispatch",
                json.dumps(payload, ensure_ascii=False),
            )
            event["enqueued"] = not receipt.startswith("Error")
            event["receipt"] = receipt
            return receipt
