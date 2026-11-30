#!/usr/bin/env python3
"""Run one fixed three-seat CooperBench team in independent Docker containers."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import shlex
import tempfile
import time
import uuid
from contextlib import AsyncExitStack
from contextvars import ContextVar
from math import floor
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import openai
import yaml
from delivery_protocol import capture_delivery
from probe_deepseek_endpoint import load_api_key
from run_docker_deepseek_pilot import (
    BASE_COMMIT,
    DEFAULT_ENV_FILE,
    DEFAULT_IMAGE,
    DEFAULT_WORKSPACE,
    LAB_ROOT,
    MAX_COST_CNY,
    MAX_OUTPUT_TOKENS,
    MAX_STEPS,
    MAX_TOTAL_TOKENS,
    MODEL,
    PEAK_INPUT_PRICE_CNY_PER_MILLION,
    PEAK_OUTPUT_PRICE_CNY_PER_MILLION,
    TASK_FEATURES,
    TASK_ROOT,
    THINKING,
    _run,
    evaluate_feature,
    image_id,
    isolated_pilot_workspace,
    render_prompt,
    require_new_path,
)

from opencollab import OpenCollab
from opencollab.adapters._git_patch_bytes import _complete, _complete_patch
from opencollab.adapters.git_patch import guarded_staged_diff_command
from opencollab.adapters.tools.message import MessageAgentTool
from opencollab.application.scheduler import Scheduler
from opencollab.application.session_run import SessionRunUseCase
from opencollab.bootstrap.tool_registry import SCHEDULER_TOOL_FACTORIES
from opencollab.patches import git_header_tokens, split_patch_blocks

TEAM_CONFIG = LAB_ROOT / "configs" / "team.docker.direct.yaml"
ROLES = ("integrator", "coder_a", "coder_b")
ENDPOINT = "https://api.deepseek.com"
EVAL_TEST_FILE = "tests/test_other.py"
STAGE_LIMITS = {"dispatch": 3, "coder_a": 14, "coder_b": 14, "integrate": 9}
GENEROUS_STAGE_LIMITS = {"dispatch": 12, "coder_a": 30, "coder_b": 30, "integrate": 48}
GENEROUS_MAX_REQUESTS = sum(GENEROUS_STAGE_LIMITS.values())
GENEROUS_TOTAL_TOKENS = 1_500_000
GENEROUS_INTEGRATOR_TOKENS = 600_000
GENEROUS_OUTPUT_TOKENS = 8_192
GENEROUS_COST_CNY = 9.00
GENEROUS_TIMEOUT_SECONDS = 2_700
REQUEST_STAGE: ContextVar[str | None] = ContextVar("request_stage", default=None)
OUTPUT_RESERVATION = "opencollab_team_output_reservation"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", choices=TASK_FEATURES, required=True)
    parser.add_argument("--image", default=DEFAULT_IMAGE)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE)
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--staged", action="store_true", help="reserve calls by phase and automate candidate delivery")
    parser.add_argument("--max-requests", type=int, choices=(40, 60))
    parser.add_argument("--generous", action="store_true", help="use a larger staged budget and host-assigned briefs")
    parser.add_argument("--integrator-tokens", type=int, help="assign this many of the shared tokens to the Integrator")
    parser.add_argument(
        "--reclaim-coder-tokens", action="store_true",
        help="transfer unused coder tokens to the Integrator after both coders finish",
    )
    args = parser.parse_args()
    if args.generous:
        if args.max_requests is not None or args.integrator_tokens is not None:
            parser.error("--generous sets its own request and token limits")
        args.staged = args.reclaim_coder_tokens = True
        args.max_requests = GENEROUS_MAX_REQUESTS
        args.integrator_tokens = GENEROUS_INTEGRATOR_TOKENS
    elif args.max_requests is None:
        args.max_requests = MAX_STEPS
    if args.max_requests != MAX_STEPS and not args.staged:
        parser.error("the 60-request budget requires --staged")
    if args.integrator_tokens is not None:
        if not args.staged:
            parser.error("--integrator-tokens requires --staged")
        try:
            role_token_limits(args.integrator_tokens, GENEROUS_TOTAL_TOKENS if args.generous else MAX_TOTAL_TOKENS)
        except ValueError as exc:
            parser.error(str(exc))
    if args.reclaim_coder_tokens and args.integrator_tokens is None:
        parser.error("--reclaim-coder-tokens requires --staged and --integrator-tokens")
    if args.run_dir is None:
        mode = team_mode(
            args.staged, args.max_requests, args.integrator_tokens, args.reclaim_coder_tokens, args.generous,
        )
        args.run_dir = LAB_ROOT / "results" / "docker-deepseek-v1" / f"{args.task}-team-{mode}-r1"
    return args


def team_mode(
    staged: bool, max_requests: int, integrator_tokens: int | None, reclaim_coder_tokens: bool, generous: bool,
) -> str:
    if not staged:
        return "direct"
    mode = "staged" if max_requests == MAX_STEPS else f"staged{max_requests}"
    if integrator_tokens is not None:
        mode += f"-i{integrator_tokens}"
    if reclaim_coder_tokens:
        mode += "-reclaim"
    return f"{mode}-generous" if generous else mode


def role_token_limits(integrator_tokens: int | None, total_tokens: int = MAX_TOTAL_TOKENS) -> dict[str, int]:
    if integrator_tokens is None:
        return {}
    remainder = total_tokens - integrator_tokens
    if integrator_tokens <= total_tokens // 3 or remainder < 2 or remainder % 2:
        raise ValueError("Integrator quota must exceed an equal share and leave two equal positive coder quotas")
    return {"integrator": integrator_tokens, "coder_a": remainder // 2, "coder_b": remainder // 2}


class SeatPool:
    """Lend registered environments to the SDK, retaining them through export."""

    def __init__(self, seats: dict[str, Any], **_options: Any) -> None:
        self.seats = seats

    async def acquire(self, role: str, *, source: Any = None) -> Any:
        return self.seats[role]

    async def release_env(self, _environment: Any) -> None:
        return None

    async def release(self) -> None:
        return None


async def export_candidate(environment: Any) -> str:
    command = guarded_staged_diff_command(base_revision=BASE_COMMIT, reject_ignored_untracked=False)
    return await _complete_patch(
        await environment.exec_cmd(command, timeout=120), "capture team candidate",
        environment, environment.workspace, BASE_COMMIT, None, captured_blobs=True,
    )


class Handoff:
    def __init__(self, seats: dict[str, Any], run_dir: Path, run_id: str, features: tuple[int, int]) -> None:
        self.seats = seats
        self.run_dir = run_dir
        self.run_id = run_id
        self.features = dict(zip(ROLES[1:], features, strict=True))
        self.received: dict[str, dict[str, Any]] = {}

    async def deliver(self, role: str, *, allow_dirty: bool = False) -> str:
        source = self.seats[role]
        recipient = self.seats["integrator"]
        status = _complete(await source.exec_cmd("git status --porcelain"), "check coder index")
        if status.strip() and not allow_dirty:
            raise ValueError("Commit your working tree changes before sending HANDOFF.")
        head = _complete(await source.exec_cmd("git rev-parse HEAD"), "read coder HEAD").strip()
        prior = self.received.get(role)
        if prior is not None:
            if prior["head_commit"] == head:
                raise ValueError("This commit was already handed off.")
            await _transfer_commit(source, recipient, head, role)
            # A correction must reach the integrator as an increment.
            increment_base = prior["head_commit"]
        else:
            increment_base = BASE_COMMIT
        verification = await capture_delivery(
            source, self.run_dir / "handoffs", run_id=self.run_id,
            agent_id=role, feature_id=str(self.features[role]), base_commit=BASE_COMMIT,
        )
        if prior is None:
            await _transfer_commit(source, recipient, head, role)
        self.received[role] = verification
        return (
            f"Verified HANDOFF: {role} feature {self.features[role]}, head {head}, "
            f"increment base {increment_base}. The Git objects have been imported into the "
            "Integrator's repository. For a correction cherry-pick only the commits after "
            "the increment base."
        )


async def _transfer_commit(source: Any, recipient: Any, head: str, role: str) -> None:
    remote = f"/tmp/opencollab-handoff-{uuid.uuid4().hex}.bundle"
    path = shlex.quote(remote)
    ref = f"refs/opencollab-handoffs/{role}"
    _complete(await source.exec_cmd(
        f"git bundle create {path} HEAD ^{BASE_COMMIT}", timeout=120,
    ), "create coder bundle")
    try:
        with tempfile.TemporaryDirectory(prefix="opencollab-team-handoff-") as directory:
            bundle = Path(directory) / "delivery.bundle"
            _run("docker", "cp", f"{source.container_reference}:{remote}", str(bundle))
            _run("docker", "cp", str(bundle), f"{recipient.container_reference}:{remote}")
        actual = _complete(await recipient.exec_cmd(
            f"git -c core.hooksPath=/dev/null fetch -q --no-tags -- {path} HEAD:{ref} && "
            f"git rev-parse {ref}", timeout=120,
        ), "import coder bundle").strip()
        if actual != head:
            raise RuntimeError("Imported coder commit does not match the registered HEAD.")
    finally:
        for environment in (source, recipient):
            await environment.exec_cmd(f"rm -f -- {path}")


class TeamMessage(MessageAgentTool):
    def __init__(self, scheduler: Any, handoff: Handoff) -> None:
        super().__init__(scheduler)
        self.handoff = handoff

    async def execute_with_runtime(self, params: dict[str, Any], runtime: Any) -> str:
        if not re.match(r"\s*HANDOFF\b", params["summary"], flags=re.IGNORECASE):
            return await super().execute_with_runtime(params, runtime)
        source = next(
            (seat["role"] for seat in self._scheduler.team_snapshot() if seat["aid"] == runtime.aid), None,
        )
        if source not in self.handoff.features or self._resolve_target(params) != 0:
            return "Error: HANDOFF is only accepted from Coder A or B to the Integrator."
        try:
            receipt = await self.handoff.deliver(source)
        except (OSError, RuntimeError, ValueError) as exc:
            return f"Error: handoff not accepted. {str(exc)[:450]}"
        params = {**params, "content": receipt + "\n" + params["content"]}
        return await super().execute_with_runtime(params, runtime)


class RequestLimit:
    def __init__(
        self, *, staged: bool = False, max_requests: int | None = None, generous: bool = False,
        max_cost_cny: float | None = None,
    ) -> None:
        self.sent = 0
        self.denied = 0
        self.staged = staged
        self.generous = generous
        self.max_total_tokens = GENEROUS_TOTAL_TOKENS if generous else MAX_TOTAL_TOKENS
        self.max_output_tokens = GENEROUS_OUTPUT_TOKENS if generous else MAX_OUTPUT_TOKENS
        default_cost_cny = GENEROUS_COST_CNY if generous else MAX_COST_CNY
        self.max_cost_cny = default_cost_cny if max_cost_cny is None else max_cost_cny
        self.timeout_seconds = GENEROUS_TIMEOUT_SECONDS if generous else 1_200
        if generous:
            self.max_requests = GENEROUS_MAX_REQUESTS
            self.phase_limits = GENEROUS_STAGE_LIMITS.copy()
        else:
            self.max_requests = MAX_STEPS if max_requests is None else max_requests
            self.phase_limits = STAGE_LIMITS.copy()
            self.phase_limits["integrate"] += self.max_requests - MAX_STEPS
        self.stages = dict.fromkeys(self.phase_limits, 0)
        # Reserve output at peak prices atop the shared all-token cap, with
        # every input assumed uncached. Keep unknown usage fully reserved.
        output_price_delta = PEAK_OUTPUT_PRICE_CNY_PER_MILLION - PEAK_INPUT_PRICE_CNY_PER_MILLION
        room = self.max_cost_cny * 1_000_000 - self.max_total_tokens * PEAK_INPUT_PRICE_CNY_PER_MILLION
        self.output_ceiling = min(self.max_requests * self.max_output_tokens, floor(room / output_price_delta))
        self.output_reserved = 0
        self.denial_reason: str | None = None

    @property
    def conservative_cost_cny(self) -> float:
        return (
            (self.max_total_tokens - self.output_ceiling) * PEAK_INPUT_PRICE_CNY_PER_MILLION
            + self.output_ceiling * PEAK_OUTPUT_PRICE_CNY_PER_MILLION
        ) / 1_000_000

    def refuse(self, reason: str) -> None:
        self.denied += 1
        self.denial_reason = reason
        raise RuntimeError(reason)

    async def admit(self, request: httpx.Request) -> None:
        body = json.loads(request.content)
        if request.url != httpx.URL(ENDPOINT + "/chat/completions"):
            raise RuntimeError("team client attempted an unexpected endpoint")
        if (
            body.get("model") != MODEL or body.get("thinking") != {"type": THINKING}
            or not 0 < body.get("max_tokens", 0) <= self.max_output_tokens
        ):
            raise RuntimeError("team request differs from the frozen model configuration")
        if self.sent >= self.max_requests:
            self.refuse("shared team request limit reached")
        output_cap = body["max_tokens"]
        if self.output_reserved + output_cap > self.output_ceiling:
            self.refuse("shared team output allowance reached")
        if self.staged:
            stage = REQUEST_STAGE.get()
            if stage not in self.phase_limits or self.stages[stage] >= self.phase_limits[stage]:
                self.refuse(f"team request limit reached for phase {stage}")
            self.stages[stage] += 1
        self.output_reserved += output_cap
        request.extensions[OUTPUT_RESERVATION] = output_cap
        self.sent += 1

    async def settle(self, response: httpx.Response) -> None:
        output_cap = response.request.extensions.pop(OUTPUT_RESERVATION, None)
        if output_cap is None or not response.is_success:
            return
        await response.aread()
        try:
            actual = (response.json().get("usage") or {}).get("completion_tokens")
        except (AttributeError, ValueError):
            return
        if type(actual) is int and 0 <= actual <= output_cap:
            self.output_reserved -= output_cap - actual

    def bind_client(self, transport: Any = None):
        constructor = openai.AsyncOpenAI

        def make_client(**settings: Any) -> Any:
            client = httpx.AsyncClient(
                timeout=settings["timeout"], event_hooks={"request": [self.admit], "response": [self.settle]},
                transport=transport,
            )
            return constructor(**settings, http_client=client)

        return patch.object(openai, "AsyncOpenAI", make_client)


class StagedTeam:
    """Reserve integration calls and collect coder outputs before waking the lead."""

    def __init__(self, handoff: Handoff, limiter: RequestLimit, *, reclaim_coder_tokens: bool) -> None:
        self.handoff = handoff
        self.limiter = limiter
        self.ready: dict[str, str] = {}
        self.errors: dict[str, str] = {}
        self.reclaim_coder_tokens = reclaim_coder_tokens
        self.token_reallocation: dict[str, Any] | None = None
        self.dispatch_receipts: dict[str, str] = {}

    def stage(self, role: str) -> str:
        return ("integrate" if len(self.ready) == 2 else "dispatch") if role == "integrator" else role

    async def save_commit(self, role: str) -> None:
        seat = self.handoff.seats[role]
        head = _complete(await seat.exec_cmd("git rev-parse HEAD"), "read coder HEAD").strip()
        previous = self.handoff.received.get(role)
        if head != BASE_COMMIT and (previous is None or previous["head_commit"] != head):
            await self.handoff.deliver(role, allow_dirty=True)

    def reclaim_tokens(self, scheduler: Scheduler) -> None:
        caps = scheduler._role_budgets
        coders = {
            scb.agent.name: aid for aid, scb in scheduler.table.entries.items()
            if scb.agent.name in ROLES[1:]
        }
        if any(scheduler._sessions[aid].runner.pending_cleanup_tasks for aid in coders.values()):
            self.token_reallocation = {"status": "skipped", "reason": "coder provider usage still pending"}
            return

        coder_spend = {role: scheduler._session_used_tokens(coders[role]) for role in ROLES[1:]}
        integrator_cap = max(0, self.limiter.max_total_tokens - sum(coder_spend.values()))
        effective_limits = {**coder_spend, "integrator": integrator_cap}
        self.token_reallocation = {
            "status": "applied",
            "coder_used_tokens": coder_spend,
            "integrator_token_change": integrator_cap - caps["integrator"],
            "effective_role_token_limits": effective_limits,
        }
        # Update the scheduler's caps before the inventory message opens a new lease.
        caps.update(effective_limits)
        scheduler._set_session_budget_limit(0, integrator_cap)

    async def dispatch(self, scheduler: Scheduler) -> None:
        aids = {scb.agent.name: aid for aid, scb in scheduler.table.entries.items()}
        for role, feature in self.handoff.features.items():
            spec = (TASK_ROOT / f"feature{feature}" / "feature.md").read_text(encoding="utf-8").strip()
            receipt = await scheduler.send_message(
                aids["integrator"], aids[role], f"Host task brief: feature {feature}", spec,
            )
            self.dispatch_receipts[role] = receipt
            if receipt.startswith("Error"):
                self.errors[f"dispatch_{role}"] = receipt

    async def settle(self, scheduler: Scheduler, role: str, aid: int) -> None:
        try:
            await self.save_commit(role)
            environment = self.handoff.seats[role]
            patch_text = await export_candidate(environment)
            record = self.handoff.received.get(role)
            dirty = _complete(await environment.exec_cmd(
                "git status --porcelain",
            ), "check coder candidate status").strip()
            if record and not dirty:
                self.ready[role] = f"{role}: committed {record['head_commit']} (imported and ready to integrate)."
            elif patch_text:
                local = self.handoff.run_dir / f"{role}-handoff.patch"
                local.write_text(patch_text, encoding="utf-8")
                remote = f"/tmp/opencollab-{role}-candidate.patch"
                recipient = self.handoff.seats["integrator"].container_reference
                _run("docker", "cp", str(local), f"{recipient}:{remote}")
                self.ready[role] = (
                    f"{role}: temporary candidate at {remote}, not a submitted commit. "
                    "Apply this complete patch relative to the common base; do not also cherry-pick "
                    "a prior commit for this role. Validate the implementation and solve any conflicts."
                )
            else:
                self.ready[role] = f"{role}: no changes available."
        except Exception as exc:
            self.errors[role] = str(exc)[:350]
            self.ready[role] = f"{role}: candidate capture failed; see the run log."
        if len(self.ready) == 2:
            if self.reclaim_coder_tokens:
                self.reclaim_tokens(scheduler)
            content = "\n".join(self.ready[worker] for worker in ROLES[1:])
            receipt = await scheduler.send_message(aid, 0, "Host candidate inventory: both coders have ended", content)
            if receipt.startswith("Error"):
                self.errors["notification"] = receipt

    def bind(self, stack: AsyncExitStack) -> None:
        precheck = SessionRunUseCase.precheck
        call_model = SessionRunUseCase.run_llm_call
        finish_candidate = Scheduler._append_worktree_diff

        async def check(runner, cancel_event):
            role = runner.agent.name
            stage = self.stage(role)
            if role in ROLES[1:] and role not in self.ready:
                try:
                    await self.save_commit(role)
                except Exception as exc:
                    self.errors[role] = str(exc)[:350]
            if role in self.ready or self.limiter.stages[stage] >= self.limiter.phase_limits[stage]:
                await runner._stop_precheck(f"staged role limit: {stage}")
                return
            await precheck(runner, cancel_event)

        async def complete(runner):
            token = REQUEST_STAGE.set(self.stage(runner.agent.name))
            try:
                await call_model(runner)
            finally:
                REQUEST_STAGE.reset(token)

        async def finish(scheduler, env, result, *, aid=None, role="", partial=False):
            if self.limiter.generous and role == "integrator" and not self.dispatch_receipts:
                await self.dispatch(scheduler)
            response = await finish_candidate(scheduler, env, result, aid=aid, role=role, partial=partial)
            if role in ROLES[1:] and role not in self.ready:
                await self.settle(scheduler, role, aid)
            return response

        stack.enter_context(patch.object(SessionRunUseCase, "precheck", check))
        stack.enter_context(patch.object(SessionRunUseCase, "run_llm_call", complete))
        stack.enter_context(patch.object(Scheduler, "_append_worktree_diff", finish))


def staged_team_config(path: Path, limiter: RequestLimit, token_limits: dict[str, int]) -> Path:
    config = yaml.safe_load(TEAM_CONFIG.read_text(encoding="utf-8"))
    phase_limits = limiter.phase_limits
    lead = config["roles"]["integrator"]
    if limiter.generous:
        lead["prompt"] = (
            "You are the Integrator. The host sends both public feature briefs when your preparation turn ends. "
            f"You have up to {phase_limits['dispatch']} preparation calls. Inspect shared interfaces if helpful, "
            "then end the turn promptly with submit to release both coders. Do not edit the repository "
            "until the host candidate inventory arrives. Coder interface notes can inform your merge plan. "
            "Keep the existing tests intact, and put any new tests in separate files. "
        )
    else:
        lead["prompt"] += (
            f"\nThe dispatch phase has at most {phase_limits['dispatch']} model calls. "
            "Send both cards in your first tool batch. "
            "Do not run a baseline test before dispatch. When both cards are sent, end the turn and "
            "wait for the host candidate inventory. "
        )
    lead["prompt"] += (
        f"You have {phase_limits['integrate']} separate calls for integration. "
        "The inventory says whether to cherry-pick a commit or apply a temporary patch. "
        "Integrate, run focused joint verification, commit, and submit."
    )
    for role in ROLES[1:]:
        role_config = config["roles"][role]
        original = role_config["prompt"]
        role_config["prompt"] = original[:original.index("Commit the complete changes")] + (
            f"You have at most {phase_limits[role]} model calls. Commit a first runnable version early. The host "
            "transfers committed changes automatically and reports available candidates at the end "
            "of the coding phase. Focus your tests and commit corrections. Finish promptly with submit."
        )
        if limiter.generous:
            role_config["prompt"] += " Keep existing tests intact. Put any new tests in a feature-specific file."
    for role, quota in token_limits.items():
        config["roles"][role]["budget"] = {"tokens": quota}
    path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return path


def evaluate_candidate(
    image: str, run_dir: Path, path: Path, features: tuple[int, int],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    exact = [
        evaluate_feature(image, path, feature, run_dir / f"evaluation-feature{feature}.json")
        for feature in features
    ]
    blocks = split_patch_blocks(path.read_text(encoding="utf-8"))
    # Mirror the single-agent source-only diagnostic as a separate result.
    retained = [block for block in blocks if git_header_tokens(block[0]) != [
        f"a/{EVAL_TEST_FILE}", f"b/{EVAL_TEST_FILE}",
    ]]
    if len(retained) == len(blocks):
        return exact, exact
    derived = run_dir / "diagnostic-source-only.patch"
    derived.write_text("".join("".join(block) for block in retained), encoding="utf-8")
    return exact, [
        evaluate_feature(image, derived, feature, run_dir / f"diagnostic-source-only-feature{feature}.json")
        for feature in features
    ]


async def run_team(
    args: argparse.Namespace, key: str, *, transport: Any = None, limiter: RequestLimit | None = None,
) -> dict[str, Any]:
    generous = getattr(args, "generous", False)
    limiter = limiter or RequestLimit(
        staged=generous or getattr(args, "staged", False),
        max_requests=getattr(args, "max_requests", None), generous=generous,
    )
    staged = limiter.staged
    integrator_tokens = GENEROUS_INTEGRATOR_TOKENS if generous else getattr(args, "integrator_tokens", None)
    reclaim_coder_tokens = generous or getattr(args, "reclaim_coder_tokens", False)
    token_limits = role_token_limits(integrator_tokens, limiter.max_total_tokens)
    if token_limits and not staged:
        raise ValueError("role token limits require staged team mode")
    if reclaim_coder_tokens and not token_limits:
        raise ValueError("coder token reclamation requires staged team mode with explicit role token limits")
    require_new_path(args.run_dir, "team run directory")
    args.run_dir.mkdir(parents=True)
    generation = args.run_dir / "generation"
    generation.mkdir()
    os.environ["OPENCOLLAB_API_USAGE_LOG"] = str((generation / "api-usage.jsonl").resolve())
    mode = team_mode(staged, limiter.max_requests, integrator_tokens, reclaim_coder_tokens, generous)
    run_id = f"{args.task}-team-{mode}-r{getattr(args, 'repeat', 1)}-{uuid.uuid4().hex[:8]}"
    team_config = (
        staged_team_config(args.run_dir / "team-config.yaml", limiter, token_limits)
        if staged else TEAM_CONFIG
    )
    prompt_file = args.run_dir / "task.md"
    features = TASK_FEATURES[args.task]
    render_prompt(prompt_file, features)
    raw_path = generation / "raw-candidate.patch"
    staged_team = None
    started = time.monotonic()
    async with AsyncExitStack() as stack:
        seats = {
            role: await stack.enter_async_context(isolated_pilot_workspace(args.workspace, args.image))
            for role in ROLES
        }
        registered = {role: seat.container_reference for role, seat in seats.items()}
        if len(set(registered.values())) != len(ROLES):
            raise RuntimeError("The three roles require distinct Docker containers.")
        handoff = Handoff(seats, generation, run_id, features)
        if staged:
            staged_team = StagedTeam(handoff, limiter, reclaim_coder_tokens=reclaim_coder_tokens)
            staged_team.bind(stack)

        try:
            with (
                limiter.bind_client(transport),
                patch.dict(SCHEDULER_TOOL_FACTORIES, message_agent=lambda scheduler: TeamMessage(scheduler, handoff)),
            ):
                result = await OpenCollab(
                    args.workspace, model=MODEL, provider="openai", api_key=key, base_url=ENDPOINT,
                    environment_providers={"docker-session": lambda **options: SeatPool(seats, **options)},
                    config={
                        "thinking": False, "thinking_params": {"thinking": {"type": THINKING}},
                        "temperature": 0.2, "max_output_tokens": limiter.max_output_tokens,
                        "context_window": 1_000_000, "llm_max_retries": 0,
                        "provider_error_time_budget": 0, "llm_stream_chat": False, "llm_timeout": 180,
                    },
                ).team(
                    prompt_file.read_text(encoding="utf-8"), config=team_config,
                    budget=None if token_limits else limiter.max_total_tokens,
                    timeout=limiter.timeout_seconds, max_steps=limiter.max_requests,
                    artifacts=generation / "artifacts",
                    prebuild_team=True, serialize_turns=True, isolation="docker-session",
                    allow_unisolated_shell=False, run_id=run_id,
                )
            framework = {"status": result.status, "reason": result.reason, "tokens": result.tokens}
        except Exception as exc:
            framework = {"status": "failed", "reason": f"{type(exc).__name__}: {exc}"[:700], "tokens": None}
        if limiter.denied and (
            limiter.sent >= limiter.max_requests or limiter.denial_reason == "shared team output allowance reached"
        ):
            framework["transport_reported_reason"] = framework["reason"]
            framework["status"] = "stopped"
            framework["reason"] = limiter.denial_reason
        capture_errors = {}
        for role, seat in seats.items():
            path = raw_path if role == "integrator" else generation / f"{role}-candidate.patch"
            try:
                path.write_text(await export_candidate(seat), encoding="utf-8")
            except (RuntimeError, OSError, ValueError) as exc:
                capture_errors[role] = str(exc)[:500]
        integrator = seats["integrator"]
        head = _complete(await integrator.exec_cmd("git rev-parse HEAD"), "read Integrator HEAD").strip()
        status = _complete(await integrator.exec_cmd("git status --porcelain"), "read Integrator status")
    generation_elapsed_seconds = round(time.monotonic() - started, 3)
    exact, diagnostic = [], []
    if transport is None and raw_path.is_file() and raw_path.stat().st_size:
        exact, diagnostic = evaluate_candidate(args.image, args.run_dir, raw_path, features)
    record = {
        "schema_version": 1, "run_id": run_id, "task": args.task, "features": list(features),
        "model": MODEL, "thinking": THINKING, "base_commit": BASE_COMMIT, "image_id": image_id(args.image),
        "max_requests": limiter.max_requests, "max_total_tokens": limiter.max_total_tokens,
        "role_token_limits": token_limits or None,
        "reclaim_coder_tokens": reclaim_coder_tokens,
        "max_output_tokens_per_request": limiter.max_output_tokens, "max_cost_cny": limiter.max_cost_cny,
        "timeout_seconds": limiter.timeout_seconds,
        "max_total_output_tokens": limiter.output_ceiling,
        "conservative_cost_cny": limiter.conservative_cost_cny,
        "framework": framework, "requests": limiter.sent, "requests_denied": limiter.denied, "retries": 0,
        "elapsed_seconds": round(time.monotonic() - started, 3), "head_commit": head,
        "generation_elapsed_seconds": generation_elapsed_seconds,
        "working_tree_clean": not status.strip(),
        "handoffs": {role: manifest["head_commit"] for role, manifest in handoff.received.items()},
        **({
            "requests_by_phase": limiter.stages,
            "phase_limits": limiter.phase_limits,
            "candidate_inventory": staged_team.ready,
            "stage_errors": staged_team.errors,
            "token_reallocation": staged_team.token_reallocation,
        } if staged_team is not None else {}),
        **({"host_dispatch_receipts": staged_team.dispatch_receipts} if generous and staged_team is not None else {}),
        "containers": {role: hashlib.sha256(cid.encode()).hexdigest() for role, cid in registered.items()},
        "capture_errors": capture_errors,
        "evaluations": [{k: r[k] for k in ("feature", "tests_started", "passed")} for r in exact],
        "diagnostic_evaluations": [{k: r[k] for k in ("feature", "tests_started", "passed")} for r in diagnostic],
    }
    (args.run_dir / "result.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record


def main() -> int:
    args = parse_args()
    limiter = RequestLimit(staged=args.staged, max_requests=args.max_requests, generous=args.generous)
    if limiter.output_ceiling < limiter.max_output_tokens or limiter.conservative_cost_cny > limiter.max_cost_cny:
        raise RuntimeError("configured token and request limits exceed the CNY cap")
    if not args.execute:
        image_id(args.image)
        print(json.dumps({
            "task": args.task, "features": TASK_FEATURES[args.task], "roles": ROLES, "api_calls_made": 0,
            "max_requests": limiter.max_requests, "phase_limits": limiter.phase_limits if args.staged else None,
            "max_total_tokens": limiter.max_total_tokens, "max_output_tokens_per_request": limiter.max_output_tokens,
            "max_cost_cny": limiter.max_cost_cny, "timeout_seconds": limiter.timeout_seconds,
            "role_token_limits": role_token_limits(args.integrator_tokens, limiter.max_total_tokens) or None,
            "reclaim_coder_tokens": args.reclaim_coder_tokens,
            "host_dispatch": args.generous,
            "worst_case_cost_cny": limiter.conservative_cost_cny,
        }, indent=2))
        return 0
    print(json.dumps(asyncio.run(run_team(args, load_api_key(args.env_file))), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
