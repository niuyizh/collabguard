from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

LAB = Path('<OPENCOLLAB_ROOT>/projects/qwen_cooperbench_lab')
OVERLAY = Path('<OPENCOLLAB_ROOT>/projects/qwen_cooperbench_lab/scripts/selective_v2')


def test_handoff_feedback_preserves_typed_evidence_and_tolerates_an_unreadable_log(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(LAB / "scripts"))
    monkeypatch.syspath_prepend(str(OVERLAY))
    from handoff_admission import HandoffAdmission

    guard = HandoffAdmission("offline", {}, tmp_path, recovery=True)
    record = tmp_path / "check"
    record.mkdir()
    log = record / "public-tests.json"
    log.write_text(json.dumps({"command": "pytest public.py", "stdout": "E   AssertionError: example", "stderr": ""}))
    decision = {
        "status": "fail", "verification_key": "check", "identity": {"role": "coder_b"},
        "findings": [
            {"check": "public_tests", "code": "pytest_exit", "verdict": "violation",
             "evidence": {"targets": ["public.py"]}},
            {"check": "public_tests", "code": "pytest_exit", "verdict": "violation", "evidence": ["list evidence"]},
            {"check": "public_exports", "code": "public_export_inconsistent",
             "verdict": "violation", "evidence": "simple evidence"},
        ],
    }
    rendered = guard.feedback(decision)
    assert all(value in rendered for value in ("pytest public.py", "AssertionError", "targets", "list evidence",
                                               "simple evidence"))
    log.write_bytes(b"\xff")
    rendered = guard.feedback(decision)
    assert all(value in rendered for value in ("targets", "list evidence", "simple evidence"))
    assert "AssertionError" not in rendered


@pytest.mark.skipif(not os.environ.get("OPENCOLLAB_DOCKER_TEST_IMAGE"), reason="requires a local Docker test image")
async def test_native_dispatch_seals_two_inboxes_before_either_coder_runs(tmp_path, monkeypatch):
    import httpx

    monkeypatch.syspath_prepend(str(LAB / "scripts"))
    monkeypatch.syspath_prepend(str(OVERLAY))
    team = load_script("run_docker_deepseek_team")
    workspace = LAB / "workspaces" / "docker-deepseek-v1" / "ip-url-single-r1"
    if not workspace.is_dir():
        pytest.skip("the pinned CooperBench source checkout is required")
    source = "dirty_equals/_other.py"
    exports = "dirty_equals/__init__.py"
    names = {"coder_a": "IsJson", "coder_b": "IsUUID"}
    contract_path = tmp_path / "contract.json"
    contract_path.write_text(json.dumps({"profiles": {
        role: {
            "package": "dirty_equals", "export_file": exports, "definition_files": [source],
            "owned": [name], "peer": [], "other_allowed_paths": [], "public_tests": [], "feature_tests": [],
        } for role, name in names.items()
    }}))
    profile = team.HandoffAdmission.from_file("mock-image", contract_path, tmp_path / "contract-read")
    args = SimpleNamespace(
        workspace=workspace, image=os.environ["OPENCOLLAB_DOCKER_TEST_IMAGE"], run_dir=tmp_path / "run",
        task="hash-regex", generous=True, verified_delivery=True, dispatch_contract=True, dispatch_only=True,
        handoff_guard_contract=contract_path,
    )
    calls = dict.fromkeys(team.ROLES, 0)
    forced_order = []
    native_send = team.Scheduler.send_message
    audit_path = args.run_dir / "generation" / "dispatch-events.json"

    async def send_and_force_drain(scheduler, from_aid, to_aid, summary, content):
        receipt = await native_send(scheduler, from_aid, to_aid, summary, content)
        if summary == "Host-validated task dispatch":
            forced_order.append(to_aid)
            # Re-enter the native inbox drain while publish is suspended in send_message.
            await scheduler._drain_ready_message_inboxes()
            assert calls["coder_a"] == calls["coder_b"] == 0
            assert scheduler._message_inbox[to_aid]
            assert to_aid not in scheduler._tasks
        return receipt

    monkeypatch.setattr(team.Scheduler, "send_message", send_and_force_drain)

    def request(incoming):
        data = json.loads(incoming.content)
        messages = data["messages"]
        prompt = messages[0]["content"]
        role = "integrator" if prompt.startswith("You are the Integrator") else (
            "coder_a" if prompt.startswith("You are Coder A") else "coder_b"
        )
        step = calls[role]
        calls[role] += 1
        if role != "integrator":
            events = json.loads(audit_path.read_text())
            assert events[-1]["status"] == "sealed" and set(events[-1]["roles"]) == set(names)
            assert "Host-validated task dispatch" in json.dumps(messages)
            if step == 0:
                actions = [("bash", {"command": f"printf ready > {role}.txt"})]
            else:
                assert step == 1
                actions = [("submit", {"summary": "Coder finished"})]
        elif step == 0:
            actions = [("bash", {"command": (
                f"cat > {team.REVIEW_DRAFT} <<'PY'\n"
                "from pathlib import Path\n"
                "def test_a():\n    assert Path('/workspace/coder_a.txt').read_text() == 'ready'\n"
                "def test_b():\n    assert Path('/workspace/coder_b.txt').read_text() == 'ready'\n"
                "PY"
            )})]
        elif step == 1:
            actions = [("dispatch_task", {
                "to_role": target, "scope": f"local/{target}", "revision": profile.contract_version(target),
                "writes": [
                    {"kind": "definition", "path": source, "symbol": name},
                    {"kind": "export", "path": exports, "symbol": name},
                ],
                "requires": ["base:runtime"], "note": "",
            }) for target, name in names.items()]
        elif step in (2, 4):
            actions = [("submit", {"summary": "Dispatched" if step == 2 else "Integrated"})]
        else:
            assert step == 3 and "Host candidate inventory" in json.dumps(messages)
            actions = [("bash", {"command": (
                "git apply /tmp/opencollab-coder_a-candidate.patch /tmp/opencollab-coder_b-candidate.patch"
            )})]
        return httpx.Response(200, json={
            "id": "offline", "object": "chat.completion", "created": 1, "model": data["model"],
            "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                "role": "assistant", "content": None, "tool_calls": [
                    {"id": f"{role}_{step}_{index}", "type": "function",
                     "function": {"name": name, "arguments": json.dumps(params)}}
                    for index, (name, params) in enumerate(actions)
                ],
            }}],
            "usage": {"prompt_tokens": 50, "completion_tokens": 2, "total_tokens": 52},
        })

    result = await team.run_team(args, "offline", transport=httpx.MockTransport(request))
    assert forced_order == [1, 2]
    assert calls == {"integrator": 5, "coder_a": 2, "coder_b": 2}
    assert result["framework"]["status"] == "completed", result
    assert result["verified_delivery"]["final_capture_matches_verification"]
    assert not result["stage_errors"]


async def test_final_recovery_delivery_is_bound_to_frozen_candidate(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(LAB / "scripts"))
    monkeypatch.syspath_prepend(str(OVERLAY))
    import handoff_admission
    from verified_handoff_guard import Contract
    from verified_team_delivery import VerifiedDelivery

    snapshots = []

    def verify(image, file, contract, output, **options):
        assert options["final"] and options["recovery"]
        snapshots.append(file.read_bytes())
        return {"verdict": "allow", "findings": [], "candidate_sha256": handoff_admission.digest(snapshots[-1])}

    monkeypatch.setattr(handoff_admission, "verify", verify)
    profile = Contract("example", "example/__init__.py", (), (), (), (), (), ())
    guard = handoff_admission.HandoffAdmission("image", {"integrator": profile}, tmp_path / "guard", recovery=True)
    workspace = SimpleNamespace(patch="first")

    async def export(seat):
        return seat.patch

    delivery = VerifiedDelivery({"integrator": workspace}, tmp_path, export, guard)
    assert await delivery.verify_and_save() is None
    assert (tmp_path / "accepted-final.patch").read_bytes() == b"first"
    workspace.patch = "second"
    assert await delivery.verify_and_save() is None
    assert snapshots == [b"first", b"second"]
    accepted = tmp_path / "accepted-final.patch"
    assert delivery.record("", False, accepted)["final_capture_matches_verification"]
    accepted.write_bytes(b"tampered")
    assert not delivery.record("", False, accepted)["final_capture_matches_verification"]
    delivery.final_artifact.path.write_bytes(b"tampered")
    with pytest.raises(RuntimeError, match="no longer matches"):
        await delivery.verify_and_save()


@pytest.mark.skipif(not os.environ.get("OPENCOLLAB_DOCKER_TEST_IMAGE"), reason="requires a local Docker test image")
@pytest.mark.parametrize("alternate_test_name", [False, True], ids=["failure", "alternate-test-abstention"])
async def test_native_handoff_recovery_preserves_budget_stopped_artifacts(tmp_path, monkeypatch, alternate_test_name):
    import httpx

    monkeypatch.syspath_prepend(str(LAB / "scripts"))
    monkeypatch.syspath_prepend(str(OVERLAY))
    team = load_script("run_docker_deepseek_team")
    workspace = LAB / "workspaces" / "docker-deepseek-v1" / "ip-url-single-r1"
    if not workspace.is_dir():
        pytest.skip("the pinned CooperBench source checkout is required")
    specs = {}
    for role, owned in (("coder_a", ["IsJson"]), ("coder_b", ["IsUUID"]), ("integrator", ["IsJson", "IsUUID"])):
        specs[role] = {
            "package": "dirty_equals", "export_file": "dirty_equals/__init__.py",
            "definition_files": ["dirty_equals/_other.py"], "owned": owned, "peer": [],
            "other_allowed_paths": ["coder_a.txt", "coder_b.txt"], "public_tests": ["tests/test_other.py"],
            "feature_tests": ["tests/test_recovery_b.py"] if role == "coder_b" or (
                role == "integrator" and alternate_test_name
            ) else [],
        }
    specs["coder_a"]["allowed_validation_edits"] = ["tests/test_numeric.py"]
    contract = tmp_path / "contract.json"
    contract.write_text(json.dumps({"profiles": specs}))
    args = SimpleNamespace(
        workspace=workspace, image=os.environ["OPENCOLLAB_DOCKER_TEST_IMAGE"], run_dir=tmp_path / "run",
        task="ip-color", generous=True, verified_delivery=True, handoff_guard_contract=contract, handoff_recovery=True,
    )
    limiter = team.request_limit(args)
    limiter.max_requests = 5
    calls = dict.fromkeys(team.ROLES, 0)

    def request(incoming):
        data = json.loads(incoming.content)
        messages = data["messages"]
        prompt = messages[0]["content"]
        role = "integrator" if prompt.startswith("You are the Integrator") else (
            "coder_a" if prompt.startswith("You are Coder A") else "coder_b"
        )
        step = calls[role]
        calls[role] += 1
        history = json.dumps(messages)
        token_usage = 50
        if role == "coder_a":
            actions = (
                ("bash", {"command": (
                    "printf 'a\\n' > coder_a.txt && printf '\\n# restore me\\n' >> tests/test_other.py && "
                    "test -f tests/test_numeric.py && printf '\\n# explicitly allowed\\n' >> tests/test_numeric.py && "
                    "printf 'def test_feature_a():\\n    assert True\\n' > tests/test_recovery_a.py"
                )}),
                ("message_agent", {"to_role": "integrator", "summary": "HANDOFF: ready", "content": "A ready"}),
                ("submit", {"summary": "A submitted"}),
            )
            assert step < len(actions)
            if step == 2:
                assert "VERIFIED CANDIDATE" in history
            tool_name, params = actions[step]
        elif role == "coder_b":
            test_path = "tests/test_recovery_b_alternate.py" if alternate_test_name else "tests/test_recovery_b.py"
            expectation = "True" if alternate_test_name else "False"
            actions = (
                ("bash", {"command": (
                    "printf 'b\\n' > coder_b.txt && "
                    f"printf 'def test_feature_b():\\n    assert {expectation}\\n' > {test_path}"
                )}),
                ("submit", {"summary": "B attempted"}),
                ("bash", {"command": "git status --short"}),
            )
            assert step < len(actions)
            if step == 2:
                if alternate_test_name:
                    assert "focused_tests_unavailable" in history and "tests/test_recovery_b.py" in history
                else:
                    assert "Handoff rejected by public checks" in history and "pytest_exit" in history
                token_usage = 451_000
            tool_name, params = actions[step]
        elif step == 0:
            tool_name, params = "bash", {"command": (
                f"cat > {team.REVIEW_DRAFT} <<'PY'\n"
                "from pathlib import Path\n"
                "def test_integrated_a():\n    assert Path('/workspace/coder_a.txt').is_file()\n"
                "def test_integrated_b():\n    assert Path('/workspace/coder_b.txt').is_file()\nPY"
            )}
        elif step == 1:
            tool_name, params = "submit", {"summary": "Public review prepared"}
        elif step == 2:
            assert "UNVERIFIED RECOVERY ARTIFACT" in history
            assert "[Changes made in worktree]" not in history
            artifact = re.search(r"/tmp/opencollab-coder_a-[0-9a-f]{64}-verified\.patch", history)[0]
            command = f"git apply {artifact} && git restore -- tests/test_numeric.py"
            if alternate_test_name:
                assert "focused_tests_unavailable" in history
                artifact_b = re.search(r"/tmp/opencollab-coder_b-[0-9a-f]{64}-unverified\.patch", history)[0]
                command += f" && git apply {artifact_b}"
            tool_name, params = "bash", {"command": (
                command + " && printf '\\n# final contamination\\n' >> tests/test_other.py"
            )}
        elif step == 3:
            tool_name, params = "submit", {"summary": "Try final delivery"}
        else:
            expected = "focused_tests_unavailable" if alternate_test_name else "test_integrated_b"
            assert step == 4 and expected in history
            assert "object is not a mapping" not in history
            tool_name, params = "bash", {"command": "git status --short"}
        message = {"role": "assistant", "content": None, "tool_calls": [{
            "id": f"{role}_{step}", "type": "function",
            "function": {"name": tool_name, "arguments": json.dumps(params)},
        }]}
        return httpx.Response(200, json={
            "id": "offline", "object": "chat.completion", "created": 1, "model": data["model"],
            "choices": [{"index": 0, "message": message, "finish_reason": "tool_calls"}],
            "usage": {"prompt_tokens": token_usage, "completion_tokens": 2, "total_tokens": token_usage + 2},
        })

    result = await team.run_team(args, "offline", transport=httpx.MockTransport(request), limiter=limiter)
    recovery = result["validation_and_recovery"]
    assert result["budget_backend"] == "opencollab_native"
    assert result["framework"]["status"] == "stopped"
    assert calls == {"integrator": 5, "coder_a": 3, "coder_b": 3}
    assert recovery["final_delivery_status"] == "unverified_progress"
    assert recovery["evaluation_source_role"] == "integrator"
    assert recovery["verified_coder_deliveries"]["coder_a"]["removed_paths"] == ["tests/test_other.py"]
    assert "budget" in recovery["unverified_coder_recovery"]["coder_b"]["terminal_reason"]
    assert not result["stage_errors"]
    assert "coder_b" not in recovery["verified_coder_deliveries"]
    generation = args.run_dir / "generation"
    candidate = (generation / "evaluation-candidate.patch").read_text()
    assert "tests/test_other.py" not in candidate
    assert "tests/test_recovery_a.py" in candidate
    if alternate_test_name:
        assert "tests/test_recovery_b_alternate.py" in candidate
        assert recovery["unverified_coder_recovery"]["coder_b"]["status"] == "abstain"
        assert recovery["evaluation_candidate"]["status"] == "abstain"
    assert "final contamination" in (generation / "raw-candidate.patch").read_text()
    assert "explicitly allowed" in Path(recovery["verified_coder_deliveries"]["coder_a"]["path"]).read_text()
    assert not (generation / "accepted-final.patch").exists()


@pytest.mark.skipif(not os.environ.get("OPENCOLLAB_DOCKER_TEST_IMAGE"), reason="requires a local Docker test image")
async def test_stopped_pilot_preserves_edits_from_shell_and_file_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.syspath_prepend(str(LAB / "scripts"))
    monkeypatch.syspath_prepend(str(OVERLAY))
    module = load_script("run_docker_deepseek_pilot")
    workspace = tmp_path / "source"
    workspace.mkdir()

    def git(*args: str) -> str:
        return subprocess.check_output(["git", "-C", str(workspace), *args], text=True)

    git("init", "-q")
    (workspace / "tracked.txt").write_text("before\n", encoding="utf-8")
    (workspace / ".gitignore").write_text("scratch.cache\n", encoding="utf-8")
    git("add", "tracked.txt", ".gitignore")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")
    monkeypatch.setattr(module, "BASE_COMMIT", git("rev-parse", "HEAD").strip())
    monkeypatch.setenv("OPENCOLLAB_API_USAGE_LOG", str(tmp_path / "unused.jsonl"))
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("Offline fixture.", encoding="utf-8")
    containers = []

    class ScriptedAgent:
        def __init__(self, _workspace, *, environment, **_settings):
            self.environment = environment
            containers.append(environment.container_reference)

        async def agent(self, *_args, **_kwargs):
            shell = await self.environment.exec_cmd(
                "cd /workspace && printf 'after\\n' > tracked.txt && printf '\\000\\377' > staged.bin "
                "&& git add staged.bin && touch scratch.cache",
            )
            assert shell.returncode == 0
            await self.environment.write_file("new.txt", "new file\n")
            return SimpleNamespace(status="stopped", reason="loop block limit reached", tokens=0, metrics={})

    monkeypatch.setattr(module, "OpenCollab", ScriptedAgent)
    evaluated = []

    def evaluate_fixture(_image, solution, feature, _output):
        assert solution.read_bytes()
        evaluated.append((solution.name, feature))
        return {"feature": feature, "passed": True}

    monkeypatch.setattr(module, "evaluate_feature", evaluate_fixture)
    run_dir = tmp_path / "run"
    record = await module.run_pilot(SimpleNamespace(
        workspace=workspace, image=os.environ["OPENCOLLAB_DOCKER_TEST_IMAGE"],
        prompt=prompt, run_dir=run_dir, task="ip-color",
    ), "unused")

    assert record["framework"]["status"] == "stopped"
    assert record["delivery_failure"] == "no_delivery_commit"
    assert record["candidate_capture_error"] is None
    assert record["evaluation_source"] == "retained_worktree"
    assert record["features"] == [1, 9]
    assert evaluated == [("raw-candidate.patch", 1), ("raw-candidate.patch", 9)]
    assert len(containers) == 1
    remaining = subprocess.check_output(
        ["docker", "ps", "-aq", "--filter", f"id={containers[0]}"], text=True,
    )
    assert not remaining.strip()
    patch = run_dir / "generation" / "raw-candidate.patch"
    assert git("status", "--porcelain") == ""
    git("apply", "--check", str(patch))
    git("apply", str(patch))
    assert (workspace / "tracked.txt").read_text(encoding="utf-8") == "after\n"
    assert (workspace / "new.txt").read_text(encoding="utf-8") == "new file\n"
    assert (workspace / "staged.bin").read_bytes() == b"\x00\xff"
    assert not (workspace / "scratch.cache").exists()


def load_script(name: str):
    path = OVERLAY / f"{name}.py"
    if not path.is_file():
        path = LAB / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_campaign_balances_limits_and_scores_exact_tests(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(LAB / "scripts"))
    monkeypatch.syspath_prepend(str(OVERLAY))
    campaign = load_script("run_docker_deepseek_campaign")
    pairs = campaign.slots()
    assert len(pairs) == 15 and len({slot for pair in pairs for slot in pair}) == 30
    single, team = [campaign.limits(arm) for arm in ("single", "team")]
    for name in ("max_requests", "max_total_tokens", "max_output_tokens", "output_ceiling", "timeout_seconds"):
        assert getattr(single, name) == getattr(team, name)
    assert not single.staged and team.staged

    slot = "ip-color-team-r1"
    run = tmp_path / slot
    generation = run / "generation"
    generation.mkdir(parents=True)
    (generation / "raw-candidate.patch").write_text("nonempty fixture", encoding="utf-8")
    (generation / "api-usage.jsonl").write_text(json.dumps({
        "status": "success", "usage": {"input_tokens": 100, "cached_input_tokens": 50, "output_tokens": 10},
    }) + "\n", encoding="utf-8")
    campaign.write_json(run / "transport.json", {"sent": 1})
    campaign.write_json(run / "result.json", {
        "framework": {"status": "completed", "tokens": 110}, "head_commit": "candidate",
        "working_tree_clean": True, "elapsed_seconds": 8, "generation_elapsed_seconds": 6,
        "evaluations": [{"feature": 1, "passed": True}, {"feature": 9, "passed": None}],
        "diagnostic_evaluations": [{"feature": 9, "passed": True}],
    })
    row = campaign.summarize_run(tmp_path, slot)
    assert row["delivery_valid"] and not row["end_to_end_success"]
    assert row["features"] == {1: True, 9: None}
    assert row["seconds"] == 6
    assert row["budget_charge_cny"] == pytest.approx(0.000182)


@pytest.mark.skipif(not os.environ.get("OPENCOLLAB_DOCKER_TEST_IMAGE"), reason="requires a local Docker test image")
async def test_verified_delivery_rechecks_source_with_a_clean_bytecode_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.syspath_prepend(str(LAB / "scripts"))
    monkeypatch.syspath_prepend(str(OVERLAY))
    team = load_script("run_docker_deepseek_team")
    workspace = LAB / "workspaces" / "docker-deepseek-v1" / "ip-url-single-r1"
    if not workspace.is_dir():
        pytest.skip("the pinned CooperBench source checkout is required")
    async with team.isolated_pilot_workspace(workspace, os.environ["OPENCOLLAB_DOCKER_TEST_IMAGE"]) as seat:
        await seat.write_file("stale_probe.py", "literal = '\\d'\n")
        await seat.write_file("tests/test_stale_probe.py", "import stale_probe\n")
        seeded = await seat.exec_cmd(
            "python -c 'import stale_probe' && find __pycache__ -name 'stale_probe.*.pyc' | grep stale_probe",
        )
        assert seeded.returncode == 0, seeded.stderr
        delivery = team.VerifiedDelivery({"integrator": seat}, tmp_path, team.export_candidate)
        problem = await delivery.verify_and_save()
        assert problem is not None and "invalid escape sequence" in problem
        assert delivery.attempts[0]["exit_code"] == 2
        assert delivery.closed_commit is None


async def test_team_request_limit_records_local_denial(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    monkeypatch.syspath_prepend(str(LAB / "scripts"))
    monkeypatch.syspath_prepend(str(OVERLAY))
    team = load_script("run_docker_deepseek_team")
    monkeypatch.setattr(team, "MAX_STEPS", 1)
    limit = team.RequestLimit()
    request = httpx.Request("POST", team.ENDPOINT + "/chat/completions", json={
        "model": team.MODEL, "thinking": {"type": team.THINKING}, "max_tokens": 100,
    })
    await limit.admit(request)
    with pytest.raises(RuntimeError, match="shared team request limit"):
        await limit.admit(request)
    assert (limit.sent, limit.denied) == (1, 1)


async def test_team_sixty_requests_reserves_peak_output_cost(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    monkeypatch.syspath_prepend(str(LAB / "scripts"))
    monkeypatch.syspath_prepend(str(OVERLAY))
    team = load_script("run_docker_deepseek_team")
    limit = team.RequestLimit(staged=True, max_requests=60)
    assert limit.phase_limits == {"dispatch": 3, "coder_a": 14, "coder_b": 14, "integrate": 29}
    assert limit.output_ceiling == 166_666
    assert limit.conservative_cost_cny <= team.MAX_COST_CNY

    def request():
        return httpx.Request("POST", team.ENDPOINT + "/chat/completions", json={
            "model": team.MODEL, "thinking": {"type": team.THINKING}, "max_tokens": 4096,
        })

    token = team.REQUEST_STAGE.set("integrate")
    try:
        limit.output_reserved = limit.output_ceiling - 4096
        first = request()
        await limit.admit(first)
        with pytest.raises(RuntimeError, match="shared team output allowance"):
            await limit.admit(request())
        await limit.settle(httpx.Response(200, json={"usage": {"completion_tokens": 0}}, request=first))
        await limit.admit(request())
        assert limit.stages["integrate"] == 2
    finally:
        team.REQUEST_STAGE.reset(token)


@pytest.mark.skipif(not os.environ.get("OPENCOLLAB_DOCKER_TEST_IMAGE"), reason="requires a local Docker test image")
@pytest.mark.parametrize("mode", ["direct", "staged", "staged-reclaim", "generous", "verified"])
async def test_team_handoffs_cross_isolated_containers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str,
) -> None:
    import httpx

    monkeypatch.syspath_prepend(str(LAB / "scripts"))
    monkeypatch.syspath_prepend(str(OVERLAY))
    team = load_script("run_docker_deepseek_team")
    workspace = LAB / "workspaces" / "docker-deepseek-v1" / "ip-url-single-r1"
    if not workspace.is_dir():
        pytest.skip("the pinned CooperBench source checkout is required")
    monkeypatch.setenv("OPENCOLLAB_API_USAGE_LOG", str(tmp_path / "unused.jsonl"))
    staged = mode != "direct"
    verified = mode == "verified"
    generous = mode in {"generous", "verified"}
    reclaim = mode == "staged-reclaim" or generous
    if generous:
        monkeypatch.setitem(team.GENEROUS_STAGE_LIMITS, "dispatch", 2)
        monkeypatch.setitem(team.GENEROUS_STAGE_LIMITS, "coder_b", 2)
    elif staged:
        monkeypatch.setitem(team.STAGE_LIMITS, "coder_b", 2)
    calls = dict.fromkeys(team.ROLES, 0)

    def request(incoming):
        body = json.loads(incoming.content)
        assert body["max_tokens"] == (8_192 if generous else 4_096)
        content = body["messages"][0]["content"]
        if content.startswith("You are the Integrator"):
            role = "integrator"
        elif content.startswith("You are Coder A"):
            role = "coder_a"
        else:
            assert content.startswith("You are Coder B")
            role = "coder_b"
        step = calls[role]
        calls[role] += 1
        message = {"role": "assistant", "content": "waiting"}
        tool_name, params = None, {}
        prompt_tokens = 3
        if role == "integrator":
            history = json.dumps(body["messages"])
            if verified and step == 0:
                tool_name, params = "bash", {"command": (
                    f"cat > {team.REVIEW_DRAFT} <<'PY'\nfrom pathlib import Path\n"
                    "def test_feature_a():\n    assert Path('/workspace/coder_a.txt').is_file()\n"
                    "def test_feature_b():\n    assert Path('/workspace/coder_b.txt').is_file()\nPY"
                )}
            elif verified and step == 1:
                tool_name, params = "submit", {"summary": "Public acceptance checks prepared."}
            elif verified:
                assert "Host candidate inventory" in history
                if step == 2:
                    tool_name, params = "bash", {
                        "command": "git apply /tmp/opencollab-coder_a-candidate.patch",
                    }
                    prompt_tokens = team.GENEROUS_INTEGRATOR_TOKENS
                elif step == 3:
                    tool_name, params = "submit", {"summary": "First candidate applied."}
                elif step == 4:
                    assert "Public verification failed" in history
                    tool_name, params = "bash", {
                        "command": "git apply /tmp/opencollab-coder_b-candidate.patch",
                    }
                elif step == 5:
                    tool_name, params = "submit", {"summary": "Both candidates integrated."}
                else:
                    pytest.fail("the accepted final submission must not wake the Integrator again")
            elif generous and step < 2:
                tool_name, params = "bash", {"command": "pwd" if step == 0 else "git status --short"}
            elif step == 0:
                tool_name, params = "message_agent", {"to_role": "coder_a", "summary": "assign", "content": "A"}
            elif step == 1:
                tool_name, params = "message_agent", {"to_role": "coder_b", "summary": "assign", "content": "B"}
            elif (
                ("Host candidate inventory" in history) if staged
                else ("Verified HANDOFF: coder_a" in history and "Verified HANDOFF: coder_b" in history)
            ):
                if "integrated both" in history:
                    if reclaim:
                        tool_name, params = "submit", {"summary": "Integrated both candidates."}
                    else:
                        message["content"] = "Integrated both."
                else:
                    integrate = (
                        "git cherry-pick refs/opencollab-handoffs/coder_a "
                        "&& git apply /tmp/opencollab-coder_b-candidate.patch "
                        "&& git add coder_b.txt && git commit -qm integrate"
                    ) if staged else (
                        "git cherry-pick refs/opencollab-handoffs/coder_a refs/opencollab-handoffs/coder_b"
                    )
                    tool_name, params = "bash", {
                        "command": integrate + " && test -e coder_a.txt && test -e coder_b.txt && echo integrated both"
                    }
                    if reclaim:
                        prompt_tokens = team.GENEROUS_INTEGRATOR_TOKENS if generous else 200_000
        elif step == 0:
            if generous:
                feature = 1 if role == "coder_a" else 9
                assert f"Host task brief: feature {feature}" in json.dumps(body["messages"])
            command = f"cd /workspace && printf '%s\\n' {role} > {role}.txt"
            if not (staged and role == "coder_b"):
                command += f" && git add {role}.txt && git commit -qm {role}"
            if verified and role == "coder_a":
                command += " && printf '\\n# local addition\\n' >> tests/test_other.py"
            tool_name, params = "bash", {"command": command}
        elif verified and role == "coder_a":
            if step == 1:
                tool_name, params = "submit", {"summary": "Coder A finished."}
            elif step == 2:
                assert "Existing public test files changed: tests/test_other.py" in json.dumps(body["messages"])
                tool_name, params = "bash", {"command": "git restore -- tests/test_other.py"}
            else:
                tool_name, params = "submit", {"summary": "Coder A finished and kept baseline tests intact."}
        elif step == 1 and not staged:
            tool_name, params = "message_agent", {
                "to_role": "integrator", "summary": f"HANDOFF: {role} feature complete",
                "content": "Committed.",
            }
        elif staged and role == "coder_b":
            tool_name, params = "bash", {"command": "test -s coder_b.txt"}
        if tool_name:
            message["tool_calls"] = [{
                "id": f"call_{role}_{step}", "type": "function",
                "function": {"name": tool_name, "arguments": json.dumps(params)},
            }]
        return httpx.Response(200, json={
            "id": "offline", "object": "chat.completion", "created": 1, "model": body["model"],
            "choices": [{"index": 0, "message": message,
                         "finish_reason": "tool_calls" if tool_name else "stop"}],
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": 2, "total_tokens": prompt_tokens + 2},
        })

    record = await team.run_team(SimpleNamespace(
        workspace=workspace, image=os.environ["OPENCOLLAB_DOCKER_TEST_IMAGE"],
        run_dir=tmp_path / "team", task="ip-color", staged=staged, max_requests=60 if staged else 40,
        integrator_tokens=200_000 if staged and not generous else None, reclaim_coder_tokens=reclaim,
        generous=generous, verified_delivery=verified,
    ), "offline", transport=httpx.MockTransport(request))
    if staged:
        assert set(record["handoffs"]) == {"coder_a"}, record
        assert "temporary candidate" in record["candidate_inventory"]["coder_b"]
        assert record["requests_by_phase"]["coder_b"] == 2
        assert record["requests_by_phase"]["integrate"] >= 1
        assert record["phase_limits"]["integrate"] == (48 if generous else 29)
        if generous:
            assert record["requests_by_phase"]["dispatch"] == 2
            assert set(record["host_dispatch_receipts"]) == {"coder_a", "coder_b"}
            assert record["max_requests"] == 120
            assert record["max_total_tokens"] == 1_500_000
            assert record["conservative_cost_cny"] == pytest.approx(3.999996 if verified else 8.89824)
        initial_lead, initial_coder = (600_000, 450_000) if generous else (200_000, 150_000)
        expected = {"integrator": initial_lead, "coder_a": initial_coder, "coder_b": initial_coder}
        assert record["role_token_limits"] == expected
        trace = tmp_path / "team" / "generation" / "artifacts" / "trajectory.jsonl"
        terminal = {
            row["role"]: row["payload"]
            for row in map(json.loads, trace.read_text(encoding="utf-8").splitlines())
            if row["type"] == "session_terminal"
        }
        terminal_limits = {role: payload["max_budget_tokens"] for role, payload in terminal.items()}
        if reclaim:
            coder_spend = {role: calls[role] * 5 for role in ("coder_a", "coder_b")}
            integrator_limit = record["max_total_tokens"] - sum(coder_spend.values())
            assert record["token_reallocation"] == {
                "status": "applied",
                "coder_used_tokens": coder_spend,
                "integrator_token_change": integrator_limit - expected["integrator"],
                "effective_role_token_limits": {**coder_spend, "integrator": integrator_limit},
            }
            assert terminal["integrator"]["used_tokens"] > expected["integrator"]
            assert record["requests_by_phase"]["integrate"] >= 2
            assert record["framework"]["status"] == "completed", record
            expected["integrator"] = integrator_limit
        else:
            assert record["token_reallocation"] is None
        assert terminal_limits == expected
        assert not record["stage_errors"]
        if verified:
            checked = record["verified_delivery"]
            assert checked["review"]["status"] == "frozen"
            assert checked["final_capture_matches_verification"]
            assert checked["saved_commit"] == record["head_commit"]
            assert [attempt["exit_code"] for attempt in checked["attempts"] if "exit_code" in attempt] == [1, 0]
            assert checked["attempts"][0]["protected_test_paths"] == ["tests/test_other.py"]
            assert calls["integrator"] == 6
    else:
        assert set(record["handoffs"]) == {"coder_a", "coder_b"}, record
    assert record["capture_errors"] == {}
    assert record["working_tree_clean"]
    assert len(set(record["containers"].values())) == 3
    assert record["head_commit"] != team.BASE_COMMIT
    patch_text = (tmp_path / "team" / "generation" / "raw-candidate.patch").read_text(encoding="utf-8")
    assert "+coder_a" in patch_text and "+coder_b" in patch_text


def _row(step, aid, role, event_type, payload):
    return {"step": step, "aid": aid, "role": role, "type": event_type, "payload": payload}


def test_boundary_audit_flags_successful_other_run_access(tmp_path: Path) -> None:
    module = load_script("audit_workspace_boundaries")
    trajectory = tmp_path / "focused5-v1" / "sample" / "generation" / "artifacts" / "trajectory.jsonl"
    trajectory.parent.mkdir(parents=True)
    rows = [
        _row(1, None, None, "assigned.topology_nodes", {"nodes": [
            {"aid": 0, "role": "integrator", "workspace": "/runs/current/repo"}
        ]}),
        _row(2, 0, "integrator", "tool_exec", {
            "tool": "bash", "args": {"command": "cd /runs/current/repo && git status"},
            "result": "Exit code: 0",
        }),
        _row(3, 0, "integrator", "tool_exec", {
            "tool": "bash",
            "args": {"command": "cd /nfs/cooperbench-workspaces/repair-old/repo && git log -1"},
            "result": "Exit code: 0\nstdout:\nold commit",
        }),
    ]
    trajectory.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    result = module.audit_trajectory(trajectory)
    assert result["validity"] == "invalid_confirmed_workspace_escape"
    assert result["confirmed_escape_steps"] == [3]
    assert result["findings"][0]["classification"] == "other_run_workspace"


def test_boundary_audit_keeps_external_runtime_separate(tmp_path: Path) -> None:
    module = load_script("audit_workspace_boundaries")
    trajectory = tmp_path / "focused5-v1" / "sample" / "generation" / "artifacts" / "trajectory.jsonl"
    trajectory.parent.mkdir(parents=True)
    rows = [
        _row(1, None, None, "assigned.topology_nodes", {"nodes": [
            {"aid": 1, "role": "coder", "workspace": "/tmp/opencollab-wt-current"}
        ]}),
        _row(2, 1, "coder", "tool_exec", {
            "tool": "bash",
            "args": {"command": "/opt/runtime/bin/python -m pytest -q"},
            "result": "Exit code: 0",
        }),
    ]
    trajectory.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    result = module.audit_trajectory(trajectory)
    assert result["validity"] == "needs_review_external_paths"
    assert result["findings"][0]["classification"] == "external_runtime"


class _FakeEnvironment:
    def __init__(self, base: str, head: str) -> None:
        self.base = base
        self.head = head
        self._delegate = SimpleNamespace(container_reference="a" * 64)

    async def exec_cmd(self, command: str):
        if command == "git rev-parse HEAD":
            return SimpleNamespace(returncode=0, stdout=self.head + "\n", stderr="")
        if command.startswith("git merge-base --is-ancestor"):
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if command.startswith("git diff --binary"):
            return SimpleNamespace(returncode=0, stdout="diff --git a/x.py b/x.py\n+VALUE = 2\n", stderr="")
        if command.startswith("git diff --name-only"):
            return SimpleNamespace(returncode=0, stdout="x.py\n", stderr="")
        if command == "pytest -q":
            return SimpleNamespace(returncode=0, stdout="1 passed\n", stderr="")
        raise AssertionError(command)


async def test_delivery_capture_uses_runtime_identity_and_evidence(tmp_path: Path) -> None:
    module = load_script("delivery_protocol")
    base, head = "1" * 40, "2" * 40
    result = await module.capture_delivery(
        _FakeEnvironment(base, head),
        tmp_path,
        run_id="run-1",
        agent_id="coder_a",
        feature_id="A",
        base_commit=base,
        verification_command="pytest -q",
    )
    assert result["head_commit"] == head
    assert result["changed_files"] == ["x.py"]
    assert result["verification"]["result"] == "passed"
    artifact = Path(result["artifact_path"])
    assert (artifact / "manifest.json").is_file()
    assert "+VALUE = 2" in (artifact / "solution.patch").read_text()


def test_deepseek_plan_is_no_request_and_conservatively_budgeted(tmp_path: Path) -> None:
    module = load_script("plan_deepseek_smoke")
    args = module.parse_args([
        "--mode", "team_direct",
        "--model", "user-approved-model",
        "--thinking", "enabled",
        "--max-requests", "6",
        "--max-total-tokens", "6000",
        "--max-output-tokens", "500",
        "--max-cost-cny", "1",
        "--input-price-cny-per-million", "4",
        "--output-price-cny-per-million", "20",
        "--image", "task-image:fixed",
        "--output", str(tmp_path / "plan.json"),
    ])
    plan = module.build_plan(args)
    assert plan["api_authorized"] is False
    assert plan["api_calls_made"] == 0
    assert plan["docker"]["network"] == "none"
    assert plan["conservative_max_cost_cny"] == 0.12


def test_deepseek_plan_rejects_cost_and_output_overcommitment(tmp_path: Path) -> None:
    module = load_script("plan_deepseek_smoke")
    common = [
        "--mode", "single", "--model", "m", "--thinking", "disabled",
        "--max-requests", "2", "--max-total-tokens", "1000",
        "--input-price-cny-per-million", "1", "--output-price-cny-per-million", "10",
        "--image", "task:fixed", "--output", str(tmp_path / "plan.json"),
    ]
    with pytest.raises(ValueError, match="reservations"):
        module.build_plan(module.parse_args([*common, "--max-output-tokens", "600", "--max-cost-cny", "1"]))
    with pytest.raises(ValueError, match="exceeds cap"):
        module.build_plan(module.parse_args([*common, "--max-output-tokens", "100", "--max-cost-cny", "0.001"]))


def test_probe_quota_reserves_before_request_and_charges_uncached_price() -> None:
    module = load_script("probe_deepseek_endpoint")
    meter = module.QuotaMeter(
        max_requests=2,
        max_input_tokens_per_request=1000,
        max_output_tokens=100,
        max_cost_cny=0.02,
        input_price_cny_per_million=2,
        output_price_cny_per_million=8,
    )
    assert meter.per_request_reserve_cny == 0.0028
    meter.admit()
    meter.settle(SimpleNamespace(input_tokens=500, output_tokens=50))
    assert meter.charged_cost_cny == 0.0014
    meter.admit()
    meter.settle(None, failed=True)
    assert meter.requests == 2
    assert meter.charged_cost_cny == pytest.approx(0.0042)
    with pytest.raises(RuntimeError, match="request ceiling"):
        meter.admit()


def test_probe_quota_rejects_when_next_reservation_crosses_cny_cap() -> None:
    module = load_script("probe_deepseek_endpoint")
    meter = module.QuotaMeter(
        max_requests=2,
        max_input_tokens_per_request=1000,
        max_output_tokens=100,
        max_cost_cny=0.002,
        input_price_cny_per_million=2,
        output_price_cny_per_million=8,
    )
    with pytest.raises(RuntimeError, match="CNY ceiling"):
        meter.admit()


def test_probe_is_locked_to_flash_non_thinking_and_reads_ignored_key(tmp_path: Path) -> None:
    module = load_script("probe_deepseek_endpoint")
    args = module.parse_args([
        "--max-input-tokens-per-request", "3000",
        "--max-output-tokens", "256",
        "--max-cost-cny", "0.25",
        "--input-price-cny-per-million", "2",
        "--output-price-cny-per-million", "8",
    ])
    assert args.model == "deepseek-flash"
    assert args.thinking == "disabled"
    assert args.max_requests == 4

    env_file = tmp_path / "deepseek.local.env"
    env_file.write_text("# local only\nDEEPSEEK_API_KEY=test-secret\n", encoding="utf-8")
    assert module.load_api_key(env_file) == "test-secret"


def test_paid_pilot_is_bounded_and_requires_execute_flag() -> None:
    module = load_script("run_docker_deepseek_pilot")
    args = module.parse_args([])
    assert args.execute is False
    assert args.isolation_check is False
    assert module.MODEL == "deepseek-flash"
    assert module.THINKING == "disabled"
    assert module.MAX_STEPS == 40
    assert module.MAX_TOTAL_TOKENS == 500_000
    assert module.MAX_OUTPUT_TOKENS == 4_096
    assert module.worst_case_cost_cny() == pytest.approx(1.98304)
    assert module.worst_case_cost_cny() <= module.MAX_COST_CNY


def test_transient_recovery_selects_only_the_two_executed_writes() -> None:
    module = load_script("recover_transient_candidate")
    document = {
        "items": [
            "cd /workspace; python - <<'EOF'\np='dirty_equals/_other.py'\nEOF",
            "cd /workspace; cat >> tests/test_other.py <<'EOF'\nEOF",
            "cd /workspace; python -c 'print(1)'",
        ]
    }
    commands = module.recovery_commands(document)
    assert len(commands) == 2
    assert all(command.startswith("cd /opt/repo;") for command in commands)
