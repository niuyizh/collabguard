#!/usr/bin/env python3
"""Build the public run-level experiment index from archived result files."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import re
from typing import Any


GROUP_META = {
    "initial-single-vs-team": ("matched_main", "configs/team.docker.direct.yaml"),
    "native-baseline-combined": ("screening", "results/online/native-baseline-combined/campaign.json"),
    "five-task-selective-guard-v2": ("screening", "results/online/five-task-selective-guard-v2/campaign.json"),
    "five-task-selective-guard-v2-r2": ("matched_repeated", "results/online/five-task-selective-guard-v2-r2/campaign.json"),
    "five-task-selective-guard-v2-r3": ("matched_repeated", "results/online/five-task-selective-guard-v2-r3/campaign.json"),
    "hash-regex-native-ablation-v1": ("mechanism_ablation", "experiments/inventory.csv"),
    "hash-regex-native-ablation-rerun-v1": ("mechanism_ablation", "experiments/inventory.csv"),
    "evidence-aware-exp2-paid-pilot": ("short_intervention", "experiments/inventory.csv"),
    "exp3-verified-handoff-pair": ("short_intervention", "experiments/inventory.csv"),
}

FIELDS = [
    "experiment_group",
    "comparison_class",
    "repeat_round",
    "task_id",
    "run_id",
    "method",
    "model",
    "thinking",
    "budget_tokens",
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "requests",
    "duration_seconds",
    "official_feature_results",
    "official_features_passed",
    "official_features_total",
    "official_both_passed",
    "accepted_delivery",
    "end_to_end_success",
    "delivery_status",
    "framework_status",
    "failure_reason",
    "trace_path",
    "result_path",
    "config_path",
    "base_commit",
    "image_id",
    "notes",
]


MAIN_REPEAT_ROUNDS = {
    "five-task-selective-guard-v2": 1,
    "five-task-selective-guard-v2-r2": 2,
    "five-task-selective-guard-v2-r3": 3,
}


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def usage_for_result(result_path: Path) -> dict[str, int | float | None]:
    candidates = [
        result_path.parent / "generation" / "api-usage.jsonl",
        result_path.parent / "api-usage.jsonl",
    ]
    if result_path.parent.name == "generation":
        candidates.insert(0, result_path.parent / "api-usage.jsonl")
    path = next((item for item in candidates if item.exists()), None)
    if path is None:
        return {"input": None, "output": None, "total": None, "requests": None}
    input_tokens = output_tokens = total_tokens = requests = 0
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        record = json.loads(raw)
        usage = record.get("usage") or {}
        if record.get("status") == "success":
            requests += 1
        input_tokens += int(usage.get("input_tokens") or 0)
        output_tokens += int(usage.get("output_tokens") or 0)
        total_tokens += int(usage.get("total_tokens") or 0)
    return {
        "input": input_tokens,
        "output": output_tokens,
        "total": total_tokens,
        "requests": requests,
    }


def feature_summary(evaluations: Any) -> tuple[dict[str, bool | None], int, int, bool | None]:
    if not evaluations:
        return {}, 0, 0, None
    if isinstance(evaluations, dict):
        pairs = [(str(key), value.get("passed")) for key, value in evaluations.items()]
    else:
        pairs = [(str(value.get("feature")), value.get("passed")) for value in evaluations]
    results = {key: passed if isinstance(passed, bool) else None for key, passed in pairs}
    known = [value for value in results.values() if isinstance(value, bool)]
    return results, sum(value is True for value in known), len(results), all(known) if known and len(known) == len(results) else None


def trace_for(result_path: Path, root: Path) -> str:
    candidates = [
        result_path.parent / "generation" / "artifacts" / "trajectory.jsonl",
        result_path.parent / "artifacts" / "trajectory.jsonl",
    ]
    if result_path.parent.name == "generation":
        candidates.insert(0, result_path.parent / "artifacts" / "trajectory.jsonl")
    path = next((item for item in candidates if item.exists()), None)
    return path.relative_to(root).as_posix() if path else ""


def delivery_status(data: dict[str, Any]) -> str:
    if data.get("delivery"):
        return "valid"
    verified = data.get("verified_delivery") or {}
    if verified.get("accepted_artifact"):
        return "accepted"
    inventory = data.get("candidate_inventory") or {}
    if inventory:
        return "unverified_progress"
    if data.get("explicit_commit_delivered") is True:
        return "delivered"
    if data.get("inventory_delivery"):
        return str(data["inventory_delivery"])
    return "missing"


def repeat_round(group: str, result_path: Path) -> int | str:
    """Return an explicit repeat number only where the archive defines one."""
    if group in MAIN_REPEAT_ROUNDS:
        return MAIN_REPEAT_ROUNDS[group]
    if group == "initial-single-vs-team":
        match = re.search(r"-r([1-9][0-9]*)(?:-|$)", result_path.parent.name)
        return int(match.group(1)) if match else ""
    return ""


def generic_rows(root: Path) -> list[dict[str, Any]]:
    online = root / "results" / "online"
    rows: list[dict[str, Any]] = []
    initial_summary = {
        item["slot"]: item
        for item in read_json(online / "initial-single-vs-team" / "summary.json").get("runs", [])
    }
    main_acceptance: dict[tuple[str, str], bool] = {}
    for group in MAIN_REPEAT_ROUNDS:
        for item in read_json(online / group / "summary.json").get("arms", []):
            main_acceptance[(group, item["arm"])] = bool(item.get("accepted"))
    for path in sorted(online.rglob("result.json")):
        rel = path.relative_to(online)
        group = rel.parts[0]
        if "evaluation" in rel.parts:
            continue
        data = read_json(path)
        comparison_class, config_path = GROUP_META[group]
        usage = usage_for_result(path)
        framework = data.get("framework") or {}
        evaluations = data.get("evaluations")
        features, passed, total, both = feature_summary(evaluations)
        task = data.get("task") or ("hash-regex" if "hash-regex" in group or group.startswith("exp3") or group.startswith("evidence") else "")
        if group in {"initial-single-vs-team"}:
            method = "single" if "-single-" in path.parent.name else "team"
        elif group == "native-baseline-combined" or group.startswith("five-task-selective-guard-v2"):
            method = path.parent.name
        else:
            method = path.parent.name
        role_limits = data.get("role_token_limits")
        budget = data.get("max_total_tokens") or (data.get("limits") or {}).get("max_total_tokens")
        if budget is None and role_limits:
            budget = sum(int(value) for value in role_limits.values())
        total_tokens = usage["total"] or framework.get("tokens") or (data.get("usage") or {}).get("total_tokens")
        # Campaign summaries count successful model responses. Keep that metric
        # consistent even when a failed API attempt is also recorded by the host.
        requests = usage["requests"] if usage["requests"] is not None else (
            data.get("requests") or (data.get("usage") or {}).get("api_attempts")
        )
        status = framework.get("status") or data.get("inventory_status") or ""
        reason = framework.get("reason") or data.get("run_error") or data.get("stop_reason") or ""
        initial_item = initial_summary.get(path.parent.name) if group == "initial-single-vs-team" else None
        raw_delivery = delivery_status(data)
        arm_key = f"{task}/{method}"
        if initial_item is not None:
            accepted_delivery: bool | str = bool(initial_item.get("delivery_valid"))
        elif (group, arm_key) in main_acceptance:
            accepted_delivery = main_acceptance[(group, arm_key)]
        elif comparison_class == "short_intervention":
            accepted_delivery = ""
        else:
            accepted_delivery = raw_delivery in {"accepted", "valid", "delivered"}
        reported_delivery = "accepted" if accepted_delivery else raw_delivery
        end_to_end = bool(both and accepted_delivery) if isinstance(both, bool) else ""
        row = {
            "experiment_group": group,
            "comparison_class": comparison_class,
            "repeat_round": repeat_round(group, path),
            "task_id": task,
            "run_id": data.get("run_id") or path.parent.name,
            "method": method,
            "model": data.get("model") or "deepseek-flash",
            "thinking": data.get("thinking"),
            "budget_tokens": budget,
            "input_tokens": usage["input"],
            "output_tokens": usage["output"],
            "total_tokens": total_tokens,
            "requests": requests,
            "duration_seconds": data.get("elapsed_seconds"),
            "official_feature_results": json.dumps(features, sort_keys=True),
            "official_features_passed": passed if total else "",
            "official_features_total": total if total else "",
            "official_both_passed": both,
            "accepted_delivery": accepted_delivery,
            "end_to_end_success": end_to_end,
            "delivery_status": reported_delivery,
            "framework_status": status,
            "failure_reason": reason,
            "trace_path": trace_for(path, root),
            "result_path": path.relative_to(root).as_posix(),
            "config_path": config_path,
            "base_commit": data.get("base_commit") or "",
            "image_id": data.get("image_id") or "",
            "notes": "Official fields are blank for short intervention runs." if comparison_class == "short_intervention" else "",
        }
        rows.append(row)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    root = args.root.resolve()
    rows = generic_rows(root)
    rows.sort(key=lambda row: (row["experiment_group"], str(row["task_id"]), str(row["method"]), str(row["run_id"])))
    run_ids = [str(row["run_id"]) for row in rows]
    duplicates = sorted({run_id for run_id in run_ids if run_ids.count(run_id) > 1})
    if duplicates:
        raise ValueError(f"duplicate run_id values: {duplicates}")
    for row in rows:
        if not (root / str(row["result_path"])).is_file():
            raise FileNotFoundError(row["result_path"])
        if row["trace_path"] and not (root / str(row["trace_path"])).is_file():
            raise FileNotFoundError(row["trace_path"])
    out_dir = root / "experiments"
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "results.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    (out_dir / "results.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {len(rows)} online run records")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
