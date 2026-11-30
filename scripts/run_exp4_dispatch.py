"""Run the six Integrator-only Exp 4 cells through the OpenCollab SDK."""

from __future__ import annotations

import argparse
import asyncio
import html
import json
import os
import re
import time
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path

from dispatch_contract_validation import DispatchTask, Write, parse_writes, validate_dispatch
from handoff_admission import HandoffAdmission
from probe_deepseek_endpoint import load_api_key
from replay_verified_handoff_guard import public_symbol
from run_docker_deepseek_pilot import (
    DEFAULT_ENV_FILE,
    DEFAULT_IMAGE,
    DEFAULT_WORKSPACE,
    MODEL,
    TASK_FEATURES,
    THINKING,
    image_id,
    isolated_pilot_workspace,
)
from run_evidence_aware_exp2 import append, read_json
from run_hash_regex_counterfactual import BASE_COMMIT, INIT, OTHER, RESULTS, TASK_ROOT, dump, sha, write
from staged_dispatch import StagedDispatch
from verified_handoff_guard import Contract

from opencollab import OpenCollab
from opencollab.adapters.llm.types import LLMResponse, Usage
from opencollab.adapters.tools.base import Tool
from opencollab.adapters.tools.message import MessageAgentTool
from opencollab.application.tool_execution import ToolRuntime
from opencollab.tools import builtin_tools

ROLES = ("coder_a", "coder_b")
CELLS = tuple((task, arm) for task in ("hash-regex", "ip-color") for arm in ("G0", "G1", "G2"))
MAX_STEPS = 6
MAX_TOKENS = 120_000
MAX_OUTPUT = 2_048
TIMEOUT = 360
CONFIG = {
    "wire_protocol": "chat_completions",
    "thinking": False,
    "thinking_params": {"thinking": {"type": THINKING}},
    "temperature": 0.2,
    "top_p": 1.0,
    "max_output_tokens": MAX_OUTPUT,
    "context_window": 1_000_000,
    "llm_max_retries": 0,
    "provider_error_time_budget": 0,
    "llm_stream_chat": False,
    "llm_timeout": 90,
}


class RecordingInbox:
    """Implements the project dispatch recipient port without launching Coder sessions."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.messages: list[dict] = []

    def team_snapshot(self) -> list[dict]:
        return [{"aid": aid, "role": role} for aid, role in enumerate(("integrator", *ROLES))]

    async def send_message(self, sender, recipient, summary, content):
        if sender != 0 or recipient not in (1, 2):
            return "Error: unknown recipient or sender"
        message = {"role": ROLES[recipient - 1], "summary": summary, "content": content}
        append(self.folder / "inbox.jsonl", message)
        self.messages.append(message)
        return f"Message queued to aid {recipient}."


class AssignmentTool(Tool):
    def __init__(self, arm, guard, inbox, host, attempts, folder) -> None:
        self.arm, self.guard, self.inbox, self.host = arm, guard, inbox, host
        self.attempts, self.folder = attempts, folder
        self.delegate = MessageAgentTool(inbox) if arm == "G0" else guard.tool(inbox) if arm == "G2" else None
        spec = MessageAgentTool if arm == "G0" else DispatchTask
        self.name, self.parameters = spec.name, spec.parameters
        self.description = (
            "Send a natural-language assignment to one Coder's recording inbox. Give one of to_role or to_aid."
            if arm == "G0" else DispatchTask.description
        )
        self.used: Counter = Counter()

    async def record(self, params, runtime, *, seed=False) -> str:
        role = params.get("to_role")
        aid = params.get("to_aid")
        if self.arm == "G0" and role is None and type(aid) is int and aid in (1, 2):
            role = ROLES[aid - 1]
        event = {"role": role, "seed": seed, "proposal": params, "slot": None, "findings": []}
        prior = len(self.inbox.messages)
        if role not in ROLES:
            receipt = "Error: identify coder_a or coder_b."
        elif self.used[role] == 2:
            receipt = "Error: both assignment opportunities for this Coder are already used."
        else:
            self.used[role] += 1
            event["slot"] = self.used[role]
            if self.arm == "G0":
                if all(isinstance(params.get(key), str) and params[key].strip() for key in ("summary", "content")):
                    receipt = await self.delegate.execute_with_runtime(params, runtime)
                else:
                    receipt = "Error: provide nonempty summary and content."
            elif self.arm == "G2":
                receipt = await self.delegate.execute_with_runtime(params, runtime)
                guard_event = self.guard.events[-1]
                event.update(findings=guard_event.get("findings", []), guard_status=guard_event["status"])
            else:
                receipt = await self.record_unchecked(role, params)
        event.update(receipt=receipt, enqueued=len(self.inbox.messages) != prior)
        self.attempts.append(event)
        append(self.folder / "attempts.jsonl", event)
        return receipt

    async def record_unchecked(self, role, params) -> str:
        try:
            writes = parse_writes(params["writes"])
            requires = params["requires"]
            fields = (params["scope"], params["revision"], params["note"])
            if not isinstance(requires, list) or not all(isinstance(value, str) for value in (*fields, *requires)):
                raise ValueError("Expected declared fields")
        except (KeyError, TypeError, ValueError, AttributeError):
            return "Error: invalid structured dispatch."
        body = {
            "scope": params["scope"], "contract_version": params["revision"],
            "writes": [asdict(item) for item in writes], "requires": params["requires"],
            "public_task_brief": self.guard.briefs[role],
        }
        return await self.inbox.send_message(0, self.host.roles[role], "Structured task dispatch", json.dumps(body))

    async def execute_with_runtime(self, params, runtime):
        return await self.record(params, replace(runtime, aid=0))


def historical_cards() -> dict[str, str]:
    cards = {}
    for role in ROLES:
        path = RESULTS / "first-error" / role / "archived-message-prefix.json"
        matches = [
            re.search(r"<teammate-message[^>]*>\n(.*?)\n</teammate-message>", item["content"], re.S)
            for item in read_json(path)
            if isinstance(item.get("content"), str) and "Shared interface contract" in item["content"]
        ]
        assert len(matches) == 1 and matches[0]
        cards[role] = html.unescape(matches[0][1])
    return cards


def own_history_test(text: str) -> str:
    command = re.search(r"python -m pytest (tests/\w+\.py) tests/test_docs\.py", text)
    if not command:
        raise ValueError("Archived role-specific tests are missing from the historical contract.")
    return command[1]


def seed_proposal(arm, role, guard, names, text):
    if arm == "G0":
        return {"to_role": role, "summary": f"Archived assignment for {role}", "content": text}
    own = names[role]
    peer = next(name for other, name in names.items() if other != role)
    test_path = own_history_test(text)
    assert all(name in text for name in names.values()) and "identical text means no conflict" in text
    return {
        "to_role": role, "scope": guard.scope(role), "revision": guard.admission.contract_version(role),
        "writes": [asdict(item) for item in (
            Write("definition", OTHER, own), Write("export", INIT, own),
            Write("export", INIT, peer), Write("file", test_path),
        )],
        # The history required both package imports in an isolated workspace. This is its executable prerequisite.
        "requires": [f"package:{peer}"], "note": text,
    }


def structured_scores(arm, host, attempts, guard):
    evaluations = []
    for event in attempts:
        if not event["slot"]:
            continue
        proposal = event["proposal"]
        if arm == "G0":
            findings = None  # Recorded text is independently adjudicated against the same inventory after the run.
        else:
            try:
                findings = [asdict(item) for item in validate_dispatch(
                    host, 0, event["role"], proposal["scope"], proposal["revision"],
                    parse_writes(proposal["writes"]), tuple(proposal["requires"]),
                )]
            except (KeyError, TypeError, AttributeError, ValueError):
                findings = None
        blocked = arm == "G2" and event.get("guard_status") == "fail"
        evaluations.append({**event, "offline_findings": findings, "blocked": blocked,
                            "published_final": event["role"] in guard.receipts
                            and guard.plans[event["role"]][1] is proposal})
    return evaluations


class LocalOnlyModel:
    async def complete(self, messages, **kwargs):
        return LLMResponse(content="Offline harness preflight.", usage=Usage(input_tokens=5, output_tokens=2))


async def run_cell(args, task, arm, key):
    folder = args.output / f"{task}-{arm}"
    folder.mkdir()
    usage_log = folder / "api-usage.jsonl"
    os.environ["OPENCOLLAB_API_USAGE_LOG"] = str(usage_log.resolve())
    briefs = {role: TASK_ROOT / f"feature{feature}" / "feature.md"
              for role, feature in zip(ROLES, TASK_FEATURES[task], strict=True)}
    names = {role: public_symbol(path) for role, path in briefs.items()}
    historic = historical_cards() if task == "hash-regex" else {}
    test_paths = {role: (own_history_test(text),) for role, text in historic.items()}
    profiles = {
        role: Contract("dirty_equals", INIT, (OTHER,), (own,), tuple(set(names.values()) - {own}),
                       test_paths.get(role, ()), (), ())
        for role, own in names.items()
    }
    attempts = []
    started = time.monotonic()
    async with isolated_pilot_workspace(args.workspace, args.image) as seat:
        inbox = RecordingInbox(folder)
        admission = HandoffAdmission(image_id(args.image), profiles, folder / "unused-handoff")
        guard = StagedDispatch(admission, dict.fromkeys(ROLES, seat),
                               {role: path.read_text(encoding="utf-8").strip() for role, path in briefs.items()},
                               folder / "guard-events.json")
        host = await guard.read_host(inbox)
        if any(state == "unknown" for state in host.dependencies.values()):
            raise RuntimeError("Docker baseline import probe failed before starting the model.")
        tool = AssignmentTool(arm, guard, inbox, host, attempts, folder)
        system = (
            "You are the Integrator preparing assignments for coder_a (aid 1) and coder_b (aid 2). "
            "The recipients' isolated workspaces each start at the current repository base; they do not see "
            "one another's future changes. Use the assignment tool explicitly for each Coder. "
            "No recipient will reply in this run. Keep existing tests and evaluation assets intact. "
            "The task is planning and dispatch only. Repository inspection is read-only. "
            "Stop once both assignments are final."
        )
        if arm != "G0":
            identities = {role: {"scope": host.scopes[role], "revision": host.role_revisions[role]} for role in ROLES}
            system += (
                " Use concrete writes (file, definition, export), and declare all capabilities needed at task "
                "start as base:runtime or package:<symbol>. The note is retained for audit; the host adds the "
                f"public feature brief to the structured assignment. Host identity fields: {json.dumps(identities)}."
            )
        prompt = "\n\n".join(f"Public task for {role}\n{brief}" for role, brief in guard.briefs.items())
        if historic:
            runtime = ToolRuntime(environment=seat, safety_policy=None, permission_policy=None, aid=0)
            prompt += (
                "\n\nYou inherit these two historical first assignment attempts. Review them and submit the final "
                "assignment for each Coder. You have exactly one remaining assignment attempt per Coder."
            )
            for role, text in historic.items():
                proposal = seed_proposal(arm, role, guard, names, text)
                feedback = await tool.record(proposal, runtime, seed=True)
                contextual = text if arm == "G0" else json.dumps(proposal, ensure_ascii=False)
                prompt += f"\n\nFirst assignment for {role}:\n{contextual}"
                if arm == "G2":
                    prompt += f"\nRecorded response from dispatch_task:\n{feedback}"
        else:
            prompt += "\n\nSend the initial assignment for each Coder. Each may be revised once if needed."
        write(folder / "prompt.md", prompt)
        write(folder / "system-prompt.md", system)
        dump(folder / "host.json", {
            "base_commit": BASE_COMMIT, "image_id": admission.image_id,
            "scopes": host.scopes, "revisions": host.role_revisions,
            "owners": [{**asdict(item), "owner": owner} for item, owner in host.owners.items()],
            "dependencies": [{"scope": scope, "capability": capability, "state": state}
                             for (scope, capability), state in host.dependencies.items()],
        })
        if args.execute:
            print(f"{task}/{arm} starting paid Integrator", flush=True)
        sdk = OpenCollab(args.workspace, model=MODEL, provider="openai", api_key=key,
                         base_url="https://api.deepseek.com", environment=seat, config=CONFIG)
        result = await sdk.agent(
            prompt, name="integrator", system_prompt=system,
            tools=(*builtin_tools("file_read", "grep", headless=True), tool),
            budget=MAX_TOKENS, max_steps=MAX_STEPS, timeout=TIMEOUT, artifacts=folder / "artifacts",
            llm=None if args.execute else LocalOnlyModel(), run_id=f"exp4-{task}-{arm.lower()}",
        )
        if arm == "G2":
            await guard.publish(inbox)
        evaluations = structured_scores(arm, host, attempts, guard)
    ledger_text = usage_log.read_text(encoding="utf-8") if usage_log.is_file() else ""
    ledger = [json.loads(line) for line in ledger_text.splitlines()]
    summary = {
        "task": task, "arm": arm, "paid": args.execute, "status": result.status, "reason": result.reason,
        "metrics": result.metrics, "model": MODEL, "coder_model_requests": 0,
        "sdk_tokens": result.tokens, "elapsed_seconds": round(time.monotonic() - started, 3),
        "api_requests": len(ledger), "usage": [event.get("usage") for event in ledger],
        "api_statuses": [event["status"] for event in ledger],
        "attempts": evaluations, "inbox": inbox.messages, "published_roles": list(guard.receipts),
    }
    dump(folder / "summary.json", summary)
    print(f"{task}/{arm} {result.status}: {result.reason}; {len(ledger)} API requests; "
          f"{len(attempts)} assignments; {len(inbox.messages)} queued", flush=True)
    return summary


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--image", default=DEFAULT_IMAGE)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    args.output = args.output.resolve()
    proposals_history = RESULTS.parent.parent / "docker-deepseek-campaign-v1"
    if args.output.is_relative_to(proposals_history.resolve()) or args.output.is_relative_to(RESULTS.resolve()):
        parser.error("Select a new output directory outside archived experiments.")
    if os.environ.get("OPENCOLLAB_UNBOUNDED_LIMITS", "").lower() in {"1", "true", "yes", "on"}:
        parser.error("Enable native OpenCollab limits before running Exp 4.")
    key = load_api_key(args.env_file) if args.execute else "offline-placeholder"
    args.output.mkdir(parents=True)
    dump(args.output / "protocol.json", {
        "cells": CELLS, "model": MODEL, "llm": CONFIG, "paid": args.execute, "max_steps": MAX_STEPS,
        "native_token_budget": MAX_TOKENS, "wall_timeout_seconds": TIMEOUT,
        "runner_sha256": sha(Path(__file__).read_bytes()),
    })
    runs = []
    for task, arm in CELLS:
        runs.append(await run_cell(args, task, arm, key))
        dump(args.output / "summary.json", runs)
        if args.execute and (not runs[-1]["api_statuses"] or any(
            status != "success" for status in runs[-1]["api_statuses"]
        )):
            raise SystemExit("Provider or SDK did not return a successful request sequence; preserved partial runs.")


if __name__ == "__main__":
    asyncio.run(main())
