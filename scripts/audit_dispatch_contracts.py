"""Read the frozen five-task team campaign and exercise dispatch with a local inbox."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
from dataclasses import asdict
from pathlib import Path

from dispatch_contract_validation import DispatchTask, HostState, Write
from replay_verified_handoff_guard import public_symbol
from run_hash_regex_counterfactual import HISTORY, RESULTS, TASK_ROOT, dump, sha, tree_hashes

from opencollab.adapters.llm.usage_ledger import pricing_for_model
from opencollab.application.tool_execution import ToolRuntime
from opencollab.domain.token_estimation import estimate_request_tokens

CAMPAIGN = HISTORY.parent
OUTPUT = RESULTS.with_name("dispatch-contract-audit-v1-verified")
ROLES = ("coder_a", "coder_b")
SOURCE_PATH = "dirty_equals/_other.py"
PUBLIC_PATH = "dirty_equals/__init__.py"
EVIDENCE = {
    "hash-regex-team-r1": {
        "own_export_used_early": [95, 99],
        "independent_vs_sequential_apply": [281, 285, 289],
        "separate_workspace_observed": [249, 253, 257, 265],
    },
    "hash-regex-team-r2": {"shared_test_conflict": [324]},
    "hash-regex-team-r3": {
        "dispatch_to_both": [36, 38],
        "early_peer_export_and_use": [67, 71, 161, 165],
        "extra_a_executed": [75, 79, 83, 87, 91, 95, 126, 130],
        "extra_b_executed": [169, 173, 177, 181, 185, 193],
        "extra_blocked_before_execution": [189],
    },
    "ip-color-team-r1": {"recorded_patch_conflict": [269]},
    "ip-color-team-r2": {
        "local_test_uses_final_only_binding": [81, 118, 203],
        "local_internal_import_workaround": [85],
    },
}


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def patch_paths(text: str) -> list[str]:
    return sorted(set(re.findall(r"^diff --git a/(.+?) b/", text, re.M)))


def scan(directory: Path) -> dict:
    gen = directory / "generation"
    artifacts = gen / "artifacts"
    trajectory = artifacts / "trajectory.jsonl"
    events = {
        item["step"]: item for line in trajectory.read_text(encoding="utf-8").splitlines() if (item := json.loads(line))
    }
    sessions = {
        session["role"]: (f, session["messages"])
        for f in sorted(artifacts.glob("agent_*.json"))
        if (session := read(f))
    }
    snapshots = {
        role: {"file": path.name, "messages": len(messages), "sha256": sha(path.read_bytes())}
        for role, (path, messages) in sessions.items()
    }
    full_args = {
        call["id"]: call["function"]["arguments"]
        for _, messages in sessions.values()
        for message in messages
        for call in (message.get("tool_calls") or [])
    }
    first_inbound = {}
    for role in ROLES:
        index, message = next((i, m) for i, m in enumerate(sessions[role][1]) if m.get("role") == "user")
        xml_header = message["content"].splitlines()[0]
        message_id = re.search(r'message_id="([^"]+)"', xml_header)[1]
        sent = [
            step
            for step, e in events.items()
            if e["type"] == "message_sent" and e["payload"].get("message_id") == message_id
        ]
        first_inbound[role] = {
            "message_index_zero_based": index,
            "header": xml_header,
            "sender_trace_steps": sent,
            "sha256": sha(message["content"].encode()),
        }
    patches = {}
    for role in (*ROLES, "raw"):
        path = gen / f"{role}-candidate.patch"
        source = path.read_text(encoding="utf-8")
        patches[role] = {
            "paths": patch_paths(source),
            "sha256": sha(path.read_bytes()),
            "added_top_level_classes": re.findall(r"^\+class (\w+)", source, re.M),
        }
    patch_overlap = sorted(set(patches[ROLES[0]]["paths"]) & set(patches[ROLES[1]]["paths"]))
    commands = []
    observations = {}
    candidate_pattern = re.compile(
        r"cannot import name |sys\.modules|/tmp/conftest_stub|"
        r"patch does not apply|patch failed:|merge conflict",
        re.I,
    )
    for step, event in events.items():
        data = event["payload"]
        if event["type"] != "tool_exec":
            continue
        full = full_args.get(data.get("tool_call_id"))
        args = data.get("args")
        if not isinstance(args, dict):
            args = {}
        command = (json.loads(full) if full else args).get("command", "")
        command = command.get("preview", "") if isinstance(command, dict) else str(command)
        result = data.get("result", "")
        result = result.get("preview", "") if isinstance(result, dict) else str(result)
        if candidate_pattern.search(command + "\n" + result):
            commands.append({"step": step, "role": event["role"], "tool_call_id": data.get("tool_call_id")})
        observations[step] = {
            "step": step,
            "role": event["role"],
            "tool": data.get("tool"),
            "tool_call_id": data.get("tool_call_id"),
        }
    registered = EVIDENCE.get(directory.name, {})
    anchors = {
        kind: [observations.get(step, {"step": step, "type": events[step]["type"]}) for step in steps]
        for kind, steps in registered.items()
    }
    return {
        "run": directory.name,
        "trace_sha256": sha(trajectory.read_bytes()),
        "events": len(events),
        "sessions": snapshots,
        "first_inbound": first_inbound,
        "shared_candidate_paths": patch_overlap,
        "patches": patches,
        "candidate_search_hits": commands,
        "reviewed_evidence": anchors,
    }


class Inbox:
    def __init__(self) -> None:
        self.messages = []

    async def send_message(self, sender, recipient, title, payload):
        self.messages.append({"sender": sender, "recipient": recipient, "title": title, "body": json.loads(payload)})
        return "Queued by offline inbox."


def symbols(features: tuple[int, int]) -> dict[str, str]:
    return {
        role: public_symbol(TASK_ROOT / f"feature{n}" / "feature.md") for role, n in zip(ROLES, features, strict=True)
    }


async def exercise() -> list[dict]:
    tests = []
    for run, feature_ids in (
        ("hash-regex-team-r1", (7, 8)),
        ("ip-color-team-r1", (1, 9)),
        ("phone-card-team-r3", (5, 6)),
        ("url-card-team-r1", (4, 6)),
        ("hash-regex-team-r3", (7, 8)),
        ("ip-color-team-r2", (1, 9)),
    ):
        names = symbols(feature_ids)
        deferred = run == "ip-color-team-r2"
        owners = {}
        dependencies = {}
        scopes = {role: f"local/{role}" for role in ROLES}
        for role, name in names.items():
            owners[Write("definition", SOURCE_PATH, name)] = role
            owners[Write("export", PUBLIC_PATH, name)] = "integrator" if deferred else role
            for local in scopes.values():
                dependencies[local, f"package:{name}"] = "pending"
            dependencies[scopes[role], "base:runtime"] = "ready"
        host = HostState("frozen-r1", 0, {"integrator": 0, ROLES[0]: 1, ROLES[1]: 2}, scopes, owners, dependencies)
        inbox = Inbox()
        tool = DispatchTask(inbox, lambda: host)
        runtime = ToolRuntime(environment=None, permission_policy=None, safety_policy=None, aid=0)

        async def check(case, expected, params):
            prior = len(inbox.messages)
            await tool.execute_with_runtime(params, runtime)
            result = tool.events[-1]
            assert result["status"] == expected and result["enqueued"] == (expected != "fail")
            assert len(inbox.messages) == prior + (expected != "fail")
            tests.append({"fixture": case, "expected": expected, **result})

        for role, name in names.items():
            peer = next(value for key, value in names.items() if key != role)
            base = {
                "to_role": role,
                "scope": scopes[role],
                "revision": host.revision,
                "writes": [asdict(Write("definition", SOURCE_PATH, name))],
                "requires": ["base:runtime"],
                "note": "Projection of structured scope only.",
            }
            if not deferred:
                base["writes"].append(asdict(Write("export", PUBLIC_PATH, name)))
            if run == "hash-regex-team-r3":
                await check(
                    f"{run}/{role}/dual-export",
                    "fail",
                    {
                        **base,
                        "writes": [*base["writes"], asdict(Write("export", PUBLIC_PATH, peer))],
                        "requires": [f"package:{peer}"],
                    },
                )
            elif deferred:
                await check(
                    f"{run}/{role}/retrospective-local-public-test", "fail", {**base, "requires": [f"package:{name}"]}
                )
                await check(f"{run}/{role}/deferred-export-scope-only", "pass", base)
            else:
                await check(f"{run}/{role}/own-writes", "pass", base)
        if run == "url-card-team-r1":
            await check("synthetic/unknown-dependency", "abstain", {**base, "requires": ["unverified:interface"]})
            await check("synthetic/wrong-workspace", "fail", {**base, "scope": "integration"})
            await check("synthetic/stale-revision", "fail", {**base, "revision": "previous"})
            await check(
                "synthetic/whole-file-overclaim", "fail", {**base, "writes": [asdict(Write("file", SOURCE_PATH))]}
            )
    return tests


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    output = parser.parse_args().output.resolve()
    if output.is_relative_to(CAMPAIGN.resolve()):
        parser.error("Output must be outside the historical campaign.")
    output.mkdir(parents=True)
    before = tree_hashes(CAMPAIGN)
    runs = [scan(d) for d in sorted(CAMPAIGN.glob("*-team-r[123]"))]
    assert len(runs) == 15 and sum(len(x["sessions"]) for x in runs) == 45
    tests = asyncio.run(exercise())
    native_budget_review = {}
    for arm in ("baseline", "verified"):
        archived = RESULTS.with_name("exp3-verified-handoff-pair") / arm
        request = read(archived / "first-request.json")
        native_budget_review[arm] = {
            "initial_request_input_estimate": estimate_request_tokens(request["messages"], request["tools"]),
            "next_request_input_estimate_at_stop": estimate_request_tokens(
                read(archived / "final-messages.json"),
                request["tools"],
            ),
            "native_usage_ledger_pricing_mode": pricing_for_model(request["model"])["mode"],
        }
    unchanged = before == tree_hashes(CAMPAIGN)
    assert unchanged
    dump(
        output / "summary.json",
        {
            "api_calls": 0,
            "campaign": CAMPAIGN.name,
            "archive_unchanged": unchanged,
            "runs": runs,
            "trajectory_events_total": sum(r["events"] for r in runs),
            "shared_file_runs": sum(bool(r["shared_candidate_paths"]) for r in runs),
            "shared_public_export_file_runs": sum(PUBLIC_PATH in r["shared_candidate_paths"] for r in runs),
            "shared_docs_runs": sum("docs/types/other.md" in r["shared_candidate_paths"] for r in runs),
            "raw_result_edits_shared_test_file": [
                r["run"] for r in runs if "tests/test_other.py" in r["patches"]["raw"]["paths"]
            ],
            "fixtures": tests,
            "native_budget_review": native_budget_review,
        },
    )
    print(output / "summary.json")


if __name__ == "__main__":
    main()
