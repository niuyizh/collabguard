"""Summarize one frozen campaign without changing any run artifacts."""

from collections import Counter
from decimal import Decimal
import re
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parent


def read(path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []


def summarize(arm):
    path = ROOT / arm
    generation = path / "generation"
    result = read(path / "result.json", {})
    usage = lines(generation / "api-usage.jsonl")
    trace = lines(generation / "artifacts" / "trajectory.jsonl")
    dispatch = read(generation / "dispatch-events.json", [])
    guard = generation / "handoff-admission"
    recovery = read(guard / "recovery.json", [])
    guard_checks = read(guard / "events.json", [])
    usage_facts = [event["usage"] for event in usage if event["status"] == "success"]
    for item in usage_facts:
        if item["estimated"]:
            raise RuntimeError(f"{arm} includes estimated metrics, inspect its ledger")
    total_cny = sum((
        Decimal(item.get("cached_input_tokens") or 0) * Decimal("0.02")
        + Decimal(item["input_tokens"] - (item.get("cached_input_tokens") or 0))
        + Decimal(item["output_tokens"]) * 4
    ) / Decimal(1_000_000) for item in usage_facts)
    published = [e for e in dispatch if e["route"] == "publish" and e["enqueued"]]
    rejected = [e for e in dispatch if e["status"] == "fail" and not e["enqueued"]]
    revisions = {}
    for role in {event["role"] for event in published}:
        role_proposals = [e for e in dispatch if e["route"] == "proposal" and e["proposal"].get("to_role") == role]
        if role_proposals and role_proposals[-1]["status"] != "fail":
            revisions[role] = [
                [finding["code"] for finding in e.get("findings", []) if finding["verdict"] == "fail"]
                for e in role_proposals[:-1] if e["status"] == "fail"
            ]
    unique_cleanups = {}
    for event in recovery:
        if event["removed_paths"]:
            key = (event["role"], event["original_sha256"], event["sha256"])
            if key not in unique_cleanups:
                unique_cleanups[key] = {**event, "routes": []}
            unique_cleanups[key]["routes"].append(event["route"])
    corrected = {}
    previous_rejection = {}
    for event in recovery:
        role = event["role"]
        explicit = event["route"] in {"submit", "explicit_handoff", "final_submit"}
        if event["status"] != "pass":
            if explicit:
                previous_rejection[role] = event
        elif role in previous_rejection:
            prior = previous_rejection.pop(role)
            if event["original_sha256"] != prior["original_sha256"]:
                corrected.setdefault(role, []).append({"before": prior, "after": event})
    term = [{
        "line": line, "step": event["step"], "role": event["role"], **event["payload"],
    } for line, event in enumerate(trace, 1) if event["type"] == "session_terminal"]
    requests_by_role = Counter(e["role"] for e in trace if e["type"] == "llm_call_started")
    coder_first = {
        role: next((e["step"] for e in trace if e["type"] == "llm_call_started" and e["role"] == role), None)
        for role in ("coder_a", "coder_b")
    }
    dispatch_messages = {
        e["payload"]["to_role"]: e["step"] for e in trace
        if e["type"] == "message_sent" and e["payload"].get("summary") == "Host-validated task dispatch"
    }
    feedback_errors = [
        {"step": e["step"], "role": e["role"], "tool": e["payload"]["tool"]}
        for e in trace if e["type"] == "tool_exec" and "object is not a mapping" in str(e["payload"].get("result"))
    ]
    abstention_feedback = [
        {"step": e["step"], "role": e["role"], "tool": e["payload"]["tool"], "result": e["payload"].get("result")}
        for e in trace if e["type"] == "tool_exec"
        and e["payload"]["tool"] in {"submit", "message_agent"}
        and "focused_tests_unavailable" in str(e["payload"].get("result"))
    ]
    evidence = [{
        "line": line, "step": e["step"], "role": e["role"], "type": e["type"], "detail": e["payload"],
    } for line, e in enumerate(trace, 1) if (
        e["type"] == "tool_exec" and e["payload"]["tool"] in {"dispatch_task", "submit", "message_agent"}
    ) or e["type"] in {"loop_blocked", "message_sent"}]
    exact = result.get("evaluations", [])
    full_evaluations = []
    for entry in exact:
        full = read(path / f"evaluation-feature{entry['feature']}.json", {})
        detail = [line for line in (full.get("stdout", "") + "\n" + full.get("stderr", "")).splitlines()
                  if line.startswith(("FAILED ", "ERROR ", "error:")) or " passed" in line and " in " in line]
        output = full.get("stdout", "") + "\n" + full.get("stderr", "")
        totals = {key: int(value) for value, key in re.findall(r"(\d+) (passed|failed|errors?|skipped)\b", output)}
        full_evaluations.append({**entry, "detail": detail, "pytest_counts": totals,
                                 "collection_error": "Interrupted:" in output and "during collection" in output})
    verified = result.get("verified_delivery", {})
    return {
        "arm": arm, "framework": result.get("framework"), "effective_role_budgets": result.get("role_token_limits"),
        "elapsed_seconds": result.get("elapsed_seconds"), "generation_elapsed_seconds": result.get("generation_elapsed_seconds"),
        "official_features": full_evaluations,
        "official_both": len(exact) == 2 and all(e["passed"] is True for e in exact),
        "accepted": verified.get("final_capture_matches_verification", False), "verified_delivery": verified,
        "recovery_delivery": result.get("validation_and_recovery"), "stage_errors": result.get("stage_errors"),
        "inventory": result.get("candidate_inventory"), "capture_errors": result.get("capture_errors"),
        "requests": dict(Counter(event["status"] for event in usage)), "api_tokens": {
            key: sum((entry.get(key) or 0) for entry in usage_facts) for key in (
                "input_tokens", "output_tokens", "total_tokens", "cached_input_tokens", "uncached_input_tokens"
            )
        },
        "measured_usage_cost_usd": round(sum(e["cost_usd"] or 0 for e in usage_facts), 9),
        "measured_usage_cost_cny_at_offpeak_rate": float(total_cny),
        "missing_successful_call_pricing": sum(e["cost_usd"] is None for e in usage_facts),
        "tools": dict(Counter(e["payload"]["tool"] for e in trace if e["type"] == "tool_exec")),
        "tool_calls_by_role": dict(Counter(e["role"] for e in trace if e["type"] == "tool_exec")),
        "model_requests_by_role": dict(requests_by_role),
        "dispatch_batch_audit": [e for e in dispatch if e["route"] == "batch"],
        "dispatch_message_steps": dispatch_messages, "coder_first_model_step": coder_first,
        "feedback_format_errors": feedback_errors, "abstention_feedback": abstention_feedback,
        "role_terminal_events": term, "dispatch_rejections": rejected, "dispatch_published": published,
        "dispatch_rejected_then_revised": {role: reasons for role, reasons in revisions.items() if reasons},
        "guard_verifications": [{"route": e["route"], "role": e["identity"]["role"], "status": e["status"],
                                 "sha256": e["identity"]["candidate_sha256"], "findings": e["findings"],
                                 "cached": e["cached"], "key": e["verification_key"]} for e in guard_checks],
        "automatic_cleanup_candidates": list(unique_cleanups.values()), "artifact_routes": recovery,
        "autonomous_resubmissions_to_pass": corrected,
        "coordination_evidence": evidence,
    }


def main():
    campaign = read(ROOT / "campaign.json", {})
    arms = [{
        **summarize(run["arm"]), "task": run["task"], "group": run["group"],
        "planned_features": run["features"], "result_exists": run["result_exists"], "runner_exit_code": run["exit_code"],
    } for run in campaign.get("runs", []) if run.get("finished_utc")]
    totals = {}
    for group in ("baseline", "combined"):
        rows = [row for row in arms if row["group"] == group]
        totals[group] = {
            "runs": len(rows), "double_feature_pass": sum(row["official_both"] for row in rows),
            "feature_pass": sum(f["passed"] is True for row in rows for f in row["official_features"]),
            "features_planned": sum(len(row["planned_features"]) for row in rows),
            "accepted": sum(row["accepted"] for row in rows),
            "official_and_accepted": sum(row["accepted"] and row["official_both"] for row in rows),
            "requests": sum(sum(row["requests"].values()) for row in rows),
            "tokens": sum(row["api_tokens"]["total_tokens"] for row in rows),
            "cny": round(sum(row["measured_usage_cost_cny_at_offpeak_rate"] for row in rows), 8),
            "tool_calls": sum(sum(row["tools"].values()) for row in rows),
            "seconds": round(sum(row["elapsed_seconds"] or 0 for row in rows), 3),
            "dispatch_rejections": sum(len(row["dispatch_rejections"]) for row in rows),
            "dispatch_revisions": sum(len(row["dispatch_rejected_then_revised"]) for row in rows),
            "cleanups": sum(len(row["automatic_cleanup_candidates"]) for row in rows),
            "autonomous_resubmissions": sum(sum(map(len, row["autonomous_resubmissions_to_pass"].values()))
                                            for row in rows),
            "degraded_coder_deliveries": sum(len((row["recovery_delivery"] or {}).get("unverified_coder_recovery", {}))
                                              for row in rows),
        }
    data = {"campaign_complete": "finished_utc" in campaign, "totals": totals, "arms": arms}
    (ROOT / "analysis.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for row in arms:
        print(row["arm"], row["framework"], [(e["feature"], e["passed"]) for e in row["official_features"]],
              "accepted", row["accepted"], "api", row["requests"], "tokens", row["api_tokens"]["total_tokens"],
              "usd", row["measured_usage_cost_usd"], "tools", sum(row["tools"].values()),
              "seconds", row["elapsed_seconds"], "dispatch rejects", len(row["dispatch_rejections"]),
              "cleanups", len(row["automatic_cleanup_candidates"]))
        print(" ", row["model_requests_by_role"], "dispatch", row["dispatch_message_steps"],
              "coder first", row["coder_first_model_step"], "feedback errors", len(row["feedback_format_errors"]))


if __name__ == "__main__":
    main()
