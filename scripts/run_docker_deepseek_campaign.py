#!/usr/bin/env python3
"""Run the frozen five-pair Docker comparison with independent worker processes."""

from __future__ import annotations

import argparse
import asyncio
import fcntl
import hashlib
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from statistics import mean, stdev

from probe_deepseek_endpoint import load_api_key
from run_docker_deepseek_pilot import (
    BASE_COMMIT,
    COOPERBENCH_ROOT,
    DEFAULT_ENV_FILE,
    DEFAULT_IMAGE,
    DEFAULT_WORKSPACE,
    LAB_ROOT,
    MODEL,
    OPEN_COLLAB_ROOT,
    PEAK_INPUT_PRICE_CNY_PER_MILLION,
    PEAK_OUTPUT_PRICE_CNY_PER_MILLION,
    TASK_FEATURES,
    THINKING,
    _git,
    image_id,
    render_prompt,
    run_pilot,
)
from run_docker_deepseek_team import GENEROUS_INTEGRATOR_TOKENS, TEAM_CONFIG, RequestLimit, role_token_limits, run_team

ROOT = LAB_ROOT / "results" / "docker-deepseek-campaign-v1"
ARMS = ("single", "team")
REPEATS = 3
PAIRS_IN_PARALLEL = 2
RUN_COST_CNY = 4.0
CAMPAIGN_COST_CNY = 25.0
PEAK_CACHE_HIT_PRICE = 0.04


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data) -> None:
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    pending.replace(path)


def slots() -> list[list[str]]:
    pairs = []
    for repeat in range(1, REPEATS + 1):
        for task in TASK_FEATURES:
            order = ARMS if len(pairs) % 2 == 0 else ARMS[::-1]
            pairs.append([f"{task}-{arm}-r{repeat}" for arm in order])
    return pairs


def limits(arm: str) -> RequestLimit:
    return RequestLimit(staged=arm == "team", generous=True, max_cost_cny=RUN_COST_CNY)


def plan(args: argparse.Namespace, pairs: list[list[str]]) -> dict:
    task_file = LAB_ROOT / "experiments" / "tasks.json"
    task_config = read_json(task_file)
    benchmark_commit = _git(COOPERBENCH_ROOT, "rev-parse", "HEAD").strip()
    workspace_commit = _git(args.workspace, "rev-parse", "HEAD").strip()
    if benchmark_commit != task_config["benchmark_commit"] or workspace_commit != BASE_COMMIT:
        raise RuntimeError("source or benchmark checkout differs from the pinned commit")
    limiter = limits("team")
    if limiter.output_ceiling < limiter.max_output_tokens or limiter.conservative_cost_cny > RUN_COST_CNY:
        raise RuntimeError("campaign model limits exceed the per-run cost allowance")
    inputs = [
        Path(__file__), TEAM_CONFIG, task_file, LAB_ROOT / "prompts" / "task_template.md",
        LAB_ROOT / "scripts" / "run_docker_deepseek_pilot.py",
        LAB_ROOT / "scripts" / "run_docker_deepseek_team.py",
        LAB_ROOT / "scripts" / "delivery_protocol.py",
    ]
    return {
        "schema_version": 1, "pairs": pairs, "repeats": REPEATS, "tasks": task_config["tasks"],
        "model": MODEL, "thinking": THINKING, "temperature": 0.2, "context_window": 1_000_000,
        "timeout_seconds": limiter.timeout_seconds, "max_requests": limiter.max_requests,
        "max_total_tokens": limiter.max_total_tokens, "max_output_tokens_per_request": limiter.max_output_tokens,
        "max_total_output_tokens": limiter.output_ceiling, "team_phase_limits": limiter.phase_limits,
        "team_initial_role_token_limits": role_token_limits(GENEROUS_INTEGRATOR_TOKENS, limiter.max_total_tokens),
        "run_cost_cny": RUN_COST_CNY, "campaign_cost_cny": args.campaign_cost_cny,
        "max_concurrent_runs": PAIRS_IN_PARALLEL * len(ARMS),
        "base_commit": BASE_COMMIT, "benchmark_commit": benchmark_commit, "image_id": image_id(args.image),
        "framework_commit": _git(OPEN_COLLAB_ROOT, "rev-parse", "HEAD").strip(),
        "framework_diff_sha256": hashlib.sha256(
            _git(OPEN_COLLAB_ROOT, "diff", "HEAD", "--", "opencollab", "pyproject.toml", "uv.lock").encode(),
        ).hexdigest(),
        "input_sha256": {str(p.relative_to(LAB_ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},
        "primary_success": "completed with clean nonempty committed delivery and both official feature tests passed",
    }


async def run_worker(args: argparse.Namespace) -> None:
    task, arm, repeat = args.worker.rsplit("-", 2)
    args.task, args.repeat = task, int(repeat[1:])
    args.run_dir = args.root / args.worker
    launcher = limits(arm)
    key = load_api_key(args.env_file)
    if arm == "single":
        prompt_dir = args.root / "prompts"
        prompt_dir.mkdir(exist_ok=True)
        args.prompt = prompt_dir / f"{args.worker}.md"
        render_prompt(args.prompt, TASK_FEATURES[task])
        with launcher.bind_client():
            await run_pilot(
                args, key, max_requests=launcher.max_requests, max_total_tokens=launcher.max_total_tokens,
                max_output_tokens=launcher.max_output_tokens, max_cost_cny=RUN_COST_CNY,
                timeout_seconds=launcher.timeout_seconds, preserve_existing_tests=True,
            )
    else:
        args.generous = True
        await run_team(args, key, limiter=launcher)
    write_json(args.run_dir / "transport.json", {"sent": launcher.sent, "denied": launcher.denied})


def measure_usage(run: Path) -> tuple[int | None, float | None]:
    marker = run / "transport.json"
    if not marker.is_file():
        return None, None
    requests = read_json(marker)["sent"]
    path = run / "generation" / "api-usage.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()] if path.is_file() else []
    if len(rows) != requests:
        return requests, None
    amount = 0.0
    for row in rows:
        usage = row.get("usage") or {}
        fields = [usage.get(name) for name in ("input_tokens", "cached_input_tokens", "output_tokens")]
        valid_numbers = all(type(n) is int and n >= 0 for n in fields)
        if row.get("status") != "success" or usage.get("estimated") or not valid_numbers:
            return requests, None
        inputs, cached, outputs = fields
        if cached > inputs:
            return requests, None
        amount += (
            (inputs - cached) * PEAK_INPUT_PRICE_CNY_PER_MILLION
            + cached * PEAK_CACHE_HIT_PRICE + outputs * PEAK_OUTPUT_PRICE_CNY_PER_MILLION
        ) / 1_000_000
    return requests, round(amount, 9)


def summarize_run(root: Path, slot: str) -> dict | None:
    run = root / slot
    path = run / "result.json"
    worker_status = root / "workers" / f"{slot}.json"
    task, arm, repeat = slot.rsplit("-", 2)
    row: dict = {"slot": slot, "task": task, "arm": arm, "repeat": int(repeat[1:])}
    if not path.is_file():
        if not worker_status.is_file():
            return None
        status = read_json(worker_status)
        if status["status"] == "started":
            return None
        return {**row, "worker_error": status, "budget_charge_cny": RUN_COST_CNY,
                "both_features_passed": False, "end_to_end_success": False}
    record = read_json(path)
    framework = record.get("framework") or {}
    exact = {item["feature"]: item for item in record["evaluations"]}
    raw = run / "generation" / "raw-candidate.patch"
    nonempty = raw.is_file() and raw.stat().st_size > 0
    if arm == "single":
        delivered = bool(record["delivery"]) and not record["delivery_failure"] and nonempty
    else:
        delivered = record["working_tree_clean"] and record["head_commit"] != BASE_COMMIT and nonempty
    features = {feature: exact.get(feature, {}).get("passed") for feature in TASK_FEATURES[task]}
    passed = all(outcome is True for outcome in features.values())
    requests, cost = measure_usage(run)
    return {
        **row, "framework_status": framework.get("status"), "reason": framework.get("reason"),
        "delivery_valid": delivered, "features": features, "both_features_passed": passed,
        "end_to_end_success": delivered and passed and framework.get("status") == "completed",
        "requests": requests, "tokens": framework.get("tokens"), "seconds": record["generation_elapsed_seconds"],
        "seconds_with_evaluation": record["elapsed_seconds"],
        "peak_estimated_cost_cny": cost, "budget_charge_cny": RUN_COST_CNY if cost is None else cost,
    }


def summarize(root: Path, pairs: list[list[str]]) -> dict:
    rows = [row for pair in pairs for slot in pair if (row := summarize_run(root, slot)) is not None]
    by_arm = {}
    for arm in ARMS:
        runs = [row for row in rows if row["arm"] == arm]
        metrics = {}
        for field in ("requests", "tokens", "seconds"):
            values = [row[field] for row in runs if row.get(field) is not None]
            if values:
                metrics[field] = {
                    "n": len(values), "mean": mean(values), "sd": stdev(values) if len(values) > 1 else None,
                    "min": min(values), "max": max(values),
                }
        by_arm[arm] = {
            "runs": len(runs), "both_features_passed": sum(row["both_features_passed"] for row in runs),
            "end_to_end_success": sum(row["end_to_end_success"] for row in runs), **metrics,
        }
    return {"attempted": len(rows), "planned": sum(map(len, pairs)), "arms": by_arm, "runs": rows,
            "budget_charged_cny": round(sum(row["budget_charge_cny"] for row in rows), 9)}


def invoke_worker(args: argparse.Namespace, slot: str) -> None:
    workers = args.root / "workers"
    marker = workers / f"{slot}.json"
    write_json(marker, {"status": "started"})
    cmd = [sys.executable, str(Path(__file__).resolve()), "--execute", "--worker", slot,
           "--root", str(args.root), "--image", args.image, "--workspace", str(args.workspace),
           "--env-file", str(args.env_file)]
    with (workers / f"{slot}.log").open("x", encoding="utf-8") as log:
        try:
            completed = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, check=False, timeout=4_020)
            write_json(marker, {"status": "exited", "exit_code": completed.returncode})
        except subprocess.TimeoutExpired:
            write_json(marker, {"status": "worker_timeout"})


def run_campaign(args: argparse.Namespace, pairs: list[list[str]], manifest: dict) -> None:
    args.root.mkdir(parents=True, exist_ok=True)
    (args.root / "workers").mkdir(exist_ok=True)
    with (args.root / "campaign.lock").open("a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        path = args.root / "plan.json"
        if path.exists() and read_json(path) != manifest:
            raise RuntimeError("campaign inputs changed since the first launch")
        if not path.exists():
            write_json(path, manifest)
        for marker in (args.root / "workers").glob("*-r*.json"):
            if read_json(marker)["status"] == "started":
                write_json(marker, {"status": "interrupted_before_worker_exit"})
        pending = [[slot for slot in pair if summarize_run(args.root, slot) is None] for pair in pairs]
        pending = [pair for pair in pending if pair]
        state = summarize(args.root, pairs)
        with ThreadPoolExecutor(max_workers=PAIRS_IN_PARALLEL * len(ARMS)) as pool:
            while pending:
                batch = []
                for pair in pending[:PAIRS_IN_PARALLEL]:
                    reserved = (len(batch) + len(pair)) * RUN_COST_CNY
                    if state["budget_charged_cny"] + reserved > args.campaign_cost_cny:
                        break
                    batch.extend(pair)
                if not batch:
                    state["stop_reason"] = "campaign budget reservation limit"
                    break
                futures = {pool.submit(invoke_worker, args, slot): slot for slot in batch}
                for future in as_completed(futures):
                    future.result()
                    slot = futures[future]
                    print(json.dumps(summarize_run(args.root, slot), ensure_ascii=False), flush=True)
                    write_json(args.root / "summary.json", summarize(args.root, pairs))
                pending = [[slot for slot in pair if slot not in batch] for pair in pending]
                pending = [pair for pair in pending if pair]
                state = summarize(args.root, pairs)
        write_json(args.root / "summary.json", state)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--image", default=DEFAULT_IMAGE)
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE)
    parser.add_argument("--campaign-cost-cny", type=float, default=CAMPAIGN_COST_CNY)
    parser.add_argument("--execute", action="store_true")
    pairs = slots()
    parser.add_argument("--worker", choices=[slot for pair in pairs for slot in pair], help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not 2 * RUN_COST_CNY <= args.campaign_cost_cny < float("inf"):
        parser.error("the campaign allowance must be finite and reserve at least one complete pair")
    if args.worker:
        if not args.execute:
            parser.error("worker execution requires --execute")
        asyncio.run(run_worker(args))
    elif args.execute:
        run_campaign(args, pairs, plan(args, pairs))
    else:
        print(json.dumps(plan(args, pairs), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
