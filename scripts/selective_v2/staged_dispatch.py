"""Validate and publish the project's opt-in staged dispatch before Coder turns."""

from __future__ import annotations

import asyncio
import json
import shlex
from dataclasses import asdict
from pathlib import Path
from typing import Any
from unittest.mock import patch

from dispatch_contract_validation import DispatchTask, HostState, Write, parse_writes, validate_dispatch
from handoff_admission import HandoffAdmission
from run_hash_regex_counterfactual import dump

from opencollab.application.scheduler import Scheduler

PROBE = (
    "import importlib,json,sys;"
    "package,names=json.loads(sys.argv[1]);"
    "module=importlib.import_module(package);"
    "print(json.dumps({name:hasattr(module,name) for name in names}))"
)
DISPATCH_SUMMARY = "Host-validated task dispatch"


class StagedDispatch:
    def __init__(self, admission: HandoffAdmission, seats: dict, briefs: dict[str, str], audit: Path) -> None:
        if any(role not in admission.profiles for role in briefs):
            raise ValueError("All Coder roles need a Handoff Guard contract")
        self.admission = admission
        self.seats = seats
        self.briefs = briefs
        self.audit = audit
        self.plans: dict[str, tuple[int, dict]] = {}
        self.receipts: dict[str, str] = {}
        self.events: list[dict] = []
        self.sealed = False
        self._lock = asyncio.Lock()
        self.scheduler: Any = None
        self._envelope: tuple | None = None
        self._aborted: str | None = None

    def save(self) -> None:
        dump(self.audit, self.events)

    def missing(self) -> list[str]:
        return sorted(set(self.briefs) - self.plans.keys())

    def scope(self, role: str) -> str:
        return f"local/{role}"

    def instructions(self) -> str:
        facts = "; ".join(
            f"{role}: scope {self.scope(role)}, revision {self.admission.contract_version(role)}"
            for role in self.briefs
        )
        if getattr(self.admission, "selective", False):
            suggested = {}
            for role in self.briefs:
                contract = self.admission.profiles[role]
                writes = [Write("definition", contract.definition_files[0], name) for name in contract.owned] if len(contract.definition_files) == 1 else []
                if contract.publish_exports:
                    writes.extend(Write("export", contract.export_file, name) for name in contract.owned)
                suggested[role] = [asdict(write) for write in writes]
            facts += "; copy these registered writes when applicable: " + json.dumps(suggested, ensure_ascii=False)
            facts += ". Host briefs are authoritative; the note is audit-only. Do not request peer symbols."
        return (
            "\nPrepare each Coder assignment with dispatch_task, and revise any rejected assignment before submit. "
            "Declare the concrete writes and capabilities needed at the start. Dependency identifiers are "
            "base:runtime or package:<symbol>. The host delivers the public task brief with the checked fields; "
            "the free-form dispatch note is kept for audit. Host identity fields: " + facts
        )

    async def read_host(self, scheduler: Any) -> HostState:
        aids = {item["role"]: item["aid"] for item in scheduler.team_snapshot()}
        profiles = {role: self.admission.profiles[role] for role in self.briefs}
        owners = {}
        required = {}
        names = tuple(sorted({name for contract in profiles.values() for name in contract.owned}))
        for role, contract in profiles.items():
            # A multi-file profile has no symbol-to-file mapping. Only registered one-file definitions are mandatory.
            definitions = (
                tuple(Write("definition", contract.definition_files[0], name) for name in contract.owned)
                if len(contract.definition_files) == 1
                else ()
            )
            exports = tuple(Write("export", contract.export_file, name) for name in contract.owned)
            required[role] = definitions + (exports if contract.publish_exports else ())
            for write, owner in (
                *((write, role) for write in definitions),
                *((write, role if contract.publish_exports else "integrator") for write in exports),
                *((Write("file", path), role) for path in contract.feature_tests),
            ):
                if write in owners and owners[write] != owner:
                    raise ValueError(f"Conflicting registered owners for {write.path}:{write.symbol}")
                owners[write] = owner

        async def dependencies_for(role: str) -> dict[tuple[str, str], str]:
            package = profiles[role].package
            check = shlex.join(("python", "-c", PROBE, json.dumps([package, names])))
            try:
                result = await self.seats[role].exec_cmd(check, timeout=15)
                found = json.loads(result.stdout.strip().splitlines()[-1]) if result.returncode == 0 else {}
                if not isinstance(found, dict):
                    found = {}
            except (OSError, RuntimeError, ValueError, IndexError, TimeoutError):
                found = {}
            scope = self.scope(role)
            return {
                (scope, "base:runtime"): "ready" if found else "unknown",
                **{
                    (scope, f"package:{name}"): ("ready" if found[name] else "pending") if name in found else "unknown"
                    for name in names
                },
            }

        dependencies = {}
        for evidence in await asyncio.gather(*(dependencies_for(role) for role in profiles)):
            dependencies.update(evidence)
        return HostState(
            "",
            aids["integrator"],
            {role: aids[role] for role in profiles},
            {role: self.scope(role) for role in profiles},
            owners,
            dependencies,
            {role: self.admission.contract_version(role) for role in profiles},
            required,
        )

    def tool(self, scheduler: Any) -> DispatchTask:
        self.scheduler = scheduler

        def prepare(role: str, aid: int, params: dict, status: str, _: dict) -> str:
            if self.sealed or self.receipts:
                return "Error: dispatch already published; this run does not support post-start revisions."
            self.plans[role] = (aid, params)
            return f"Dispatch for {role} staged ({status}); host rechecks before enqueue."

        class BoundDispatch(DispatchTask):
            async def execute_with_runtime(tool, params, runtime):
                async with self._lock:
                    count = len(self.events)
                    try:
                        return await super().execute_with_runtime(params, runtime)
                    finally:
                        if len(self.events) == count:
                            self.events.append({"status": "invalid_or_unavailable", "enqueued": False})
                        self.events[-1].update({"route": "proposal", "sender": runtime.aid, "proposal": params})
                        self.save()

        tool = BoundDispatch(scheduler, lambda: self.read_host(scheduler), prepare,
                             selective=getattr(self.admission, "selective", False))
        tool.events = self.events
        return tool

    def protect(self, stack: Any) -> None:
        """Wrap the project run's native transport, including direct host sends."""
        original = Scheduler.send_message
        drain_inbox = Scheduler._drain_message_inbox_locked
        route_error = Scheduler._message_route_error

        def is_coder(scheduler, aid):
            if self.scheduler is not scheduler:
                return False
            seat = scheduler.table.get(aid)
            return seat is not None and seat.agent.name in self.briefs

        async def send(scheduler, from_aid, to_aid, summary, content):
            if is_coder(scheduler, to_aid):
                authorized = (from_aid, to_aid, summary, content) == self._envelope
                if not authorized and (not self.sealed or summary == DISPATCH_SUMMARY):
                    self.events.append(
                        {
                            "route": "native_send",
                            "status": "fail",
                            "enqueued": False,
                            "reason": "unvalidated_dispatch_envelope",
                            "recipient": to_aid,
                        }
                    )
                    self.save()
                    return "Error: only the validated host dispatch can publish formal Coder assignments."
            return await original(scheduler, from_aid, to_aid, summary, content)

        async def drain(scheduler, aid, *, allow_current_task=False):
            # send_message persists the inbox before calling this hook under its normal lock.
            if is_coder(scheduler, aid) and not self.sealed and self._aborted is None:
                return []
            return await drain_inbox(scheduler, aid, allow_current_task=allow_current_task)

        def check_route(scheduler, aid, message):
            if is_coder(scheduler, aid) and not self.sealed and self._aborted is not None:
                return "dispatch_batch_aborted", self._aborted
            return route_error(scheduler, aid, message)

        stack.enter_context(patch.object(Scheduler, "send_message", send))
        stack.enter_context(patch.object(Scheduler, "_drain_message_inbox_locked", drain))
        stack.enter_context(patch.object(Scheduler, "_message_route_error", check_route))

    async def _drain_batch(self, scheduler: Any, aids: tuple[int, ...]) -> None:
        # The offline recording inbox has no session drivers.
        if isinstance(scheduler, Scheduler):
            await asyncio.gather(*(scheduler._drain_message_inbox(aid) for aid in aids))

    async def _abort_batch(self, scheduler: Any, aids: tuple[int, ...], reason: str) -> None:
        self._aborted = reason
        self.receipts.clear()
        self.events.append({"route": "batch", "status": "aborted", "reason": reason, "enqueued": False})
        try:
            self.save()
        finally:
            await self._drain_batch(scheduler, aids)

    async def publish(self, scheduler: Any) -> dict[str, str]:
        self.scheduler = scheduler
        async with self._lock:
            if self.sealed or self.missing():
                return dict(self.receipts)
            host = await self.read_host(scheduler)
            payloads = {}
            for role, (sender, params) in self.plans.items():
                writes = parse_writes(params["writes"])
                findings = validate_dispatch(
                    host,
                    sender,
                    role,
                    params["scope"],
                    params["revision"],
                    writes,
                    tuple(params["requires"]),
                )
                if any(item.verdict == "fail" for item in findings):
                    self.events.append(
                        {
                            "route": "publish",
                            "role": role,
                            "enqueued": False,
                            "status": "fail",
                            "findings": [asdict(item) for item in findings],
                        }
                    )
                    self.save()
                    return dict(self.receipts)
                status = "abstain" if any(item.verdict == "abstain" for item in findings) else "pass"
                payloads[role] = {
                    "status": status,
                    "scope": params["scope"],
                    "contract_version": params["revision"],
                    "writes": [asdict(write) for write in writes],
                    "requires": params["requires"],
                    "unverified": [asdict(item) for item in findings if item.verdict == "abstain"],
                    "public_task_brief": self.briefs[role],
                }
            aids = tuple(host.roles[role] for role in payloads)
            self._aborted = None
            try:
                for role, payload in payloads.items():
                    envelope = (
                        host.integrator_aid,
                        host.roles[role],
                        DISPATCH_SUMMARY,
                        json.dumps(payload, ensure_ascii=False),
                    )
                    self._envelope = envelope
                    try:
                        receipt = await scheduler.send_message(*envelope)
                    finally:
                        self._envelope = None
                    accepted = not receipt.startswith("Error")
                    self.events.append(
                        {
                            "route": "publish",
                            "status": payload["status"],
                            "role": role,
                            "enqueued": accepted,
                            "receipt": receipt,
                            "contract_version": payload["contract_version"],
                        }
                    )
                    if not accepted:
                        break
                    self.receipts[role] = receipt
                else:
                    self.events.append({"route": "batch", "status": "sealed", "roles": list(self.receipts)})
                    self.save()
                    self.sealed = True
            except asyncio.CancelledError:
                await self._abort_batch(scheduler, aids, "Dispatch publication was cancelled.")
                raise
            except Exception as issue:
                await self._abort_batch(scheduler, aids, f"Dispatch publication failed: {type(issue).__name__}.")
                raise
            if not self.sealed:
                await self._abort_batch(scheduler, aids, f"Dispatch publication refused for {role}: {receipt}")
                return {}
        # Use the original scheduler delivery path once every accepted message is sealed.
        await self._drain_batch(scheduler, aids)
        return dict(self.receipts)
