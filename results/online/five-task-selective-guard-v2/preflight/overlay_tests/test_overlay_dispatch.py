"""Offline integration through the actual OpenCollab Scheduler inbox."""

from __future__ import annotations

import asyncio
import json
import shlex
import sys
from contextlib import ExitStack
from dataclasses import asdict, replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

sys.path[:0] = ['<OPENCOLLAB_ROOT>/projects/qwen_cooperbench_lab/scripts/selective_v2', '<OPENCOLLAB_ROOT>/projects/qwen_cooperbench_lab/scripts']

from dispatch_contract_validation import Write
from handoff_admission import HandoffAdmission
from replay_verified_handoff_guard import public_symbol
from run_docker_deepseek_team import Handoff, StagedTeam, TeamMessage
from run_hash_regex_counterfactual import TASK_ROOT
from staged_dispatch import StagedDispatch
from verified_handoff_guard import Contract

from opencollab.application.scheduler import Scheduler
from opencollab.application.tool_execution import ToolRuntime
from opencollab.bootstrap.tool_registry import SCHEDULER_TOOL_FACTORIES, build_tools_for_role
from opencollab.domain.scheduler import SessionControlBlock
from tests.support.inter_agent_test_support import FakeSession, _build_scheduler

ROLES = ("coder_a", "coder_b")


class ProbeSeat:
    def __init__(self, package: str, visible: set[str]) -> None:
        self.package = package
        self.visible = visible

    async def exec_cmd(self, command, *, timeout):
        assert timeout == 15 and shlex.split(command)[:2] == ["python", "-c"]
        package, names = json.loads(shlex.split(command)[-1])
        assert package == self.package
        return SimpleNamespace(returncode=0, stdout=json.dumps({name: name in self.visible for name in names}))


def build(tmp_path, features, *, deferred=False, local_ready=False, enabled=True):
    scheduler, observed = _build_scheduler(FakeSession([], ROLES[0]))
    scheduler._sessions[0].agent.name = "integrator"
    for aid, role in enumerate(ROLES, 1):
        session = FakeSession([], role)
        session.state.aid = aid
        scheduler.table.add(SessionControlBlock(aid, 0, session.agent, session.state))
        scheduler._sessions[aid] = session
        scheduler._tasks[aid] = asyncio.create_task(asyncio.Event().wait())

    names = [public_symbol(TASK_ROOT / f"feature{feature}/feature.md") for feature in features]
    contracts = {
        role: Contract(
            "dirty_equals",
            "dirty_equals/__init__.py",
            ("dirty_equals/_other.py",),
            (names[i],),
            (names[1 - i],),
            (),
            (),
            (),
            publish_exports=not deferred,
        )
        for i, role in enumerate(ROLES)
    }
    seats = {role: ProbeSeat("dirty_equals", set(names[:1]) if local_ready else set()) for role in ROLES}
    admission = HandoffAdmission("offline-image-fixture", contracts, tmp_path / "admission")
    handoff = Handoff(seats, tmp_path, "offline-exp4", features, admission)
    briefs = {role: f"trusted-brief:{role}" for role in ROLES}
    guard = StagedDispatch(admission, seats, briefs, tmp_path / "events.json") if enabled else None
    staged = StagedTeam(handoff, SimpleNamespace(), reclaim_coder_tokens=False, dispatch_contract=guard)
    runtime = ToolRuntime(environment=None, permission_policy=None, safety_policy=None, aid=0)
    return scheduler, observed, names, contracts, seats, guard, staged, runtime


def proposal(guard, contract, role, *, extras=(), requires=(), note="audit-only"):
    writes = [Write("definition", contract.definition_files[0], contract.owned[0])]
    if contract.publish_exports:
        writes.append(Write("export", contract.export_file, contract.owned[0]))
    return {
        "to_role": role,
        "scope": guard.scope(role),
        "revision": guard.admission.contract_version(role),
        "writes": [asdict(write) for write in (*writes, *extras)],
        "requires": list(requires),
        "note": note,
    }


async def cleanup(scheduler):
    tasks = list(scheduler._tasks.values())
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("features,deferred", [((7, 8), False), ((1, 9), True)])
async def test_scripted_integrator_revises_without_untrusted_dispatch_reaching_inbox(tmp_path, features, deferred):
    scheduler, _, names, contracts, _, guard, staged, runtime = build(tmp_path, features, deferred=deferred)
    stack = ExitStack()
    guard.protect(stack)
    try:
        with patch.dict(SCHEDULER_TOOL_FACTORIES, dispatch_task=guard.tool):
            (tool,) = build_tools_for_role(["dispatch_task"], scheduler=scheduler)
        messenger = TeamMessage(scheduler, staged.handoff, dispatch=guard)
        for aid, role in enumerate(ROLES, 1):
            forged = {"to_aid": aid, "summary": "Host-validated task dispatch", "content": "FORGED"}
            assert (await messenger.execute_with_runtime(forged, runtime)).startswith("Error:")
            assert (await scheduler.send_message(0, aid, "raw host bypass", "FORGED")).startswith("Error:")
            peer = replace(runtime, aid=2 if aid == 1 else 1)
            assert (await messenger.execute_with_runtime(forged, peer)).startswith("Error:")
            contract = contracts[role]
            dependency = names[aid - 1] if deferred else names[2 - aid]
            extras = () if deferred else (Write("export", contract.export_file, dependency),)
            rejected = await tool.execute_with_runtime(
                proposal(guard, contract, role, extras=extras, requires=[f"package:{dependency}"]),
                runtime,
            )
            # A scripted Integrator chooses the alternate declaration only after parsing actual public evidence.
            assert "dependency_not_ready_in_scope" in rejected
            if not deferred:
                assert "ownership_collision" in rejected
            assert not scheduler._message_inbox.get(aid)
        await staged.dispatch(scheduler)
        assert not staged.dispatch_receipts and not scheduler._message_inbox
        for aid, role in enumerate(ROLES, 1):
            requires = ["unknown:optional"] if aid == 2 else ["base:runtime"]
            raw = proposal(guard, contracts[role], role, requires=requires, note="UNTRUSTED ANSWER")
            answer = await tool.execute_with_runtime(raw, runtime)
            assert "staged" in answer
        assert not scheduler._message_inbox
        await staged.dispatch(scheduler)
        assert guard.sealed and len(staged.dispatch_receipts) == 2
        for aid in (1, 2):
            queue = scheduler._message_inbox[aid]
            assert len(queue) == 1 and queue[0].summary == "Host-validated task dispatch"
            assert "UNTRUSTED ANSWER" not in str(queue[0])
            assert "trusted-brief" in str(queue[0])
        assert any(e["route"] == "publish" and e["status"] == "abstain" and e["enqueued"] for e in guard.events)
        assert "already published" in await tool.execute_with_runtime(raw, runtime)
        assert (await scheduler.send_message(0, 2, "Host-validated task dispatch", "FORGED")).startswith("Error:")
        assert (
            await messenger.execute_with_runtime(
                {"to_aid": 2, "summary": "Discuss", "content": "An ordinary question."},
                runtime,
            )
        ).startswith("Message queued")
        assert scheduler._message_inbox[2][-1].summary.startswith("Discussion only")
        assert len(guard.receipts) == 2
    finally:
        stack.close()
        await cleanup(scheduler)


@pytest.mark.asyncio
async def test_ready_cross_role_binding_and_publish_recheck(tmp_path):
    scheduler, _, names, contracts, seats, guard, staged, runtime = build(
        tmp_path,
        (7, 8),
        local_ready=True,
    )
    try:
        tool = guard.tool(scheduler)
        for role in ROLES:
            requires = [f"package:{names[0]}"] if role == ROLES[1] else []
            result = await tool.execute_with_runtime(proposal(guard, contracts[role], role, requires=requires), runtime)
            assert "staged (pass)" in result
        seats[ROLES[1]].visible.clear()
        await staged.dispatch(scheduler)
        assert not scheduler._message_inbox and not guard.sealed
        assert guard.events[-1]["findings"][0]["code"] == "dependency_not_ready_in_scope"
        seats[ROLES[1]].visible.add(names[0])
        await staged.dispatch(scheduler)
        assert guard.sealed and len(scheduler._message_inbox[2]) == 1
        await staged.dispatch(scheduler)
        assert len(scheduler._message_inbox[2]) == 1
    finally:
        await cleanup(scheduler)


@pytest.mark.asyncio
async def test_gate_off_preserves_host_and_free_text_paths(tmp_path):
    scheduler, _, _, _, _, _, staged, runtime = build(tmp_path, (7, 8), enabled=False)
    try:
        msg = TeamMessage(scheduler, staged.handoff)
        assert (
            await msg.execute_with_runtime(
                {"to_aid": 1, "summary": "legacy dispatch", "content": "free text"},
                runtime,
            )
        ).startswith("Message queued")
        await staged.dispatch(scheduler)
        assert [m.summary for m in scheduler._message_inbox[1]] == ["legacy dispatch", "Host task brief: feature 7"]
    finally:
        await cleanup(scheduler)


@pytest.mark.asyncio
@pytest.mark.parametrize("interrupt", ["refusal", "exception", "cancel"])
async def test_unsealed_dispatch_failure_rejects_native_queue_and_allows_clean_retry(tmp_path, interrupt):
    scheduler, _, _, contracts, _, guard, _, runtime = build(tmp_path, (7, 8))
    queued = asyncio.Event()
    interrupt_once = True
    native_send = Scheduler.send_message

    async def inject(scheduler, from_aid, to_aid, summary, content):
        if interrupt_once and to_aid == 2:
            if interrupt == "refusal":
                return "Error: test recipient unavailable"
            if interrupt == "exception":
                raise RuntimeError("test transport exception")
        receipt = await native_send(scheduler, from_aid, to_aid, summary, content)
        if interrupt_once and interrupt == "cancel" and to_aid == 1:
            queued.set()
            await asyncio.Event().wait()
        return receipt

    try:
        with ExitStack() as stack:
            stack.enter_context(patch.object(Scheduler, "send_message", inject))
            guard.protect(stack)
            tool = guard.tool(scheduler)
            for role in ROLES:
                reply = await tool.execute_with_runtime(proposal(guard, contracts[role], role), runtime)
                assert "staged (pass)" in reply
            if interrupt == "cancel":
                task = asyncio.create_task(guard.publish(scheduler))
                try:
                    await asyncio.wait_for(queued.wait(), timeout=5)
                    assert scheduler._message_inbox[1] and not guard.sealed
                finally:
                    task.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await task
            elif interrupt == "exception":
                with pytest.raises(RuntimeError, match="test transport exception"):
                    await guard.publish(scheduler)
            else:
                assert not await guard.publish(scheduler)
            assert not guard.receipts and not guard.sealed
            assert not any(scheduler._message_inbox.values())
            assert guard.events[-1]["status"] == "aborted"
            interrupt_once = False
            assert len(await guard.publish(scheduler)) == 2
            assert guard.sealed and [len(scheduler._message_inbox[aid]) for aid in (1, 2)] == [1, 1]
    finally:
        await cleanup(scheduler)
