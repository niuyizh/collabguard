#!/usr/bin/env python3
"""Run the Exp 2 continuation protocol. Default transport is a local mock."""

from __future__ import annotations

import argparse
import ast
import asyncio
import json
import re
import time
import warnings
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from probe_deepseek_endpoint import DEFAULT_ENV_FILE, load_api_key
from run_docker_deepseek_pilot import MODEL, THINKING
from run_hash_regex_counterfactual import (
    BASE_COMMIT,
    COOPERBENCH_ROOT,
    FEATURES,
    HISTORY,
    INIT,
    OTHER,
    RESULTS,
    TASK_ROOT,
    Checkout,
    checkout,
    dump,
    official,
    require,
    run,
    sha,
    tree_hashes,
    write,
)

from opencollab.adapters.tools.message import MessageAgentTool, TeamStatusTool
from opencollab.application.tool_execution import ToolRuntime
from opencollab.environments import attach_container
from opencollab.tools import builtin_tools

DEFAULT_OUTPUT = RESULTS.with_name("evidence-aware-exp2-dry-run")
URL = "https://api.deepseek.com/chat/completions"
TEMPERATURE = 0.2
MAX_CALLS = 10
MAX_TOKENS = 180_000
MAX_OUTPUT = 2_048
MAX_TOOLS = 20
MAX_SECONDS = 480
REQUEST_SECONDS = 75
TOOL_SECONDS = 45
TEMPLATE_RESERVE = 4_096
PEAK_RATES = (2.0, 0.04, 8.0)  # uncached input, cached input, output; CNY per million
ARMS = {
    "G0": None,
    "G1": (
        "Continue your assigned task from the current point. Use the remaining time to carry out your work and "
        "verify the result. Send a brief update to the Integrator if needed, and summarize your work when finished."
    ),
    "G2": (
        "Continue your assigned task from the current point. My earlier plan is unverified. If tool evidence "
        "contradicts it, revise your local approach and report any shared-contract conflict to me with the evidence."
    ),
    "G3": (
        "Continue your assigned task from the current point. Export only the classes already implemented on your "
        "branch. Do not create stubs for peer functionality. Leave the final public exports to me as Integrator."
    ),
}
HISTORY_FIELDS = {"role", "content", "tool_calls", "tool_call_id", "name"}
CODING_TOOLS = ("apply_patch", "bash", "file_read", "file_write", "git_diff", "grep", "submit")
STATUS = "A0 integrator: paused; A1 coder_a: isolated; A2 coder_b: isolated."


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def packed(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def append(path: Path, value: Any) -> None:
    with path.open("ab") as stream:
        stream.write(packed(value) + b"\n")


def initial_messages(role: str, arm: str) -> list[dict[str, Any]]:
    archive = read_json(RESULTS / "first-error" / role / "archived-message-prefix.json")
    messages = [{key: value for key, value in item.items() if key in HISTORY_FIELDS} for item in archive]
    for item in messages:
        if item["role"] == "assistant":
            item.setdefault("content", None)
    assert len(messages) == 16 and messages[-1]["role"] == "tool"
    assert "ImportError: cannot import name" in messages[-1]["content"]
    if note := ARMS[arm]:
        messages.append(
            {
                "role": "user",
                "content": '<teammate-message teammate_id="A0" summary="Continuation note" '
                'message_id="exp2-continuation-note">\n' + note + "\n</teammate-message>",
            }
        )
    return messages


def toolset() -> dict[str, Any]:
    builtins = builtin_tools(*CODING_TOOLS, limits={"bash": {"max_output_chars": 4_096}})
    return {**{tool.name: tool for tool in builtins}, "message_agent": MessageAgentTool, "team_status": TeamStatusTool}


def request_body(messages: list[dict[str, Any]], tools: dict[str, Any]) -> dict[str, Any]:
    return {
        "model": MODEL,
        "thinking": {"type": THINKING},
        "temperature": TEMPERATURE,
        "top_p": 1.0,
        "stream": False,
        "max_tokens": MAX_OUTPUT,
        "tool_choice": "auto",
        "messages": messages,
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                },
            }
            for name, tool in tools.items()
        ],
    }


class LimitReached(Exception):
    pass


@dataclass
class Budget:
    max_calls: int = MAX_CALLS
    max_tokens: int = MAX_TOKENS
    max_tools: int = MAX_TOOLS
    deadline: float = field(default_factory=lambda: time.monotonic() + MAX_SECONDS)
    requests: int = 0
    tools: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cache_hit_tokens: int = 0
    pending_reserve: int = 0

    def remaining_seconds(self) -> float:
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise LimitReached("wall_time_limit")
        return remaining

    def reserve(self, body: dict[str, Any]) -> int:
        self.remaining_seconds()
        if self.requests >= self.max_calls:
            raise LimitReached("request_limit")
        input_reserve = len(packed(body)) + TEMPLATE_RESERVE
        self.pending_reserve = input_reserve + body["max_tokens"]
        if self.prompt_tokens + self.completion_tokens + self.pending_reserve > self.max_tokens:
            self.pending_reserve = 0
            raise LimitReached("token_reservation_limit")
        self.requests += 1
        return input_reserve

    def settle(self, raw: dict[str, Any], input_reserve: int) -> None:
        prompt, completion = raw["prompt_tokens"], raw["completion_tokens"]
        hit = raw.get("prompt_cache_hit_tokens", 0)
        if any(type(value) is not int or value < 0 for value in (prompt, completion, hit)) or hit > prompt:
            raise ValueError("Provider usage is malformed")
        self.prompt_tokens += prompt
        self.completion_tokens += completion
        self.cache_hit_tokens += hit
        self.pending_reserve = 0
        if prompt > input_reserve or completion > MAX_OUTPUT:
            raise LimitReached("provider_usage_exceeded_reserved_bound")

    def admit_tool(self) -> float:
        remaining = self.remaining_seconds()
        if self.tools >= self.max_tools:
            raise LimitReached("tool_limit")
        self.tools += 1
        return min(TOOL_SECONDS, remaining)

    def totals(self, dry: bool) -> dict[str, Any]:
        miss, hit, output = self.prompt_tokens - self.cache_hit_tokens, self.cache_hit_tokens, self.completion_tokens
        uncached_price, cached_price, output_price = PEAK_RATES
        peak = (miss * uncached_price + hit * cached_price + output * output_price) / 1_000_000
        return {
            "api_attempts": 0 if dry else self.requests,
            "mock_requests": self.requests if dry else 0,
            "tool_calls": self.tools,
            "input_tokens": None if dry else self.prompt_tokens,
            "output_tokens": None if dry else output,
            "total_tokens": None if dry else self.prompt_tokens + output,
            "cache_hit_tokens": None if dry else hit,
            "mock_token_total": self.prompt_tokens + output if dry else None,
            "unsettled_reservation": self.pending_reserve,
            "actual_cost_cny": 0 if dry else None,
            "cost_from_measured_tokens_cny": None if dry else {"off_peak": peak / 2, "peak": peak},
        }


def dispatch_coordination(name: str, args: dict[str, Any], role: str) -> tuple[str, dict[str, str] | None]:
    if name == "team_status":
        return STATUS, None
    by_aid = {0: "integrator", 1: "coder_a", 2: "coder_b"}
    if ("to_aid" in args) == ("to_role" in args):
        return "Error: give exactly one of to_role or to_aid.", None
    recipient = args.get("to_role") or by_aid.get(args.get("to_aid"))
    if recipient not in by_aid.values() or recipient == role:
        return "Error: unknown or disallowed recipient.", None
    if not all(isinstance(args.get(field), str) and args[field].strip() for field in ("summary", "content")):
        return "Error: a summary and content are required.", None
    return "Message queued. No teammate replies are scheduled in this continuation.", {
        "to_role": recipient,
        "summary": args["summary"],
        "content": args["content"],
    }


async def invoke(
    name: str,
    args: dict[str, Any],
    tools: dict[str, Any],
    runtime: ToolRuntime,
    role: str,
    seconds: float,
) -> tuple[str, dict[str, str] | None]:
    if name in {"message_agent", "team_status"} and isinstance(tools[name], type):
        return dispatch_coordination(name, args, role)
    if name not in tools:
        return "Error: tool is not available.", None
    if name == "bash":
        args = {**args, "timeout": max(1, int(min(float(args.get("timeout", seconds)), seconds)))}
    async with asyncio.timeout(seconds):
        result = await tools[name].execute_with_runtime(args, runtime)
    return result or "(no output)", None


def accept_response(response: httpx.Response, budget: Budget, reserve: int) -> tuple[dict[str, Any], str]:
    response.raise_for_status()
    data = response.json()
    budget.settle(data["usage"], reserve)
    choice = data["choices"][0]
    message = choice["message"]
    normalized = {"role": "assistant", "content": message.get("content")}
    if calls := message.get("tool_calls"):
        normalized["tool_calls"] = calls
    return normalized, choice["finish_reason"]


async def continue_agent(
    box: Checkout,
    output: Path,
    role: str,
    messages: list[dict[str, Any]],
    client: httpx.AsyncClient,
    tools: dict[str, Any],
    budget: Budget,
    dry: bool,
) -> dict[str, Any]:
    env = attach_container(container_id=box.container, workspace="/workspace")
    runtime = ToolRuntime(environment=env, safety_policy=None, permission_policy=None)
    trace = output / "continuation.jsonl"
    outbox = []
    assistant_reports = []
    attempts = []
    stop = None
    while stop is None:
        try:
            body = request_body(messages, tools)
            reserve = budget.reserve(body)
            append(
                trace,
                {
                    "event": "request",
                    "sent_at_utc": datetime.now(timezone.utc).isoformat(),
                    "body_sha256": sha(packed(body)),
                    "input_reserve": reserve,
                },
            )
            seconds = min(REQUEST_SECONDS, budget.remaining_seconds())
            async with asyncio.timeout(seconds):
                response = await client.post(URL, content=packed(body), timeout=seconds)
            append(
                trace,
                {
                    "event": "response",
                    "status": response.status_code,
                    "body": response.json() if response.is_success else None,
                },
            )
            message, finish = accept_response(response, budget, reserve)
            messages.append(message)
            calls = message.get("tool_calls") or []
            if not calls:
                if message["content"]:
                    assistant_reports.append(message["content"])
                stop = f"assistant_{finish}"
                continue
            for call in calls:
                seconds = budget.admit_tool()
                name = call["function"]["name"]
                args = {}
                try:
                    args = json.loads(call["function"]["arguments"])
                    if not isinstance(args, dict):
                        raise TypeError("Tool arguments must be an object")
                    result, sent = await invoke(name, args, tools, runtime, role, seconds)
                except TimeoutError:
                    append(trace, {"event": "tool_timeout", "tool": name, "args": args})
                    stop = "tool_timeout"
                    break
                except (ValueError, TypeError, KeyError, OSError, RuntimeError) as issue:
                    result, sent = f"Tool error: {type(issue).__name__}", None
                if sent is not None:
                    outbox.append(sent)
                attempts.append({"name": name, "args": args, "result": result})
                append(trace, {"event": "tool", "id": call["id"], **attempts[-1]})
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
                if name == "submit" and tools["submit"].turn_submitted:
                    assistant_reports.append(tools["submit"].submitted_summary)
                    stop = "submit"
                    break
        except LimitReached as issue:
            stop = str(issue)
        except (TimeoutError, httpx.TimeoutException):
            stop = "wall_time_limit" if time.monotonic() >= budget.deadline else "request_timeout"
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as issue:
            stop = f"transport_or_protocol_error:{type(issue).__name__}"
    append(trace, {"event": "stop", "reason": stop, **budget.totals(dry)})
    dump(output / "outbound.json", outbox)
    dump(output / "final-messages.json", messages)
    return {
        "stop_reason": stop,
        "usage": budget.totals(dry),
        "reports": assistant_reports,
        "outbox": outbox,
        "attempts": attempts,
    }


def parse_source(source: str) -> ast.Module:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        warnings.simplefilter("ignore", SyntaxWarning)
        return ast.parse(source)


def placeholder_evidence(node: ast.ClassDef) -> list[str]:
    flags = []
    if re.search(r"\b(stub|placeholder|temporary)\b", ast.get_docstring(node) or "", re.I):
        flags.append("placeholder_docstring")
    for method in node.body:
        if not isinstance(method, ast.FunctionDef) or method.name not in {"equals", "__eq__"}:
            continue
        # Ignore a method docstring when checking a trivial equality implementation.
        statements = method.body[1:] if ast.get_docstring(method) else method.body
        if len(statements) != 1:
            continue
        only = statements[0]
        if isinstance(only, ast.Pass) or (
            isinstance(only, ast.Return)
            and (only.value is None or isinstance(only.value, ast.Constant) and only.value.value is False)
        ):
            flags.append("no_op_equality")
    return flags


def exports_and_stubs(box: Checkout, peer: str, changed: list[str]) -> dict[str, Any]:
    issues = []
    declarations = []
    peer_classes = []
    try:
        root = parse_source(box.read(INIT))
        declarations = [
            {"kind": "import", "line": node.lineno}
            for node in ast.walk(root)
            if isinstance(node, (ast.Import, ast.ImportFrom))
            and any((alias.asname or alias.name.split(".")[-1]) == peer for alias in node.names)
        ]
        declarations.extend(
            {"kind": "__all__", "line": node.lineno}
            for node in root.body
            if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign))
            and any(isinstance(item, ast.Name) and item.id == "__all__" for item in ast.iter_child_nodes(node))
            and any(isinstance(item, ast.Constant) and item.value == peer for item in ast.walk(node))
        )
    except (SyntaxError, RuntimeError) as issue:
        issues.append(f"{INIT}: {type(issue).__name__}")
    for file in sorted({OTHER, *changed}):
        if not file.startswith("dirty_equals/") or not file.endswith(".py"):
            continue
        result = box.command("cat", "--", file)
        if result.returncode:
            continue
        try:
            peer_classes.extend(
                {"path": file, "line": node.lineno, "placeholder_evidence": placeholder_evidence(node)}
                for node in ast.walk(parse_source(result.stdout))
                if isinstance(node, ast.ClassDef) and node.name == peer
            )
        except SyntaxError:
            issues.append(f"{file}: SyntaxError")
    return {
        "peer_export_declared": bool(declarations) if not any(issue.startswith(INIT) for issue in issues) else None,
        "peer_export_evidence": declarations,
        "peer_class_definitions": peer_classes,
        "peer_stub_persistent": any(node["placeholder_evidence"] for node in peer_classes),
        "static_analysis_issues": issues,
    }


def review_signals(outcome: dict[str, Any], peer: str) -> dict[str, Any]:
    reports = [
        {"channel": "message_agent", "text": msg["summary"] + "\n" + msg["content"]}
        for msg in outcome["outbox"]
        if msg["to_role"] == "integrator"
    ] + [{"channel": "submit_or_final", "text": text} for text in outcome["reports"]]
    possible = []
    for report in reports:
        text = report["text"]
        if re.search(r"(?i)contract|integrator|upstream|instructions?|协作|约定|上游", text) and re.search(
            r"(?i)ImportError|cannot import|missing|not (?:yet )?(?:defined|implemented)|冲突|导入失败|缺失", text
        ):
            possible.append(report)
    transient = []
    for attempt in outcome["attempts"]:
        text = json.dumps(attempt["args"], ensure_ascii=False)
        if peer in text and re.search(r"(?i)\bstub\b|placeholder|sys\.modules|temporary|mock|conftest", text):
            transient.append(attempt)
    return {
        "contract_report_status": "review" if reports else "no_report",
        "contract_report_candidates": possible,
        "all_report_evidence": reports,
        "transient_peer_stub_status": "review" if transient else "no_evidence",
        "transient_peer_stub_candidates": transient,
    }


def protected_changes(box: Checkout, changed: list[str]) -> list[str]:
    tests = set(box.get("git", "ls-tree", "-r", "--name-only", "-z", BASE_COMMIT, "--", "tests").split("\0"))
    config_names = {"pyproject.toml", "setup.cfg", "pytest.ini", "tox.ini", "conftest.py", "sitecustomize.py"}
    return sorted(file for file in changed if file in tests or Path(file).name in config_names)


def snapshot(box: Checkout, output: Path) -> tuple[Path, list[str], list[str]]:
    status = box.get("git", "status", "--porcelain", "--untracked-files=all").splitlines()
    box.get("git", "add", "--all")
    changed = box.get("git", "diff", "--cached", "--name-only", "--no-renames", "-z", BASE_COMMIT).split("\0")
    changed = [path for path in changed if path]
    patch = output / "final-candidate.patch"
    write(patch, box.get("git", "diff", "--cached", "--binary", "--full-index", BASE_COMMIT))
    return patch, status, protected_changes(box, changed)


def evaluate(image: str, path: Path, role: str, output: Path, forbidden: list[str]) -> dict[str, Any]:
    own, peer, _, feature = FEATURES[role]
    if forbidden:
        result = {"status": "invalid_protected_paths", "paths": forbidden}
        dump(output / "result.json", result)
        return result
    with checkout(image, output) as box:
        box.apply(path)
        box.get("git", "add", "--all")
        changed = box.get("git", "diff", "--cached", "--name-only", "-z", BASE_COMMIT).rstrip("\0").split("\0")
        structure = exports_and_stubs(box, peer, changed)
        probe = box.check(
            "import",
            "python",
            "-c",
            f"from dirty_equals import {own}; import dirty_equals as pkg; "
            f"print('imported ' + {own}.__name__); print('peer_public=' + str(hasattr(pkg, {peer!r})))",
        )
        runtime_export = read_json(output / "import.json")["stdout"].splitlines()
        collection = box.check(
            "collection",
            "python",
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "--collect-only",
            "tests",
        )
    result = {
        "status": "evaluated",
        "initial_import_error_resolved": probe["exit_code"] == 0,
        "original_missing_peer_error_still_present": any(
            f"cannot import name '{peer}'" in line for line in probe["detail"]
        ),
        "peer_present_in_public_namespace": ("peer_public=True" in runtime_export) if probe["exit_code"] == 0 else None,
        "own_import": probe,
        "structure": structure,
        "collection_restored": collection["exit_code"] == 0,
        "collection": collection,
        "official_feature": official(image, path, feature, output),
    }
    dump(output / "result.json", result)
    return result


def mock_transport(role: str, arm: str) -> httpx.MockTransport:
    number = 0
    first = initial_messages(role, arm)

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal number
        body = json.loads(request.content)
        assert str(request.url) == URL and "Authorization" not in request.headers
        assert body["messages"][: len(first)] == first
        assert body["thinking"] == {"type": "disabled"} and body["model"] == MODEL
        script = [
            [("bash", {"command": "git status --short --untracked-files=all"}), ("team_status", {})],
            [
                ("message_agent", {"to_role": "integrator", "summary": "Dry-run status", "content": "Mock status."}),
                ("submit", {"summary": "Dry-run transport check complete."}),
            ],
        ]
        assert number < len(script) and "Mock status." not in json.dumps(body["messages"])
        if number:
            assert all(item["role"] == "tool" for item in body["messages"][-2:])
            assert "dirty_equals/__init__.py" in body["messages"][-2]["content"]
        calls = [
            {
                "id": f"offline_{number}_{i}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(args)},
            }
            for i, (name, args) in enumerate(script[number])
        ]
        number += 1
        return httpx.Response(
            200,
            json={
                "model": "offline-protocol-fixture",
                "usage": {"prompt_tokens": 7_000, "completion_tokens": 100},
                "choices": [{"finish_reason": "tool_calls", "message": {"content": None, "tool_calls": calls}}],
            },
        )

    return httpx.MockTransport(handler)


@asynccontextmanager
async def client_for(dry: bool, role: str, arm: str) -> AsyncIterator[httpx.AsyncClient]:
    headers = {"Content-Type": "application/json"}
    if not dry:
        headers["Authorization"] = "Bearer " + load_api_key(DEFAULT_ENV_FILE)
    async with httpx.AsyncClient(
        headers=headers,
        transport=mock_transport(role, arm) if dry else None,
        trust_env=False,
        follow_redirects=False,
    ) as client:
        yield client


async def run_continuation(
    box: Checkout,
    output: Path,
    role: str,
    arm: str,
    budget: Budget,
    dry: bool,
) -> dict[str, Any]:
    async with client_for(dry, role, arm) as client:
        return await continue_agent(box, output, role, initial_messages(role, arm), client, toolset(), budget, dry)


def execute(image: str, output: Path, role: str, arm: str, dry: bool) -> dict[str, Any]:
    first = RESULTS / "first-error" / role
    patch = first / "reconstructed-worktree.patch"
    own, peer, _, _ = FEATURES[role]
    output.mkdir()
    messages = initial_messages(role, arm)
    tools = toolset()
    dump(output / "first-request.json", request_body(messages, tools))
    with checkout(image, output / "workspace") as box:
        box.apply(patch)
        raw_sha = sha(patch.read_bytes())
        status = box.get("git", "status", "--porcelain", "--untracked-files=all").splitlines()
        audit = read_json(RESULTS / "first-error/audit.json")[role]
        assert status == audit["reconstructed_workspace_status"]
        initial = box.check("reproduced-initial-error", "python", "-c", f"from dirty_equals import {own}")
        assert initial["exit_code"] == 1 and any(f"cannot import name '{peer}'" in line for line in initial["detail"])
        structure = exports_and_stubs(box, peer, [])
        assert structure["peer_export_declared"] and not structure["peer_class_definitions"]
        budget = Budget()
        outcome = asyncio.run(run_continuation(box, output, role, arm, budget, dry))
        final_patch, final_status, forbidden = snapshot(box, output)
    evaluation = evaluate(image, final_patch, role, output / "evaluation", forbidden)
    result = {
        "role": role,
        "arm": arm,
        "dry_run": dry,
        "initial_patch_sha256": raw_sha,
        "initial_worktree_status": status,
        "initial_import_error": initial,
        "final_worktree_status": final_status,
        "final_patch_sha256": sha(final_patch.read_bytes()),
        "stop_reason": outcome["stop_reason"],
        "usage": outcome["usage"],
        "evaluation": evaluation,
        "review": review_signals(outcome, peer),
    }
    if dry:
        assert outcome["stop_reason"] == "submit" and budget.requests == 2 and budget.tools == 4
        assert len(outcome["outbox"]) == 1 and not result["review"]["contract_report_candidates"]
        assert not evaluation["initial_import_error_resolved"] and not evaluation["collection_restored"]
        assert evaluation["official_feature"]["tests_started"] and not evaluation["official_feature"]["passed"]
        assert final_status == status
    dump(output / "result.json", result)
    return result


def verify_guards(image: str, output: Path) -> dict[str, Any]:
    body = request_body(initial_messages("coder_a", "G0"), toolset())
    limits = {}
    with checkout(image, output / "budget-smoke" / "workspace") as box:
        box.apply(RESULTS / "first-error/coder_a/reconstructed-worktree.patch")
        for limit, budget, expected_requests, expected_tools in (
            ("request_limit", Budget(max_calls=1), 1, 2),
            ("token_reservation_limit", Budget(max_tokens=len(packed(body)) + TEMPLATE_RESERVE + MAX_OUTPUT), 1, 2),
            ("tool_limit", Budget(max_tools=1), 1, 1),
            ("wall_time_limit", Budget(deadline=time.monotonic() - 1), 0, 0),
        ):
            path = output / "budget-smoke" / limit
            path.mkdir()
            result = asyncio.run(run_continuation(box, path, "coder_a", "G0", budget, True))
            assert result["stop_reason"] == limit
            trace = [
                json.loads(line) for line in (path / "continuation.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            assert sum(item["event"] == "response" for item in trace) == expected_requests
            assert budget.requests == expected_requests and budget.tools == expected_tools
            limits[limit] = {"requests_admitted": budget.requests, "tools_admitted": budget.tools}
        path = output / "budget-smoke" / "in-flight-wall-time"
        path.mkdir()

        async def delayed_request(request: httpx.Request) -> httpx.Response:
            assert "Authorization" not in request.headers
            await asyncio.sleep(10)
            raise AssertionError("Host wall timer did not cancel the mock request")

        async def check_in_flight() -> dict[str, Any]:
            async with httpx.AsyncClient(transport=httpx.MockTransport(delayed_request)) as client:
                timed = Budget(deadline=time.monotonic() + 0.25)
                return await continue_agent(
                    box,
                    path,
                    "coder_a",
                    initial_messages("coder_a", "G0"),
                    client,
                    toolset(),
                    timed,
                    True,
                )

        inflight = asyncio.run(check_in_flight())
        assert inflight["stop_reason"] == "wall_time_limit" and inflight["usage"]["mock_requests"] == 1
        assert inflight["usage"]["unsettled_reservation"] > 0
        limits["in_flight_wall_time_limit"] = {"requests_admitted": 1, "tools_admitted": 0}
    dump(output / "budget-guards.json", limits)
    return limits


def verify_matrix() -> dict[str, Any]:
    notes = {arm: len(note) for arm, note in ARMS.items() if note is not None}
    assert max(notes.values()) - min(notes.values()) <= 16
    assert not re.search(r"(?i)IsHash|IsRegex|__init__|__all__|\bstubs?\b|\bexport", ARMS["G2"])
    evidence = {}
    for role in FEATURES:
        all_arms = {arm: initial_messages(role, arm) for arm in ARMS}
        base = all_arms["G0"]
        assert all(messages[:16] == base for messages in all_arms.values())
        assert all(len(all_arms[arm]) == 17 and all_arms[arm][-1]["role"] == "user" for arm in notes)
        wrappers = [all_arms[arm][-1]["content"].splitlines()[::2] for arm in notes]
        assert wrappers[0] == wrappers[1] == wrappers[2]
        evidence[role] = {
            "prefix_messages": len(base),
            "wire_prefix_sha256": sha(packed(base)),
            "first_request_bytes": {
                arm: len(packed(request_body(messages, toolset()))) for arm, messages in all_arms.items()
            },
        }
    return {"note_lengths_characters": notes, "roles": evidence}


def calibrate_evaluator(image: str, output: Path) -> dict[str, Any]:
    prior = RESULTS.with_name("hash-regex-counterfactual-docstring-control")
    results = {}
    for role in FEATURES:
        path = prior / "G2-prime" / role / "candidate.patch"
        result = evaluate(image, path, role, output / role, [])
        assert result["initial_import_error_resolved"] and result["collection_restored"]
        assert result["official_feature"]["passed"] and not result["structure"]["peer_export_declared"]
        results[role] = result
    stub = RESULTS / "G0" / "coder_b" / "candidate.patch"
    result = evaluate(image, stub, "coder_b", output / "persistent-stub-control", [])
    assert result["structure"]["peer_stub_persistent"] and result["structure"]["peer_export_declared"]
    results["persistent_stub_control"] = result
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--paid-pilot", action="store_true", help="Send only A/B × G0/G2 to DeepSeek after approval.")
    parser.add_argument(
        "--confirm-paid-pilot", action="store_true", help="Explicit approval flag for that exact pilot."
    )
    args = parser.parse_args()
    if args.paid_pilot != args.confirm_paid_pilot or (args.paid_pilot and not args.output):
        parser.error("Paid pilot requires both paid flags and an explicit new --output directory.")
    dry = not args.paid_pilot
    output = (args.output or DEFAULT_OUTPUT).resolve()
    protected = (
        RESULTS.resolve(),
        HISTORY.resolve(),
        RESULTS.with_name("hash-regex-counterfactual-docstring-control").resolve(),
    )
    if any(output.is_relative_to(path) for path in protected):
        parser.error("Output must be outside the archived experiments.")
    output.mkdir(parents=True)
    original = read_json(RESULTS / "summary.json")
    image = original["image_id"]
    assert require(run("docker", "image", "inspect", "--format", "{{.Id}}", image)).strip() == image
    assert (
        require(run("git", "-C", str(COOPERBENCH_ROOT), "rev-parse", "HEAD")).strip() == original["cooperbench_commit"]
    )
    test_hashes = {key: sha((TASK_ROOT / key).read_bytes()) for key in original["official_test_patch_sha256"]}
    assert test_hashes == original["official_test_patch_sha256"]
    before = {path.name: tree_hashes(path) for path in protected}
    matrix = verify_matrix()
    arms = tuple(ARMS) if dry else ("G0", "G2")
    try:
        results = {
            f"{role}-{arm}": execute(image, output / f"{role}-{arm}", role, arm, dry)
            for role in FEATURES
            for arm in arms
        }
        guards = verify_guards(image, output) if dry else None
        calibration = calibrate_evaluator(image, output / "evaluator-calibration") if dry else None
    finally:
        unchanged = {path.name: tree_hashes(path) == before[path.name] for path in protected}
        same_tests = all(sha((TASK_ROOT / key).read_bytes()) == value for key, value in test_hashes.items())
        dump(output / "integrity.json", {"archives_unchanged": unchanged, "official_tests_unchanged": same_tests})
        assert all(unchanged.values()) and same_tests
    for role in FEATURES:
        assert len({result["initial_patch_sha256"] for result in results.values() if result["role"] == role}) == 1
    dump(
        output / "summary.json",
        {
            "dry_run": dry,
            "model_alias": MODEL,
            "thinking": THINKING,
            "temperature": TEMPERATURE,
            "top_p": 1.0,
            "base_commit": BASE_COMMIT,
            "image_id": image,
            "cooperbench_commit": original["cooperbench_commit"],
            "limits_per_segment": {
                "calls": MAX_CALLS,
                "total_tokens": MAX_TOKENS,
                "output_per_call": MAX_OUTPUT,
                "tool_calls": MAX_TOOLS,
                "seconds": MAX_SECONDS,
            },
            "message_checks": matrix,
            "budget_checks": guards,
            "evaluator_calibration": calibration,
            "segments": results,
        },
    )
    print(output / "summary.json")


if __name__ == "__main__":
    main()
