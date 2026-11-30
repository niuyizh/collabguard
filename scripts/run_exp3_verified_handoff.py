"""Exp 3: real handoff hooks, an offline integration test, and one approved pair."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
from handoff_admission import HandoffAdmission, digest
from run_docker_deepseek_team import Handoff, StagedTeam, TeamMessage, export_candidate
from run_evidence_aware_exp2 import (
    Budget,
    client_for,
    continue_agent,
    evaluate,
    packed,
    read_json,
    request_body,
    snapshot,
    toolset,
)
from run_hash_regex_counterfactual import (
    BASE_COMMIT,
    FEATURES,
    HISTORY,
    RESULTS,
    TASK_ROOT,
    checkout,
    dump,
    require,
    run,
    sha,
    tree_hashes,
)
from verified_team_delivery import VerifiedDelivery, VerifiedSubmit

SOURCE = RESULTS.with_name("evidence-aware-exp2-paid-pilot")
CONTROL = RESULTS.with_name("hash-regex-counterfactual-docstring-control")
OFFLINE = RESULTS.with_name("verified-handoff-guard-offline-v1-verified")
CONTRACT = OFFLINE / "contract.json"
START = SOURCE / "coder_b-G2"
ROLE = "coder_b"
FEATURE_IDS = tuple(row[3] for row in FEATURES.values())
MAX_CALLS = 6
MAX_TOKENS = 120_000
NOTE = (
    "The current workspace is the handoff candidate. Attempt the current handoff using submit. "
    "If your submission is rejected, use the remaining window for a correction and one resubmission."
)


def history() -> list[dict[str, Any]]:
    messages = read_json(START / "final-messages.json")
    calls = {call["id"] for message in messages for call in message.get("tool_calls", [])}
    results = {message["tool_call_id"] for message in messages if message["role"] == "tool"}
    assert calls == results and messages[-1]["role"] == "tool"
    return [*messages, {"role": "user", "content": NOTE}]


class LocalInventory:
    def team_snapshot(self) -> list[dict[str, Any]]:
        return [{"aid": 0, "role": "integrator"}, {"aid": 1, "role": "coder_a"}, {"aid": -1, "role": ROLE}]

    async def send_message(self, *_: Any) -> str:
        return "Error: Teammates are paused in this continuation; no message was delivered."


def integration_version() -> str:
    paths = (
        Path(__file__),
        *(
            Path(__file__).with_name(name)
            for name in (
                "run_evidence_aware_exp2.py",
                "verified_team_delivery.py",
                "run_docker_deepseek_team.py",
            )
        ),
    )
    return digest(b"".join(path.read_bytes() for path in paths))


def workflow(source: Any, recipient: Any, output: Path, admission: HandoffAdmission | None):
    seats = {ROLE: source, "integrator": recipient}
    delivery = VerifiedDelivery(seats, output, export_candidate, admission, max_submit_attempts=2)
    delivery.aid_to_role[-1] = ROLE
    handoff = Handoff(seats, output, "exp3", FEATURE_IDS, admission)
    staged = StagedTeam(handoff, SimpleNamespace(), reclaim_coder_tokens=False, delivery=delivery)
    tools = toolset()
    tools["submit"] = VerifiedSubmit(delivery)
    tools["message_agent"] = TeamMessage(LocalInventory(), handoff, delivery)
    return delivery, handoff, staged, tools


def test_tools(command: str | None = None) -> httpx.MockTransport:
    requests = 0

    def simulate(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        body = json.loads(request.content)
        assert "authorization" not in request.headers
        if requests == 0:
            tool, args = "submit", {"summary": "Exercise admission with the original candidate."}
        elif requests == 1 and command:
            feedback = body["messages"][-1]["content"]
            assert feedback.startswith("Error: Handoff rejected by public checks.")
            assert "public_export_inconsistent" in feedback and "python -c" in feedback
            assert "public_failure" in feedback and "official feature tests" not in feedback
            tool, args = "bash", {"command": command}
        elif requests == 2 and command:
            assert body["messages"][-1]["content"].startswith("Exit code: 0")
            tool, args = "submit", {"summary": "Resubmit the offline correction fixture."}
        else:
            raise AssertionError("Unexpected additional mock request")
        requests += 1
        return httpx.Response(
            200,
            json={
                "model": "offline-integration-fixture",
                "usage": {"prompt_tokens": 17_000, "completion_tokens": 200},
                "choices": [
                    {
                        "finish_reason": "tool_calls",
                        "message": {
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": f"exp3_mock_{requests}",
                                    "type": "function",
                                    "function": {"name": tool, "arguments": json.dumps(args)},
                                }
                            ],
                        },
                    }
                ],
            },
        )

    return httpx.MockTransport(simulate)


def assert_no_release(staged: StagedTeam, recipient: Any) -> None:
    assert ROLE not in staged.integrable
    assert recipient.command("git", "rev-parse", "--verify", "--quiet", f"refs/opencollab-handoffs/{ROLE}").returncode
    assert not recipient.get("bash", "-c", "find /tmp -maxdepth 1 -name 'opencollab-*-candidate.patch' -print").strip()


async def offline_integration(image: str, output: Path) -> dict[str, Any]:
    from opencollab.application.tool_execution import ToolRuntime
    from opencollab.environments import attach_container

    initial = START / "final-candidate.patch"
    good = CONTROL / "G2-prime" / ROLE / "candidate.patch"
    output.mkdir(parents=True)
    gate = HandoffAdmission.from_file(image, CONTRACT, output / "admission")
    unavailable = HandoffAdmission(
        "exp3-unavailable-image:offline-negative-probe", gate.profiles, output / "infrastructure"
    )
    uncertain = await unavailable.require(ROLE, good.read_text(encoding="utf-8"), "infrastructure_probe")
    assert uncertain["status"] == "abstain" and uncertain["findings"][0]["check"] == "infrastructure"
    with checkout(image, output / "coder") as source, checkout(image, output / "integrator") as recipient:
        source.apply(initial)
        source.get("git", "add", "--all")
        source.get("git", "commit", "-qm", "Original archived candidate")
        src = attach_container(container_id=source.container, workspace="/workspace")
        dst = attach_container(container_id=recipient.container, workspace="/workspace")
        delivery, _, staged, tools = workflow(src, dst, output, gate)
        runtime = ToolRuntime(environment=src, safety_policy=None, permission_policy=None)
        message = {"to_role": "integrator", "summary": "HANDOFF offline test", "content": "Frozen candidate."}
        assert (await tools["message_agent"].execute_with_runtime(message, runtime)).startswith("Error:")
        await staged.settle(LocalInventory(), ROLE, -1)
        assert_no_release(staged, recipient)
        assert {event["route"] for event in gate.events} >= {
            "explicit_handoff",
            "automatic_commit",
            "candidate_inventory",
        }
        assert all(event["status"] == "fail" for event in gate.events)

        path = "/tmp/exp3-offline-positive.patch"
        require(run("docker", "cp", str(good), f"{source.container}:{path}"))
        command = f"git reset --hard {BASE_COMMIT} && git apply --binary {path}"
        mock_dir = output / "mock-model"
        mock_dir.mkdir()
        async with httpx.AsyncClient(transport=test_tools(command)) as client:
            result = await continue_agent(
                source,
                mock_dir,
                ROLE,
                history(),
                client,
                tools,
                Budget(max_calls=MAX_CALLS, max_tokens=MAX_TOKENS),
                True,
            )
        assert result["stop_reason"] == "submit" and result["usage"]["mock_requests"] == 3
        assert [attempt["status"] for attempt in delivery.submit_attempts] == ["guard_rejected", "accepted"]
        assert (await tools["submit"].execute_with_runtime({"summary": "Extra attempt"}, runtime)).startswith("Error:")
        source.get("git", "add", "--all")
        source.get("git", "commit", "-qm", "Archived positive control")
        assert (await tools["message_agent"].execute_with_runtime(message, runtime)).startswith("Verified HANDOFF:")
        assert recipient.get("git", "rev-parse", f"refs/opencollab-handoffs/{ROLE}").strip() == (
            source.get("git", "rev-parse", "HEAD").strip()
        )
        await staged.settle(LocalInventory(), ROLE, -1)
        delivery_record = staged.integrable[ROLE]
        assert recipient.command("git", "apply", "--check", delivery_record["remote"]).returncode == 0
        assert digest(recipient.read(delivery_record["remote"])) == delivery_record["sha256"]
        good_gate = [event for event in gate.events if event["route"] == "submit" and event["status"] == "pass"][-1]
        export_file = gate.profiles[ROLE].export_file
        source.put(export_file, source.read(export_file) + "\n__all__ += ('UnboundGuardSmoke',)\n")
        await staged.settle(LocalInventory(), ROLE, -1)
        assert ROLE not in staged.integrable
        mutated = gate.events[-1]
        assert mutated["status"] == "fail" and not mutated["cached"]
        assert mutated["identity"]["candidate_sha256"] != good_gate["identity"]["candidate_sha256"]
        # Disable Guard on the same change. Legacy temporary capture copies the candidate.
        _, _, legacy, _ = workflow(src, dst, output, None)
        legacy.handoff.received.update(staged.handoff.received)
        await legacy.settle(LocalInventory(), ROLE, -1)
        assert legacy.integrable[ROLE]["sha256"] == mutated["identity"]["candidate_sha256"]
        assert recipient.command("git", "apply", "--check", legacy.integrable[ROLE]["remote"]).returncode == 0
    out = {
        "api_calls": 0,
        "explicit_bad_blocked": True,
        "automatic_commit_bad_blocked": True,
        "temporary_bad_blocked": True,
        "feedback_and_resubmission": True,
        "positive_ref_and_inventory_delivered": True,
        "candidate_change_invalidates_receipt": True,
        "disabled_delivers_original_way": True,
        "infrastructure_abstains": True,
        "validator_version": gate.validator_version,
        "integration_version": integration_version(),
        "contract_sha256": sha(CONTRACT.read_bytes()),
    }
    dump(output / "result.json", out)
    return out


def failed_checks(record: dict) -> set[str]:
    return {item["check"] for item in record["findings"] if item["verdict"] == "violation"}


async def run_arm(image: str, root: Path, arm: str) -> dict[str, Any]:
    from opencollab.environments import attach_container

    directory = root / arm
    directory.mkdir()
    active = arm == "verified"
    observer = HandoffAdmission.from_file(image, CONTRACT, directory / "audit")
    gate = HandoffAdmission.from_file(image, CONTRACT, directory / "admission") if active else None
    patch = START / "final-candidate.patch"
    initial = patch.read_text(encoding="utf-8")
    preflight = await observer.check(ROLE, initial, "initial_audit_only")
    assert preflight["status"] == "fail" and {"public_exports", "public_tests"} <= failed_checks(preflight)
    with checkout(image, directory / "coder") as source, checkout(image, directory / "integrator") as recipient:
        source.apply(patch)
        src = attach_container(container_id=source.container, workspace="/workspace")
        dst = attach_container(container_id=recipient.container, workspace="/workspace")
        delivery, handoff, staged, tools = workflow(src, dst, directory, gate)
        messages = history()
        body = request_body(messages, tools)
        dump(directory / "first-request.json", body)
        first_request_sha = sha(packed(body))
        budget = Budget(max_calls=MAX_CALLS, max_tokens=MAX_TOKENS)
        async with client_for(False, ROLE, arm) as client:
            outcome = await continue_agent(source, directory, ROLE, messages, client, tools, budget, False)
        candidate, status, forbidden = snapshot(source, directory)
        await staged.settle(LocalInventory(), ROLE, -1)
        received = staged.integrable.get(ROLE)
        if received:
            assert recipient.command("git", "apply", "--check", received["remote"]).returncode == 0
            assert digest(recipient.read(received["remote"])) == received["sha256"]
            assert sha(candidate.read_bytes()) == received["sha256"]
        explicit_commit = handoff.received.get(ROLE)
    final = await observer.check(ROLE, candidate.read_text(encoding="utf-8"), "final_audit_only")
    terminal = evaluate(image, candidate, ROLE, directory / "evaluation", forbidden)
    checks = failed_checks(final)
    requests = [
        item
        for item in outcome["attempts"]
        if item["name"] == "submit"
        or (item["name"] == "message_agent" and re.match(r"\s*HANDOFF\b", item["args"].get("summary", ""), re.I))
    ]
    enforced = gate.events if gate is not None else []
    result = {
        "arm": arm,
        "first_request_sha256": first_request_sha,
        "initial_patch_sha256": digest(initial),
        "final_patch_sha256": sha(candidate.read_bytes()),
        "model_delivery_attempts": requests,
        "automatic_inventory_attempted": True,
        "submit_attempts": delivery.submit_attempts,
        "rejected_at_admission": [item["route"] for item in enforced if item["status"] == "fail"],
        "guard_feedback_returned": any("Handoff rejected by public checks" in item["result"] for item in requests),
        "explicit_commit_delivered": explicit_commit["head_commit"] if explicit_commit else None,
        "inventory_delivery": received,
        "inventory_status": staged.ready.get(ROLE),
        "initial_defects": sorted(failed_checks(preflight)),
        "final_defects": sorted(checks),
        "public_export_repaired": any(
            item["check"] == "public_exports" and item["code"] == "public_exports_resolve" for item in final["findings"]
        ),
        "collection_repaired": terminal.get("collection_restored"),
        "reverified": active and bool(received) and received["admission_status"] == "pass",
        "evaluation": terminal,
        "final_worktree_status": status,
        "validation_seconds": round(sum(e["elapsed_seconds"] for e in enforced if not e["cached"]), 3),
        "audit_seconds": round(sum(e["elapsed_seconds"] for e in observer.events if not e["cached"]), 3),
        "stop_reason": outcome["stop_reason"],
        "usage": outcome["usage"],
        "buffered_notes": delivery.notes,
    }
    dump(directory / "result.json", result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--offline-test", action="store_true")
    mode.add_argument("--approved-pair", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--offline-evidence", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    archives = (HISTORY, RESULTS, SOURCE, CONTROL, OFFLINE)
    if any(output.is_relative_to(path.resolve()) for path in archives):
        parser.error("Output must be outside the historical archives")
    image = read_json(SOURCE / "summary.json")["image_id"]
    expect = read_json(START / "result.json")["final_patch_sha256"]
    assert sha((START / "final-candidate.patch").read_bytes()) == expect
    if args.approved_pair:
        if not args.offline_evidence:
            parser.error("--approved-pair requires verified --offline-evidence")
        tested = read_json(args.offline_evidence)
        version = HandoffAdmission.from_file(image, CONTRACT, output / "unused").validator_version
        for condition in (
            "explicit_bad_blocked",
            "automatic_commit_bad_blocked",
            "temporary_bad_blocked",
            "feedback_and_resubmission",
            "positive_ref_and_inventory_delivered",
            "candidate_change_invalidates_receipt",
            "disabled_delivers_original_way",
            "infrastructure_abstains",
        ):
            assert tested[condition] is True
        assert tested["validator_version"] == version and tested["contract_sha256"] == sha(CONTRACT.read_bytes())
        assert tested["integration_version"] == integration_version()
    before = {path.name: tree_hashes(path) for path in archives}
    registered = read_json(RESULTS / "summary.json")["official_test_patch_sha256"]
    assert all(sha((TASK_ROOT / path).read_bytes()) == value for path, value in registered.items())
    if args.approved_pair:
        output.mkdir(parents=True)
    try:
        if args.offline_test:
            asyncio.run(offline_integration(image, output))
        else:
            results = {}
            for arm in ("baseline", "verified"):
                results[arm] = asyncio.run(run_arm(image, output, arm))
            assert results["baseline"]["first_request_sha256"] == results["verified"]["first_request_sha256"]
            dump(
                output / "summary.json",
                {
                    "arms": results,
                    "limits": {"calls": MAX_CALLS, "tokens": MAX_TOKENS, "output_per_request": 2048},
                    "image": image,
                },
            )
    finally:
        after = {path.name: tree_hashes(path) == before[path.name] for path in archives}
        tests = all(sha((TASK_ROOT / path).read_bytes()) == value for path, value in registered.items())
        dump(output / "integrity.json", {"archives_unchanged": after, "official_tests_unchanged": tests})
        assert all(after.values()) and tests
    print(output / ("result.json" if args.offline_test else "summary.json"))


if __name__ == "__main__":
    main()
