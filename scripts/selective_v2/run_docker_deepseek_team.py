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
import subprocess
import tempfile
import time
import uuid
from contextlib import AsyncExitStack, nullcontext
from contextvars import ContextVar
from math import floor
from pathlib import Path
from typing import Any
from unittest.mock import patch

# Isolated overlay: use these copies first, shared untouched project scripts second.
import sys
sys.path.insert(1, str(Path(__file__).resolve().parent.parent))

import httpx
import openai
import yaml
from delivery_protocol import capture_delivery
from handoff_admission import HandoffAdmission, PreparedHandoff, RejectedHandoff, digest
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
from staged_dispatch import StagedDispatch
from verified_team_delivery import REVIEW_DRAFT, VerifiedDelivery, VerifiedSubmit

from opencollab import OpenCollab
from opencollab.adapters._git_patch_bytes import _complete, _complete_patch
from opencollab.adapters.git_patch import guarded_staged_diff_command
from opencollab.adapters.tools.message import MessageAgentTool
from opencollab.application.scheduler import Scheduler
from opencollab.application.session_run import SessionRunUseCase
from opencollab.bootstrap.tool_registry import SCHEDULER_TOOL_FACTORIES, STATELESS_TOOL_FACTORIES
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
VERIFIED_COST_CNY = 4.00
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
    parser.add_argument("--verified-delivery", action="store_true", help="verify and close an integrated delivery")
    parser.add_argument("--handoff-guard-contract", type=Path, help="enable the handoff guard with host contract JSON")
    parser.add_argument("--dispatch-contract", action="store_true", help="validate dispatch before Coder turns")
    parser.add_argument("--handoff-recovery", action="store_true", help="verify and recover frozen handoff artifacts")
    parser.add_argument("--selective-guard", action="store_true", help="opt in to V2 selective guard (review candidate)")
    parser.add_argument("--native-submit-budget", action="store_true",
                        help="use native role budgets instead of the separate two-attempt Coder submit cap")
    parser.add_argument("--native-budget", action="store_true", help="use OpenCollab role and step limits")
    parser.add_argument("--native-team-tokens", type=int, help="native aggregate token budget")
    parser.add_argument("--native-steps-per-seat", type=int, help="native maximum steps per role")
    parser.add_argument("--native-output-tokens", type=int, help="native maximum output per request")
    parser.add_argument("--dispatch-only", action="store_true", help="use the contract for dispatch only")
    parser.add_argument("--integrator-tokens", type=int, help="assign this many of the shared tokens to the Integrator")
    parser.add_argument(
        "--reclaim-coder-tokens", action="store_true",
        help="transfer unused coder tokens to the Integrator after both coders finish",
    )
    args = parser.parse_args()
    if args.verified_delivery and not args.generous:
        parser.error("--verified-delivery requires --generous")
    if args.handoff_guard_contract and not args.verified_delivery:
        parser.error("--handoff-guard-contract requires --verified-delivery")
    if args.dispatch_contract and not args.handoff_guard_contract:
        parser.error("--dispatch-contract requires --handoff-guard-contract")
    if args.handoff_recovery and not args.handoff_guard_contract:
        parser.error("--handoff-recovery requires --handoff-guard-contract")
    if args.selective_guard and not (args.dispatch_contract and args.handoff_recovery):
        parser.error("--selective-guard requires --dispatch-contract and --handoff-recovery")
    if args.selective_guard and args.run_dir is None:
        parser.error("--selective-guard requires a new explicit --run-dir")
    if args.dispatch_only and (not args.dispatch_contract or args.handoff_recovery):
        parser.error("--dispatch-only requires --dispatch-contract and excludes --handoff-recovery")
    native_budget = args.native_budget or args.dispatch_contract or args.handoff_recovery
    if args.native_submit_budget and not (native_budget and args.verified_delivery):
        parser.error("--native-submit-budget requires native budgets and Verified Delivery")
    native_limits = (args.native_team_tokens, args.native_steps_per_seat, args.native_output_tokens)
    if any(value is not None for value in native_limits) and (
        not native_budget or any(value is not None and value <= 0 for value in native_limits)
    ):
        parser.error("Native budget overrides require a native-budget mode and positive values.")
    if args.generous:
        if args.max_requests is not None or (args.integrator_tokens is not None and not native_budget):
            parser.error("--generous sets its own request and token limits")
        args.staged = args.reclaim_coder_tokens = True
        args.max_requests = GENEROUS_MAX_REQUESTS
        if args.integrator_tokens is None:
            args.integrator_tokens = GENEROUS_INTEGRATOR_TOKENS
    elif args.max_requests is None:
        args.max_requests = MAX_STEPS
    if args.max_requests != MAX_STEPS and not args.staged:
        parser.error("the 60-request budget requires --staged")
    if args.integrator_tokens is not None:
        if not args.staged:
            parser.error("--integrator-tokens requires --staged")
        try:
            tokens = args.native_team_tokens or (GENEROUS_TOTAL_TOKENS if args.generous else MAX_TOTAL_TOKENS)
            role_token_limits(args.integrator_tokens, tokens)
        except ValueError as exc:
            parser.error(str(exc))
    if args.reclaim_coder_tokens and args.integrator_tokens is None:
        parser.error("--reclaim-coder-tokens requires --staged and --integrator-tokens")
    if args.run_dir is None:
        mode = team_mode(
            args.staged, args.max_requests, args.integrator_tokens, args.reclaim_coder_tokens, args.generous,
        )
        if args.verified_delivery:
            mode += "-verified"
        if args.handoff_recovery:
            mode += "-recovery"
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


async def archive_candidate(environment: Any, path: Path) -> str:
    try:
        raw = await export_candidate(environment)
        path.write_bytes(raw.encode())
        return raw
    except (RuntimeError, OSError, ValueError):
        # An unresolved index can prevent a replayable patch. Retain its raw evidence.
        result = await environment.exec_cmd(f"git diff --binary --full-index {BASE_COMMIT} --")
        path.write_bytes(result.stdout.encode())
        raise


class Handoff:
    def __init__(
        self, seats: dict[str, Any], run_dir: Path, run_id: str, features: tuple[int, int],
        admission: HandoffAdmission | None = None,
    ) -> None:
        self.seats = seats
        self.run_dir = run_dir
        self.run_id = run_id
        self.features = dict(zip(ROLES[1:], features, strict=True))
        self.received: dict[str, dict[str, Any]] = {}
        self.admission = admission
        self.releases: dict[str, dict[str, Any]] = {}

    @property
    def recovery(self) -> bool:
        return self.admission is not None and self.admission.recovery

    async def release(self, role: str, artifact: PreparedHandoff) -> tuple[str, dict[str, Any]]:
        record = artifact.record()
        local = artifact.path
        if digest(local.read_bytes()) != record["sha256"]:
            raise RejectedHandoff("The frozen candidate changed after verification.")
        kind = "verified" if artifact.verified else "unverified"
        remote = f"/tmp/opencollab-{role}-{record['sha256']}-{kind}.patch"
        recipient = self.seats["integrator"]
        _run("docker", "cp", str(local), f"{recipient.container_reference}:{remote}")
        actual = _complete(await recipient.exec_cmd(f"sha256sum -- {shlex.quote(remote)}"), "verify transferred patch")
        if actual.split()[0] != record["sha256"]:
            raise RejectedHandoff("Transferred patch does not match the verification record.")
        record.update(remote=remote, delivery_status=kind)
        if artifact.verified:
            self.releases[role] = record
            return (
                f"{role}: VERIFIED CANDIDATE at {remote}. Apply relative to the common base.",
                record,
            )
        instruction = ("Optional evidence is incomplete; may integrate as unverified, subject to final public review. "
                       if artifact.decision.get("policy_action") == "warn" else "Inspect and repair before integration. ")
        return (
            f"{role}: UNVERIFIED RECOVERY ARTIFACT at {remote}. {instruction}"
            f"Public evidence: {self.admission.feedback(artifact.decision)}",
            record,
        )

    async def deliver(self, role: str, *, allow_dirty: bool = False) -> str:
        source = self.seats[role]
        if self.recovery:
            raw = await archive_candidate(source, self.run_dir / f"{role}-handoff-raw.patch")
            artifact = await self.admission.prepare(role, raw, "explicit_handoff")
            if not artifact.verified and not (getattr(self.admission, "selective", False) and artifact.forwardable):
                raise RejectedHandoff(self.admission.feedback(artifact.decision))
            note, _ = await self.release(role, artifact)
            return note
        recipient = self.seats["integrator"]
        status = _complete(await source.exec_cmd("git status --porcelain"), "check coder index")
        if status.strip() and not allow_dirty:
            raise ValueError("Commit your working tree changes before sending HANDOFF.")
        head = _complete(await source.exec_cmd("git rev-parse HEAD"), "read coder HEAD").strip()
        prior = self.received.get(role)
        if self.admission is not None:
            patch = _complete(
                await source.exec_cmd(f"git diff --binary {BASE_COMMIT} {head} --"), "freeze committed patch",
            )
            await self.admission.require(role, patch, "automatic_commit" if allow_dirty else "explicit_handoff")
        if prior is not None:
            if prior["head_commit"] == head:
                raise ValueError("This commit was already handed off.")
            if self.admission is None:
                await _transfer_commit(source, recipient, head, role)
            # A correction must reach the integrator as an increment.
            increment_base = prior["head_commit"]
        else:
            increment_base = BASE_COMMIT
        verification = await capture_delivery(
            source, self.run_dir / "handoffs", run_id=self.run_id,
            agent_id=role, feature_id=str(self.features[role]), base_commit=BASE_COMMIT,
        )
        if self.admission is not None:
            captured = Path(verification["artifact_path"]) / "solution.patch"
            if verification["head_commit"] != head or digest(captured.read_bytes()) != digest(patch):
                raise RejectedHandoff("The workspace changed after verification. Submit the current candidate again.")
        if prior is None or self.admission is not None:
            await _transfer_commit(source, recipient, head, role, checked=self.admission is not None)
        self.received[role] = verification
        return (
            f"Verified HANDOFF: {role} feature {self.features[role]}, head {head}, "
            f"increment base {increment_base}. The Git objects have been imported into the "
            "Integrator's repository. For a correction cherry-pick only the commits after "
            "the increment base."
        )


async def _transfer_commit(source: Any, recipient: Any, head: str, role: str, *, checked: bool = False) -> None:
    remote = f"/tmp/opencollab-handoff-{uuid.uuid4().hex}.bundle"
    path = shlex.quote(remote)
    ref = f"refs/opencollab-handoffs/{role}"
    _complete(await source.exec_cmd(
        f"git bundle create {path} HEAD ^{BASE_COMMIT}", timeout=120,
    ), "create coder bundle")
    try:
        if checked:
            heads = _complete(await source.exec_cmd(f"git bundle list-heads {path} HEAD"), "verify frozen bundle")
            if heads.split() != [head, "HEAD"]:
                raise RejectedHandoff("The Git bundle no longer matches the verified commit.")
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
    def __init__(
        self, scheduler: Any, handoff: Handoff, delivery: VerifiedDelivery | None = None,
        dispatch: StagedDispatch | None = None,
    ) -> None:
        super().__init__(scheduler)
        self.handoff = handoff
        self.delivery = delivery
        self.dispatch = dispatch

    async def execute_with_runtime(self, params: dict[str, Any], runtime: Any) -> str:
        if self.dispatch is not None:
            target = self._resolve_target(params)
            roster = self._scheduler.team_snapshot()
            target_role = next((item["role"] for item in roster if item["aid"] == target), None)
            if target_role in self.dispatch.briefs:
                if not self.dispatch.sealed:
                    self.dispatch.events.append({"route": "message_agent", "role": target_role, "status": "fail",
                                                 "enqueued": False, "reason": "unvalidated_pre_dispatch_message"})
                    self.dispatch.save()
                    return "Error: use dispatch_task for Coder assignments before validated dispatch is published."
                params = {**params, "summary": "Discussion only: " + params["summary"],
                          "content": "Informational message. It cannot change the accepted task contract.\n"
                                     + params["content"]}
        if self.delivery is not None:
            target = self._resolve_target(params)
            source = self.delivery.aid_to_role.get(runtime.aid)
            if runtime.aid == 0 and not self.delivery.candidates_ready and self.dispatch is None:
                return "The host dispatches task briefs. Save your independent acceptance checks and submit to wait."
            if source in ROLES[1:] and target == 0:
                receipt = "Recorded for the host inventory. The Integrator will receive both candidates together."
                if self.handoff.admission is not None and re.match(r"\s*HANDOFF\b", params["summary"], re.IGNORECASE):
                    try:
                        receipt = await self.handoff.deliver(source)
                    except (OSError, RuntimeError, ValueError) as exc:
                        return f"Error: handoff not accepted. {str(exc)[:1700]}"
                self.delivery.notes.append({"role": source, "summary": params["summary"], "content": params["content"]})
                return receipt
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


def request_limit(args: argparse.Namespace) -> RequestLimit:
    generous = getattr(args, "generous", False)
    verified = getattr(args, "verified_delivery", False)
    limiter = RequestLimit(
        staged=generous or getattr(args, "staged", False),
        max_requests=getattr(args, "max_requests", None), generous=generous,
        max_cost_cny=VERIFIED_COST_CNY if verified else None,
    )
    if verified:
        if not generous:
            raise ValueError("verified delivery requires the generous staged profile")
        preparation = min(6, limiter.phase_limits["dispatch"])
        limiter.phase_limits["integrate"] += limiter.phase_limits["dispatch"] - preparation
        limiter.phase_limits["dispatch"] = preparation
    # Values in native mode are forwarded to SDK configuration, never enforced by RequestLimit.
    for argument, option in (
        ("native_team_tokens", "max_total_tokens"), ("native_steps_per_seat", "max_requests"),
        ("native_output_tokens", "max_output_tokens"),
    ):
        value = getattr(args, argument, None)
        if value is not None:
            setattr(limiter, option, value)
    return limiter


def provider_context(limiter: RequestLimit, transport: Any, *, native_budget: bool):
    if not native_budget:
        return limiter.bind_client(transport)
    if transport is None:
        return nullcontext()
    if not isinstance(transport, httpx.MockTransport):
        raise ValueError("Native test transport must be an HTTPX mock.")
    constructor = openai.AsyncOpenAI

    def make_client(**settings: Any) -> Any:
        return constructor(**settings, http_client=httpx.AsyncClient(transport=transport))

    return patch.object(openai, "AsyncOpenAI", make_client)


class StagedTeam:
    """Reserve integration calls and collect coder outputs before waking the lead."""

    def __init__(
        self, handoff: Handoff, limiter: RequestLimit, *, reclaim_coder_tokens: bool,
        delivery: VerifiedDelivery | None = None,
        dispatch_contract: StagedDispatch | None = None,
        native_budget: bool = False,
    ) -> None:
        self.handoff = handoff
        self.limiter = limiter
        self.ready: dict[str, str] = {}
        self.errors: dict[str, str] = {}
        self.reclaim_coder_tokens = reclaim_coder_tokens
        self.token_reallocation: dict[str, Any] | None = None
        self.dispatch_receipts: dict[str, str] = {}
        self.delivery = delivery
        self.dispatch_contract = dispatch_contract
        self.native_budget = native_budget or dispatch_contract is not None or handoff.recovery
        self.integrable: dict[str, dict[str, Any]] = {}
        self.degraded: dict[str, dict[str, Any]] = {}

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
        if self.delivery is not None:
            self.delivery.aid_to_role = {aid: role for role, aid in aids.items()}
            try:
                await self.delivery.freeze_review()
            except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                self.errors["public_acceptance_capture"] = str(exc)[:350]
        if self.dispatch_contract is not None:
            self.dispatch_receipts.update(await self.dispatch_contract.publish(scheduler))
            if not self.dispatch_contract.sealed:
                self.errors["dispatch_contract"] = "Validated dispatch incomplete; Coder turns are not released."
            else:
                self.errors.pop("dispatch_contract", None)
            return
        for role, feature in self.handoff.features.items():
            spec = (TASK_ROOT / f"feature{feature}" / "feature.md").read_text(encoding="utf-8").strip()
            receipt = await scheduler.send_message(
                aids["integrator"], aids[role], f"Host task brief: feature {feature}", spec,
            )
            self.dispatch_receipts[role] = receipt
            if receipt.startswith("Error"):
                self.errors[f"dispatch_{role}"] = receipt

    async def settle(self, scheduler: Scheduler, role: str, aid: int) -> None:
        self.integrable.pop(role, None)
        try:
            if self.handoff.recovery:
                await self.settle_recovery(scheduler, role, aid)
            else:
                await self.settle_legacy(role)
        except RejectedHandoff as exc:
            self.errors[role] = str(exc)[:350]
            self.ready[role] = f"{role}: candidate rejected by public handoff checks; no candidate released."
        except Exception as exc:
            self.errors[role] = str(exc)[:350]
            self.ready[role] = f"{role}: candidate capture failed; see the run log."
        if len(self.ready) == 2:
            if self.reclaim_coder_tokens:
                self.reclaim_tokens(scheduler)
            content = "\n".join(self.ready[worker] for worker in ROLES[1:])
            if self.delivery is not None:
                self.delivery.candidates_ready = True
                last_notes = {note["role"]: note for note in self.delivery.notes}
                for worker, note in last_notes.items():
                    content += f"\n{worker} interface note: {note['summary'][:160]} {note['content'][:480]}"
            receipt = await scheduler.send_message(aid, 0, "Host candidate inventory: both coders have ended", content)
            if receipt.startswith("Error"):
                self.errors["notification"] = receipt

    async def settle_recovery(self, scheduler: Scheduler, role: str, aid: int) -> None:
        state = scheduler.table.get(aid)
        terminal_reason = getattr(getattr(state, "state", None), "terminal_reason", None)
        generation = self.handoff.run_dir
        patch_text = await archive_candidate(self.handoff.seats[role], generation / f"{role}-collected-raw.patch")
        admission = self.handoff.admission
        latest = await admission.prepare(role, patch_text, "automatic_collection")
        if latest.verified:
            self.ready[role], self.integrable[role] = await self.handoff.release(role, latest)
        else:
            notes = []
            prior = next(
                (item for owner, _, item in reversed(admission.prepared) if owner == role and item.verified), None,
            )
            if prior is not None:
                message, self.integrable[role] = await self.handoff.release(role, prior)
                notes.append(message)
            if latest.path.stat().st_size:
                message, self.degraded[role] = await self.handoff.release(role, latest)
                self.degraded[role]["terminal_reason"] = terminal_reason
                notes.append(message)
            self.ready[role] = "\n".join(notes) or f"{role}: no nonempty candidate available."

    async def settle_legacy(self, role: str) -> None:
        try:
            await self.save_commit(role)
        except RejectedHandoff:
            # The final worktree may differ from its rejected HEAD.
            pass
        environment = self.handoff.seats[role]
        patch_text = await export_candidate(environment)
        record = self.handoff.received.get(role)
        dirty = _complete(await environment.exec_cmd(
            "git status --porcelain",
        ), "check coder candidate status").strip()
        if record and not dirty and self.delivery is None:
            self.ready[role] = f"{role}: committed {record['head_commit']} (imported and ready to integrate)."
        elif patch_text:
            decision = (
                await self.handoff.admission.require(role, patch_text, "candidate_inventory")
                if self.handoff.admission is not None else None
            )
            local = self.handoff.run_dir / f"{role}-handoff.patch"
            local.write_bytes(patch_text.encode())
            suffix = f"-{digest(patch_text)[:12]}" if decision else ""
            remote = f"/tmp/opencollab-{role}{suffix}-candidate.patch"
            recipient = self.handoff.seats["integrator"].container_reference
            _run("docker", "cp", str(local), f"{recipient}:{remote}")
            self.integrable[role] = {"sha256": digest(patch_text), "remote": remote,
                                     "admission_status": decision["status"] if decision else "disabled"}
            if self.delivery is None:
                self.ready[role] = (
                    f"{role}: temporary candidate at {remote}, not a submitted commit. "
                    "Apply this complete patch relative to the common base; do not also cherry-pick "
                    "a prior commit for this role. Validate the implementation and solve any conflicts."
                )
            else:
                version = f"complete patch from commit {record['head_commit']}" if record and not dirty else (
                    "temporary candidate"
                )
                self.ready[role] = (
                    f"{role}: {version} at {remote}. Apply all changes from the common base. "
                    "Do not also cherry-pick this role's commits. Validate the implementation and fix conflicts."
                )
        else:
            self.ready[role] = f"{role}: no changes available."
        if self.delivery is not None:
            paths = await self.delivery.protected_test_edits(role)
            if paths:
                self.ready[role] += " " + self.delivery.test_path_feedback(paths)

    def bind(self, stack: AsyncExitStack) -> None:
        precheck = SessionRunUseCase.precheck
        call_model = SessionRunUseCase.run_llm_call
        finish_candidate = Scheduler._append_worktree_diff
        message_route_error = Scheduler._message_route_error

        async def check(runner, cancel_event):
            role = runner.agent.name
            stage = self.stage(role)
            if role in ROLES[1:] and role not in self.ready and not self.handoff.recovery:
                try:
                    await self.save_commit(role)
                except Exception as exc:
                    self.errors[role] = str(exc)[:350]
            if role in self.ready or (
                not self.native_budget and self.limiter.stages[stage] >= self.limiter.phase_limits[stage]
            ):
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
            pending = not self.dispatch_contract.sealed if self.dispatch_contract else not self.dispatch_receipts
            if self.limiter.generous and role == "integrator" and pending and (
                self.dispatch_contract is None or not partial
            ):
                await self.dispatch(scheduler)
            response = await finish_candidate(scheduler, env, result, aid=aid, role=role, partial=partial)
            if role in ROLES[1:] and role not in self.ready:
                await self.settle(scheduler, role, aid)
            if self.handoff.recovery and role in ROLES[1:]:
                return "Coder turn ended. The host candidate inventory identifies the frozen artifacts."
            delivery = self.delivery
            if (
                delivery is not None and role == "integrator" and not partial and delivery.candidates_ready
                and not delivery.closed and not delivery.missing_submit_reminder
            ):
                delivery.missing_submit_reminder = True
                coder = next(aid for aid, name in delivery.aid_to_role.items() if name == "coder_a")
                await scheduler.send_message(coder, 0, "Host closeout reminder", (
                    "Both candidates are available. Integrate them and call submit to verify and save the final tree."
                ))
            return response

        def route_error(scheduler, aid, message):
            delivery = self.delivery
            if delivery is not None and aid == 0:
                if delivery.closed:
                    return "verified_delivery_closed", "The Integrator has closed its verified delivery."
                if message.kind == "stop_notice":
                    return "status_in_candidate_inventory", "Coder outcomes are carried by the host inventory."
            return message_route_error(scheduler, aid, message)

        stack.enter_context(patch.object(SessionRunUseCase, "precheck", check))
        stack.enter_context(patch.object(SessionRunUseCase, "run_llm_call", complete))
        stack.enter_context(patch.object(Scheduler, "_append_worktree_diff", finish))
        if self.delivery is not None:
            stack.enter_context(patch.object(Scheduler, "_message_route_error", route_error))


def staged_team_config(
    path: Path, limiter: RequestLimit, token_limits: dict[str, int], *,
    verified_delivery: bool = False, native_budget: bool = False, recovery: bool = False,
) -> Path:
    config = yaml.safe_load(TEAM_CONFIG.read_text(encoding="utf-8"))
    phase_limits = limiter.phase_limits
    lead = config["roles"]["integrator"]
    if verified_delivery:
        lead["prompt"] = (
            "You are the Integrator. Use the preparation turn to write independent public acceptance checks. "
            f"In your first bash call create {REVIEW_DRAFT} with two short pytest test functions, one for each "
            "public feature. Each must import the proposed public API inside the test and check an explicit "
            "example from the public requirement and, where unambiguous, a negative or boundary case. "
            "Do not derive new requirements from guesswork. Do not run these tests before the code exists. "
            "Keep these tests outside Git. End preparation with submit so the host can freeze them and dispatch. "
            "The host sends candidate inventory and relevant interface notes together. For integration, "
            "check that both candidates are merged and existing test files are unchanged. Use python -m for "
            "workspace probes. Call submit promptly on the first complete merged candidate, even if uncommitted. "
            "The host runs public verification in the workspace, saves a passing commit and closes the run. "
            "If verification fails, fix the smallest demonstrated defect and submit again. "
            "Skip optional dependency installation, formatting tools, and repetitive exploratory probes. "
        )
    elif limiter.generous:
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
        ("" if native_budget else f"You have {phase_limits['integrate']} separate calls for integration. ")
        +
        "The inventory says whether to cherry-pick a commit or apply a temporary patch. "
        + ("Integrate both feature candidates and call submit." if verified_delivery
           else "Integrate, run focused joint verification, commit, and submit.")
    )
    for role in ROLES[1:]:
        role_config = config["roles"][role]
        original = role_config["prompt"]
        role_config["prompt"] = original[:original.index("Commit the complete changes")] + (
            ("" if native_budget else f"You have at most {phase_limits[role]} model calls. ")
            + "Commit a first runnable version early. The host "
            "transfers committed changes automatically and reports available candidates at the end "
            "of the coding phase. Focus your tests and commit corrections. Finish promptly with submit."
        )
        if limiter.generous:
            role_config["prompt"] += " Keep existing tests intact. Put any new tests in a feature-specific file."
        if recovery:
            role_config["prompt"] += " Submit an early runnable candidate and leave headroom to act on public feedback."
    if recovery:
        lead["prompt"] += (
            " Unverified recovery artifacts are partial work. Inspect and repair them before final submit. "
            "Submit an integrated candidate early and leave headroom for a correction."
        )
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


async def select_recovery_for_evaluation(
    delivery: VerifiedDelivery, staged: StagedTeam, raw_path: Path, capture_errors: dict,
    features: tuple[int, int], args: argparse.Namespace, transport: Any,
) -> dict:
    if raw_path.is_file() and "integrator" not in capture_errors:
        try:
            await delivery.prepare_final(raw_path.read_bytes().decode(), "final_collection")
        except (OSError, RuntimeError, ValueError) as exc:
            capture_errors["final_validation"] = str(exc)[:500]
    selected = delivery.final_artifact
    source = "integrator" if selected is not None else None
    if selected is None:
        available = [
            (role, item) for role, _, item in delivery.admission.prepared if item.recoverable_for_evaluation
        ]
        if available:
            source, selected = max(reversed(available), key=lambda pair: (pair[0] == "integrator", pair[1].verified))
    evaluations = []
    record = None
    if selected is not None:
        record = selected.record()
        snapshot = raw_path.parent / "evaluation-candidate.patch"
        snapshot.write_bytes(selected.path.read_bytes())
        if digest(snapshot.read_bytes()) != record["sha256"]:
            raise RuntimeError("Candidate for official evaluation differs from its validation record.")
        if transport is None:
            evaluations = [
                evaluate_feature(args.image, snapshot, feature, args.run_dir / f"evaluation-feature{feature}.json")
                for feature in features
            ]
    return {
        "final_delivery_status": (
            "accepted" if delivery.closed else "unverified_progress" if selected else "no_candidate"
        ),
        "evaluation_source_role": source, "evaluation_candidate": record, "evaluations": evaluations,
        "verified_coder_deliveries": staged.integrable, "unverified_coder_recovery": staged.degraded,
    }


async def run_team(
    args: argparse.Namespace, key: str, *, transport: Any = None, limiter: RequestLimit | None = None,
) -> dict[str, Any]:
    generous = getattr(args, "generous", False)
    verified = getattr(args, "verified_delivery", False)
    structured = getattr(args, "dispatch_contract", False)
    recovery = getattr(args, "handoff_recovery", False)
    dispatch_only = getattr(args, "dispatch_only", False)
    selective = getattr(args, "selective_guard", False)
    if selective and not (structured and recovery):
        raise ValueError("Selective Guard requires structured dispatch and recovery.")
    if selective and transport is None:
        raise RuntimeError("V2 review bundle: local OpenCollab + Docker mocked-provider integration is still required before paid execution.")
    native_budget = structured or recovery or getattr(args, "native_budget", False)
    if (structured or recovery) and (not verified or not getattr(args, "handoff_guard_contract", None)):
        raise ValueError("Structured dispatch and recovery require the public contract and Verified Delivery.")
    if dispatch_only and (not structured or recovery):
        raise ValueError("Dispatch-only mode excludes handoff recovery.")
    if native_budget and os.getenv("OPENCOLLAB_UNBOUNDED_LIMITS", "").lower() in {"1", "true", "yes", "on"}:
        raise ValueError("OpenCollab native limits must be enabled.")
    native_submit_budget = getattr(args, "native_submit_budget", False)
    if native_submit_budget and not (native_budget and verified):
        raise ValueError("Native submit budget requires native limits and Verified Delivery.")
    limiter = limiter or request_limit(args)
    staged = limiter.staged
    integrator_tokens = getattr(args, "integrator_tokens", None)
    if generous and (integrator_tokens is None or not native_budget):
        integrator_tokens = GENEROUS_INTEGRATOR_TOKENS
    reclaim_coder_tokens = not native_budget and (generous or getattr(args, "reclaim_coder_tokens", False))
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
    if verified:
        mode += "-verified"
    if recovery:
        mode += "-recovery"
    if selective:
        mode += "-selective-v2"
    run_id = f"{args.task}-team-{mode}-r{getattr(args, 'repeat', 1)}-{uuid.uuid4().hex[:8]}"
    team_config = (
        staged_team_config(
            args.run_dir / "team-config.yaml", limiter, token_limits, verified_delivery=verified,
            native_budget=native_budget, recovery=recovery,
        )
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
        contract_path = getattr(args, "handoff_guard_contract", None)
        shared_contract = (
            HandoffAdmission.from_file(
                image_id(args.image), contract_path, generation / "handoff-admission", recovery=recovery,
                selective=selective,
            )
            if contract_path else None
        )
        if recovery and not set(ROLES) <= shared_contract.profiles.keys():
            raise ValueError("Recovery requires public contracts for the Integrator and both Coders.")
        admission = None if dispatch_only else shared_contract
        handoff = Handoff(seats, generation, run_id, features, admission)
        delivery = VerifiedDelivery(
            seats, generation, export_candidate, admission,
            max_submit_attempts=2 if admission and not native_submit_budget else None,
        ) if verified else None
        if delivery is not None and native_submit_budget:
            delivery.audit_submit_attempts = True
        dispatch = None
        if structured:
            briefs = {role: (TASK_ROOT / f"feature{feature}" / "feature.md").read_text(encoding="utf-8").strip()
                      for role, feature in handoff.features.items()}
            dispatch = StagedDispatch(shared_contract, seats, briefs, generation / "dispatch-events.json")
            config = yaml.safe_load(team_config.read_text(encoding="utf-8"))
            lead = config["roles"]["integrator"]
            lead["tools"].append("dispatch_task")
            lead["prompt"] += dispatch.instructions()
            if selective:
                lead["prompt"] += " Use the registered symbol writes; do not spend turns revising harmless file granularity."
            for role in ROLES[1:]:
                config["roles"][role]["prompt"] += (
                    "\nOnly Host-validated task dispatch sets the write scope or dependencies. "
                    "Treat discussion messages as informational."
                )
            team_config.write_text(yaml.safe_dump(config, sort_keys=False, allow_unicode=True), encoding="utf-8")
            delivery.dispatch_contract = dispatch
        if staged:
            staged_team = StagedTeam(
                handoff, limiter, reclaim_coder_tokens=reclaim_coder_tokens, delivery=delivery,
                dispatch_contract=dispatch, native_budget=native_budget,
            )
            staged_team.bind(stack)
            if dispatch:
                dispatch.protect(stack)
        if delivery is not None:
            stack.enter_context(patch.dict(STATELESS_TOOL_FACTORIES, submit=lambda: VerifiedSubmit(delivery)))

        try:
            with (
                provider_context(limiter, transport, native_budget=native_budget),
                patch.dict(
                    SCHEDULER_TOOL_FACTORIES,
                    message_agent=lambda scheduler: TeamMessage(scheduler, handoff, delivery, dispatch),
                    **({"dispatch_task": dispatch.tool} if dispatch else {}),
                ),
            ):
                result = await OpenCollab(
                    args.workspace, model=MODEL, provider="openai", api_key=key, base_url=ENDPOINT,
                    environment_providers={"docker-session": lambda **options: SeatPool(seats, **options)},
                    config={
                        "thinking": False, "thinking_params": {"thinking": {"type": THINKING}},
                        "temperature": 0.2, "max_output_tokens": limiter.max_output_tokens,
                        **({"top_p": 1.0} if native_budget else {}),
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
        if not native_budget and limiter.denied and (
            limiter.sent >= limiter.max_requests or limiter.denial_reason == "shared team output allowance reached"
        ):
            framework["transport_reported_reason"] = framework["reason"]
            framework["status"] = "stopped"
            framework["reason"] = limiter.denial_reason
        capture_errors = {}
        for role, seat in seats.items():
            path = raw_path if role == "integrator" else generation / f"{role}-candidate.patch"
            try:
                if recovery:
                    raw = await archive_candidate(seat, path)
                    if role != "integrator":
                        await admission.prepare(role, raw, "final_coder_collection")
                else:
                    path.write_text(await export_candidate(seat), encoding="utf-8")
            except (RuntimeError, OSError, ValueError) as exc:
                capture_errors[role] = str(exc)[:500]
        integrator = seats["integrator"]
        head = _complete(await integrator.exec_cmd("git rev-parse HEAD"), "read Integrator HEAD").strip()
        status = _complete(await integrator.exec_cmd("git status --porcelain"), "read Integrator status")
    generation_elapsed_seconds = round(time.monotonic() - started, 3)
    exact, diagnostic = [], []
    recovery_result = None
    if recovery:
        recovery_result = await select_recovery_for_evaluation(
            delivery, staged_team, raw_path, capture_errors, features, args, transport,
        )
        exact = recovery_result.pop("evaluations")
    elif transport is None and raw_path.is_file() and raw_path.stat().st_size:
        exact, diagnostic = evaluate_candidate(args.image, args.run_dir, raw_path, features)
    record = {
        "schema_version": 1, "run_id": run_id, "task": args.task, "features": list(features),
        **({"intervention_policy": "selective-v2"} if selective else {}),
        **({"coder_submit_cap": None, "native_submit_budget": True} if native_submit_budget else {}),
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
        **({"verified_delivery": delivery.record(
            head, not status.strip(), generation / "accepted-final.patch" if recovery else raw_path,
        )} if delivery is not None else {}),
        **({"validation_and_recovery": recovery_result} if recovery else {}),
        "containers": {role: hashlib.sha256(cid.encode()).hexdigest() for role, cid in registered.items()},
        "capture_errors": capture_errors,
        "evaluations": [{k: r[k] for k in ("feature", "tests_started", "passed")} for r in exact],
        "diagnostic_evaluations": [{k: r[k] for k in ("feature", "tests_started", "passed")} for r in diagnostic],
    }
    if native_budget:
        usage_log = generation / "api-usage.jsonl"
        usage_lines = usage_log.read_text(encoding="utf-8").splitlines() if usage_log.exists() else []
        record.update({
            "budget_backend": "opencollab_native", "max_steps_per_seat": limiter.max_requests,
            "max_requests": None, "max_cost_cny": None, "max_total_output_tokens": None,
            "conservative_cost_cny": None, "requests": len(usage_lines), "requests_denied": None,
            "requests_by_phase": None, "phase_limits": None,
        })
    (args.run_dir / "result.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record


def main() -> int:
    args = parse_args()
    limiter = request_limit(args)
    native_budget = args.native_budget or args.dispatch_contract or args.handoff_recovery
    if not native_budget and (
        limiter.output_ceiling < limiter.max_output_tokens or limiter.conservative_cost_cny > limiter.max_cost_cny
    ):
        raise RuntimeError("configured token and request limits exceed the CNY cap")
    if not args.execute:
        image_id(args.image)
        print(json.dumps({
            "task": args.task, "features": TASK_FEATURES[args.task], "roles": ROLES, "api_calls_made": 0,
            "max_requests": None if native_budget else limiter.max_requests,
            "max_steps_per_seat": limiter.max_requests if native_budget else None,
            "phase_limits": limiter.phase_limits if args.staged and not native_budget else None,
            "max_total_tokens": limiter.max_total_tokens, "max_output_tokens_per_request": limiter.max_output_tokens,
            "max_cost_cny": None if native_budget else limiter.max_cost_cny,
            "timeout_seconds": limiter.timeout_seconds,
            "role_token_limits": role_token_limits(args.integrator_tokens, limiter.max_total_tokens) or None,
            "reclaim_coder_tokens": args.reclaim_coder_tokens and not native_budget,
            "host_dispatch": args.generous,
            "verified_delivery": args.verified_delivery,
            "handoff_recovery": args.handoff_recovery,
            "selective_guard": args.selective_guard,
            "native_submit_budget": args.native_submit_budget,
            "coder_submit_cap": (2 if args.handoff_guard_contract and not args.dispatch_only
                                 and not args.native_submit_budget else None),
            "worst_case_cost_cny": None if native_budget else limiter.conservative_cost_cny,
            "budget_backend": "opencollab_native" if native_budget else "legacy_project_transport",
        }, indent=2))
        return 0
    print(json.dumps(asyncio.run(run_team(args, load_api_key(args.env_file))), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
