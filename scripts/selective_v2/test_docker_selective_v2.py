"""Opt-in V2 runtime regression. Uses real Scheduler/Docker, scripted HTTP only.

Place in projects/qwen_cooperbench_lab/scripts/selective_v2/ and run alone
in a fresh pytest process. Never executes a paid campaign or official grading.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
sys.path.insert(0, str(HERE))
import run_docker_deepseek_team as team


@pytest.mark.asyncio
@pytest.mark.parametrize("with_review", [True, False], ids=["verified-final", "missing-review-blocked"])
async def test_selective_v2_real_scheduler_docker(tmp_path, monkeypatch, with_review):
    # Fail rather than silently running V1 or skipping an essential integration test.
    for name in ("run_docker_deepseek_team", "staged_dispatch", "dispatch_contract_validation",
                 "handoff_admission", "verified_handoff_guard", "verified_team_delivery", "selective_guard"):
        assert Path(sys.modules[name].__file__).resolve().parent == HERE, f"Wrong module: {name}"
    image = os.environ.get("OPENCOLLAB_DOCKER_TEST_IMAGE")
    assert image, "Set OPENCOLLAB_DOCKER_TEST_IMAGE to the existing pinned local image"
    workspace = LAB / "workspaces/docker-deepseek-v1/ip-url-single-r1"
    assert workspace.is_dir(), f"Missing pinned checkout: {workspace}"
    monkeypatch.setenv("OPENCOLLAB_UNBOUNDED_LIMITS", "0")
    # Existing public symbols are deliberate fixtures, not solutions to benchmark tasks.
    source, exports = "dirty_equals/_other.py", "dirty_equals/__init__.py"
    names = {"coder_a": "IsJson", "coder_b": "IsUUID"}
    common = dict(package="dirty_equals", export_file=exports, definition_files=[source],
                  peer=[], other_allowed_paths=["coder_a.txt", "coder_b.txt"],
                  public_tests=["tests/test_other.py"])
    profiles = {role: dict(common, owned=[symbol], feature_tests=[f"tests/test_v2_{role}.py"])
                for role, symbol in names.items()}
    profiles["integrator"] = dict(common, owned=list(names.values()),
                                  feature_tests=["tests/test_v2_coder_a.py", "tests/test_v2_coder_b.py"])
    contract = tmp_path / "contract.json"
    contract.write_text(json.dumps({"profiles": profiles}))
    profile = team.HandoffAdmission.from_file("fixture", contract, tmp_path / "profile", recovery=True, selective=True)
    args = SimpleNamespace(workspace=workspace, image=image, run_dir=tmp_path / "run", task="hash-regex",
                           generous=True, verified_delivery=True, dispatch_contract=True,
                           handoff_recovery=True, selective_guard=True, native_budget=True,
                           native_submit_budget=True, handoff_guard_contract=contract,
                           native_team_tokens=1200000, integrator_tokens=480000,
                           native_steps_per_seat=8, native_output_tokens=2048)
    calls = dict.fromkeys(team.ROLES, 0)
    forced = []
    native_send = team.Scheduler.send_message
    generation = args.run_dir / "generation"
    audit = generation / "dispatch-events.json"

    async def send_and_force_drain(scheduler, from_aid, to_aid, summary, content):
        receipt = await native_send(scheduler, from_aid, to_aid, summary, content)
        if summary == "Host-validated task dispatch":
            forced.append(to_aid)
            await scheduler._drain_ready_message_inboxes()
            assert calls["coder_a"] == calls["coder_b"] == 0
            assert scheduler._message_inbox[to_aid]
            assert to_aid not in scheduler._tasks
        return receipt

    monkeypatch.setattr(team.Scheduler, "send_message", send_and_force_drain)
    # Even an accidental unmocked request must fail before reaching the network.
    original_async_send = httpx.AsyncClient.send
    async def mock_only(client, *a, **kw):
        assert isinstance(client._transport, httpx.MockTransport), "Unexpected live HTTP transport"
        return await original_async_send(client, *a, **kw)
    monkeypatch.setattr(httpx.AsyncClient, "send", mock_only)

    def request(incoming):
        body = json.loads(incoming.content)
        messages = body["messages"]
        prompt = messages[0]["content"]
        role = "integrator" if prompt.startswith("You are the Integrator") else (
            "coder_a" if prompt.startswith("You are Coder A") else "coder_b")
        step = calls[role]
        calls[role] += 1
        history = json.dumps(messages)
        if role != "integrator":
            events = json.loads(audit.read_text())
            assert events[-1]["status"] == "sealed"
            assert "Host-validated task dispatch" in history
        if role == "coder_a":
            # No additional feature test: soft WARN, not verified acceptance.
            actions = [
                ("bash", {"command": "printf 'a\\n' > coder_a.txt"}),
                ("message_agent", {"to_role": "integrator", "summary": "HANDOFF: A", "content": "A ready"}),
                ("submit", {"summary": "A complete with limited evidence"}),
            ]
            assert step < len(actions), "Soft WARN failed to end Coder A turn"
            if step == 2:
                assert "UNVERIFIED RECOVERY ARTIFACT" in history
            chosen = [actions[step]]
        elif role == "coder_b":
            # Two rejected attempts, then a real fix; verifies the independent cap is absent.
            path = "tests/test_v2_b_alternate.py"
            actions = [
                ("bash", {"command": "printf 'b\\n' > coder_b.txt && cat > " + path + " <<'PY'\n"
                            "from dirty_equals import IsUUID\ndef test_fixture_b():\n    assert IsUUID is not None\n    assert False\nPY"}),
                ("submit", {"summary": "First candidate"}),
                ("submit", {"summary": "Repeat only to exercise submission cap"}),
                ("bash", {"command": "sed -i 's/assert False/assert True/' " + path}),
                ("submit", {"summary": "Fixed candidate with alternate test name"}),
            ]
            assert step < len(actions), "Coder B did not finish after correction"
            if step in (2, 3):
                assert "pytest_exit" in history and "Handoff rejected" in history
            chosen = [actions[step]]
        elif step == 0:
            command = (f"cat > {team.REVIEW_DRAFT} <<'PY'\nfrom pathlib import Path\n"
                       "def test_a():\n    assert Path('/workspace/coder_a.txt').read_text() == 'a\\n'\n"
                       "def test_b():\n    assert Path('/workspace/coder_b.txt').read_text() == 'b\\n'\nPY") if with_review else "pwd"
            chosen = [("bash", {"command": command})]
        elif step == 1:
            # Deliberately coarse file claims must normalize in one dispatch batch.
            chosen = [("dispatch_task", {"to_role": target, "scope": f"local/{target}",
                       "revision": profile.contract_version(target),
                       "writes": [{"kind": "file", "path": source}, {"kind": "file", "path": exports}],
                       "requires": ["base:runtime"], "note": "audit-only fixture"}) for target in names]
        elif step == 2:
            chosen = [("submit", {"summary": "Prepared"})]
        elif step == 3:
            assert "Host candidate inventory" in history
            assert "optional_feature_evidence_missing" in history
            a = re.search(r"/tmp/opencollab-coder_a-[0-9a-f]{64}-unverified\.patch", history)[0]
            b = re.search(r"/tmp/opencollab-coder_b-[0-9a-f]{64}-verified\.patch", history)[0]
            chosen = [("bash", {"command": f"git apply {a}" if with_review else f"git apply {a} {b}"})]
        elif with_review and step == 4:
            chosen = [("submit", {"summary": "Incomplete integration"})]
        elif with_review and step == 5:
            assert "pytest_exit" in history and "test_b" in history
            b = re.search(r"/tmp/opencollab-coder_b-[0-9a-f]{64}-verified\.patch", history)[0]
            chosen = [("bash", {"command": f"git apply {b}"})]
        elif with_review and step == 6 or not with_review and step == 4:
            chosen = [("submit", {"summary": "Integrated"})]
        elif not with_review and step in (5, 6, 7):
            assert "frozen_review_unavailable" in history
            chosen = [("bash", {"command": f"echo missing-review-step-{step}"})]
        else:
            pytest.fail(f"Unexpected role/step {role}/{step}")
        return httpx.Response(200, json={
            "id": "offline", "object": "chat.completion", "created": 1, "model": body["model"],
            "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                "role": "assistant", "content": None, "tool_calls": [
                    {"id": f"{role}_{step}_{i}", "type": "function", "function": {
                        "name": name, "arguments": json.dumps(params)}}
                    for i, (name, params) in enumerate(chosen)]}}],
            "usage": {"prompt_tokens": 50, "completion_tokens": 2, "total_tokens": 52}})

    result = await team.run_team(args, "offline", transport=httpx.MockTransport(request))
    assert forced == [1, 2], result
    assert calls == {"integrator": 7 if with_review else 8, "coder_a": 3, "coder_b": 5}, result
    assert not result["stage_errors"], result
    assert not result["capture_errors"], result
    events = json.loads(audit.read_text())
    proposals = [e for e in events if e.get("route") == "proposal"]
    assert len(proposals) == 2 and all(e.get("policy_action") == "normalize" for e in proposals), events
    assert all(len(e["effective_writes"]) == 2 for e in proposals)
    verified = result["verified_delivery"]
    assert verified["coder_submit_cap"] is None
    attempts = verified["coder_submit_attempts"]
    a_attempts = [x for x in attempts if x["role"] == "coder_a"]
    b_attempts = [x for x in attempts if x["role"] == "coder_b"]
    assert len(a_attempts) == 1 and a_attempts[0]["status"] == "abstain"
    assert a_attempts[0]["turn_outcome"] == "submitted_unverified"
    assert [x["status"] for x in b_attempts] == ["fail", "fail", "pass"], attempts
    assert b_attempts[-1]["turn_outcome"] == "submitted_verified"
    rec = result["validation_and_recovery"]
    a = rec["unverified_coder_recovery"]["coder_a"]
    b = rec["verified_coder_deliveries"]["coder_b"]
    assert a["status"] == "abstain" and a["policy_action"] == "warn"
    assert a["delivery_status"] == "unverified" and b["delivery_status"] == "verified"
    assert b["status"] == "pass"
    for item in (a, b, rec["evaluation_candidate"]):
        assert hashlib.sha256(Path(item["path"]).read_bytes()).hexdigest() == item["sha256"]
    checks = json.loads((generation / "handoff-admission/events.json").read_text())
    assert any(e["identity"]["role"] == "coder_b" and e["status"] == "pass" and
               any(f["code"] == "owned_test_nodes_executed" for f in e["findings"]) for e in checks)
    # Mock transport means no official evaluation was performed.
    assert result["evaluations"] == []
    if with_review:
        assert result["framework"]["status"] == "completed", result
        assert rec["final_delivery_status"] == "accepted"
        assert verified["final_capture_matches_verification"]
        assert hashlib.sha256((generation / "accepted-final.patch").read_bytes()).hexdigest() == rec["evaluation_candidate"]["sha256"]
        assert any(x.get("role") == "integrator" and x.get("status") == "fail" for x in verified["attempts"])
    else:
        assert not verified["final_capture_matches_verification"]
        assert rec["final_delivery_status"] == "unverified_progress"
        assert not (generation / "accepted-final.patch").exists()
        assert any(e["identity"]["role"] == "integrator" and e["status"] == "abstain" and
                   e.get("policy_action") == "block" and any(f["code"] == "frozen_review_unavailable" for f in e["findings"]) for e in checks)
