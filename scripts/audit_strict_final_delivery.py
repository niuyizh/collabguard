"""Replay archived Strict Team delivery snapshots with the frozen evaluator."""

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from run_docker_deepseek_pilot import BASE_COMMIT, LAB_ROOT, TASK_ROOT, evaluate_feature


RESULTS = LAB_ROOT / "results/docker-deepseek-v1"
PREFIX = "five-task-selective-guard-v2"
REPO = LAB_ROOT.parents[1]
STATS = re.compile(r"\b(\d+) (passed|failed|skipped|error[s]?|xfailed|xpassed|deselected)\b")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dump(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ref(path):
    return path.relative_to(LAB_ROOT).as_posix()


def cmd(*args, cwd=REPO, env=None):
    return subprocess.check_output([str(arg) for arg in args], cwd=cwd, env=env)


def nonzero_usage(rows, start=None, stop=None):
    events = [r for r in rows if r["type"] == "llm_call" and r.get("role") == "integrator"
              and (start is None or start < r["step"]) and (stop is None or r["step"] < stop)]
    usage = [e["payload"].get("usage") or {} for e in events]
    return {
        "requests": len(events),
        "tokens": sum(u["total_tokens"] for u in usage if u.get("total_tokens") is not None),
        "missing_usage": sum(u.get("total_tokens") is None for u in usage),
        "estimated_usage": sum(u.get("estimated") is True for u in usage),
        "llm_steps": [e["step"] for e in events],
    }


def collect(run, result, manifest, round_name):
    gen = run / "generation"
    trajectory = gen / "artifacts/trajectory.jsonl"
    event_file = gen / "handoff-admission/events.json"
    trace = [json.loads(line) for line in trajectory.read_text(encoding="utf-8").splitlines() if line]
    events = [e for e in read(event_file) if e["identity"]["role"] == "integrator"]
    submits = [r for r in trace if r["type"] == "tool_exec"
               and r.get("role") == "integrator" and r["payload"].get("tool") == "submit"]
    first_coder = min((r["step"] for r in trace if r["type"] == "llm_call_started"
                       and r.get("role") in ("coder_a", "coder_b")), default=None)
    early = [r for r in submits if first_coder is not None and r["step"] < first_coder]
    later = [r for r in submits if r not in early]
    final_events = [e for e in events if e["route"] == "final_submit"]
    attempts = [a for a in result["verified_delivery"]["attempts"] if "verification_key" in a]
    if not len(later) == len(final_events) == len(attempts):
        raise ValueError(f"Unresolved submit classification in {ref(run)}")
    for row in early:
        if str(row["payload"]["result"]).startswith("Submitted.") is False:
            raise ValueError(f"Unexpected dispatch yield at {ref(run)}:{row['step']}")
    run_id = f"{round_name}/{result['task']}"
    common = {
        "run": run_id, "round": round_name, "task": result["task"], "trajectory": ref(trajectory),
        "event_file": ref(event_file), "archived_result": ref(run / "result.json"),
        "features": result["features"], "base_commit": manifest["base_commit"], "image_id": manifest["image_id"],
    }
    candidates = []

    def candidate(key, digest, event, label, step=None, tool_id=None, feedback=None):
        path = gen / "handoff-admission" / key / "candidate.patch"
        identity = event["identity"]
        if not (sha(path) == digest == identity["candidate_sha256"]
                and event["verification_key"] == key and identity["validation_mode"] == "final"
                and identity["base_commit"] == manifest["base_commit"] == result["base_commit"] == BASE_COMMIT
                and identity["image_id"] == manifest["image_id"] == result["image_id"]):
            raise ValueError(f"Candidate identity mismatch {path}")
        return {
            **common, "label": label, "route": event["route"], "step": step, "tool_call_id": tool_id,
            "sha256": digest, "verification_key": key, "patch": ref(path),
            "public_status": event["status"], "public_findings": event["findings"],
            "public_feedback": feedback,
        }

    for number, (row, event, attempt) in enumerate(zip(later, final_events, attempts, strict=True), 1):
        message = row["payload"]["result"]
        if not isinstance(message, str) or not (
            message.endswith(attempt["sha256"]) if event["status"] == "pass" else message.startswith("Error: ")
        ):
            raise ValueError(f"Submit receipt mismatch at {ref(run)}:{row['step']}")
        if attempt["status"] != event["status"] or attempt["original_sha256"] != attempt["sha256"]:
            raise ValueError(f"Inspect status or original/recovered byte difference in {ref(run)}")
        item = candidate(attempt["verification_key"], attempt["sha256"], event, f"submit-{number}",
                         row["step"], row["payload"]["tool_call_id"], message)
        item["attempt_number"] = number
        item["attempt_kind"] = ("only" if len(later) == 1 else "first" if number == 1
                                else "last" if number == len(later) else "intermediate")
        item["interval_usage"] = nonzero_usage(trace, later[number - 2]["step"], row["step"]) if number > 1 else None
        candidates.append(item)

    recovery = result["validation_and_recovery"]
    terminal = recovery["evaluation_candidate"]
    if terminal is None:
        raise ValueError(f"Missing terminal evaluation artifact in {ref(run)}")
    event = next(e for e in events if e["route"] == "final_collection"
                 and e["verification_key"] == terminal["verification_key"])
    tail = candidate(terminal["verification_key"], terminal["sha256"], event, "terminal")
    if sha(gen / "evaluation-candidate.patch") != tail["sha256"]:
        raise ValueError(f"Terminal evaluation patch mismatch in {ref(run)}")
    tail["delivery_status"] = recovery["final_delivery_status"]
    candidates.append(tail)
    info = {**common, "dispatch_submit_steps": [r["step"] for r in early],
            "first_coder_request_step": first_coder, "final_submit_steps": [r["step"] for r in later],
            "terminal_delivery_status": recovery["final_delivery_status"], "outcome": result["framework"],
            "total_integrator_usage": nonzero_usage(trace),
            "feedback_window_usage": nonzero_usage(trace, later[0]["step"], later[-1]["step"])
            if len(later) > 1 else None}
    return info, candidates


def score(data):
    summary = next((line.strip() for line in reversed(data["stdout"].splitlines()) if STATS.search(line)), "")
    counts = {name.rstrip("s") if name == "errors" else name: int(n) for n, name in STATS.findall(summary)}
    collecting_error = "during collection" in summary or "ERROR collecting" in data["stdout"]
    executed = sum(counts.get(k, 0) for k in ("passed", "failed", "xpassed", "xfailed", "error"))
    measured = data["tests_started"] and not collecting_error and executed > 0
    status = ("pass" if data["passed"] is True else "collection_error" if collecting_error
              else "test_failure" if measured else "not_started" if not data["tests_started"] else "no_case_score")
    return {"suite_status": status, "suite_passed": data["passed"] is True,
            "tests_started": data["tests_started"], "exit_code": data["exit_code"],
            "cases_passed": counts.get("passed", 0) if measured else None,
            "cases_executed": executed if measured else None,
            "case_fraction": counts.get("passed", 0) / executed if measured else None, "pytest_summary": summary}


def tree(workspace, patch, index):
    env = {**os.environ, "GIT_INDEX_FILE": str(index)}
    cmd("git", "read-tree", BASE_COMMIT, cwd=workspace, env=env)
    raw = patch.read_bytes()
    if raw.strip():
        cmd("git", "apply", "--cached", "--binary", patch, cwd=workspace, env=env)
    return cmd("git", "write-tree", cwd=workspace, env=env).decode().strip()


def diffs(output, workspaces, infos, candidates):
    result = []
    with tempfile.TemporaryDirectory(prefix="strict-delivery-diff-") as directory:
        folder = Path(directory)
        for info in infos:
            selected = [r for r in candidates if r["run"] == info["run"]]
            scratch = folder / info["run"].replace("/", "-")
            cmd("git", "clone", "--quiet", "--shared", "--no-checkout", workspaces[info["round"]], scratch)
            trees = {r["label"]: tree(scratch, LAB_ROOT / r["patch"], folder / (scratch.name + ".index"))
                     for r in selected}
            for prev, later in zip(selected, selected[1:]):
                path = output / "diffs" / scratch.name / f"{prev['label']}_to_{later['label']}.diff"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(cmd("git", "diff", "--binary", trees[prev["label"]], trees[later["label"]],
                                     cwd=scratch))
                result.append({"run": info["run"], "from": prev["label"], "to": later["label"],
                               "from_sha256": prev["sha256"], "to_sha256": later["sha256"],
                               "from_tree": trees[prev["label"]], "to_tree": trees[later["label"]],
                               "diff": path.relative_to(output).as_posix()})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--reuse-official", action="store_true",
                        help="Resume report generation using already saved SHA-keyed official logs")
    args = parser.parse_args()
    output = args.output.resolve()
    manifests = sorted(RESULTS.glob(f"{PREFIX}*/campaign.json"))
    infos, candidates, coverage, workspaces, sources = [], [], [], {}, {}
    for manifest_path in manifests:
        manifest = read(manifest_path)
        round_name = manifest_path.parent.name.removeprefix(PREFIX).strip("-") or "r1"
        workspaces[round_name] = Path(manifest["workspace"])
        for arm in manifest["runs"]:
            if not arm["arm"].endswith("/strict"):
                continue
            path = manifest_path.parent / arm["arm"] / "result.json"
            coverage.append({"round": round_name, "arm": arm["arm"], "available": path.is_file(),
                             "manifest": ref(manifest_path)})
            sources[manifest_path] = sha(manifest_path)
            if not path.is_file():
                continue
            evaluator = LAB_ROOT / "scripts/run_docker_deepseek_pilot.py"
            if manifest["sha256"].get(str(evaluator)) != sha(evaluator):
                raise ValueError(f"Evaluator source differs from the campaign manifest: {evaluator}")
            if cmd("docker", "image", "inspect", manifest["image_id"], "--format", "{{.Id}}").decode().strip() != manifest["image_id"]:
                raise ValueError("Pinned image missing")
            info, items = collect(path.parent, read(path), manifest, round_name)
            infos.append(info)
            candidates.extend(items)
            for archive in (path, LAB_ROOT / info["trajectory"], LAB_ROOT / info["event_file"],
                            *(path.parent / f"evaluation-feature{f}.json" for f in info["features"]),
                            path.parent / "generation/evaluation-candidate.patch", *(LAB_ROOT / r["patch"] for r in items)):
                sources[archive] = sha(archive)
    if not candidates:
        raise ValueError("No completed Strict runs")
    tasks = read(LAB_ROOT / "experiments/tasks.json")
    benchmark = TASK_ROOT.parents[2]
    patches = sorted({TASK_ROOT / f"feature{feature}/tests.patch" for r in candidates for feature in r["features"]})
    if cmd("git", "rev-parse", "HEAD", cwd=benchmark).decode().strip() != tasks["benchmark_commit"]:
        raise ValueError("CooperBench commit differs")
    cmd("git", "diff", "--exit-code", "HEAD", "--", *(path.relative_to(benchmark) for path in patches),
        cwd=benchmark)
    output.mkdir(parents=True, exist_ok=args.reuse_official)
    jobs = {}
    for row in candidates:
        patch = LAB_ROOT / row["patch"]
        stored = output / "patches" / (row["sha256"] + ".patch")
        stored.parent.mkdir(exist_ok=True)
        if not stored.exists():
            shutil.copyfile(patch, stored)
        if sha(stored) != row["sha256"]:
            raise ValueError(f"Copied candidate bytes differ: {stored}")
        for feature in row["features"]:
            jobs[(row["sha256"], feature)] = (stored, row["image_id"])

    def replay(pair):
        key, (patch, image) = pair
        digest, feature = key
        log = output / "official" / digest / f"feature-{feature}.json"
        log.parent.mkdir(parents=True, exist_ok=True)
        result = read(log) if args.reuse_official and log.is_file() else evaluate_feature(image, patch, feature, log)
        if result["feature"] != feature:
            raise ValueError(f"Official log feature differs: {log}")
        stats = score(result)
        return key, {**stats, "official_log": log.relative_to(output).as_posix()}

    with ThreadPoolExecutor(max_workers=2) as pool:
        scores = dict(pool.map(replay, jobs.items()))
    feature_rows = []
    for row in candidates:
        row["scores"] = [{"feature": f, **scores[row["sha256"], f]} for f in row["features"]]
        row["features_passed"] = sum(s["suite_passed"] for s in row["scores"])
        for result in row["scores"]:
            fields = ("run", "label", "attempt_kind", "route", "step", "sha256", "public_status", "trajectory")
            feature_rows.append({**{k: row.get(k) for k in fields}, **result})
        if row["route"] == "final_collection":
            run = (LAB_ROOT / row["archived_result"]).parent
            archived = [read(run / f"evaluation-feature{f}.json") for f in row["features"]]
            recorded = [{"feature": a["feature"], **score(a)} for a in archived]
            stable = ("feature", "suite_status", "tests_started", "cases_passed", "cases_executed")
            if any(any(a[k] != b[k] for k in stable) for a, b in zip(recorded, row["scores"], strict=True)):
                raise ValueError(f"Terminal replay disagrees with historical official logs: {row['run']}")

    pairs, run_rows = [], []
    for info in infos:
        submits = [r for r in candidates if r["run"] == info["run"] and r["route"] == "final_submit"]
        terminal = next(r for r in candidates if r["run"] == info["run"] and r["route"] == "final_collection")
        window = info["feedback_window_usage"] or {}
        run_rows.append({
            "run": info["run"], "dispatch_submit_steps": ",".join(map(str, info["dispatch_submit_steps"])),
            "final_submit_steps": ",".join(map(str, info["final_submit_steps"])),
            "comparison": "paired" if len(submits) > 1 else "single_submit" if submits else "terminal_only",
            "first_submit_public": submits[0]["public_status"] if submits else None,
            "first_submit_suites_passed": submits[0]["features_passed"] if submits else None,
            "last_submit_public": submits[-1]["public_status"] if submits else None,
            "last_submit_suites_passed": submits[-1]["features_passed"] if submits else None,
            "terminal_sha256": terminal["sha256"], "terminal_public": terminal["public_status"],
            "terminal_suites_passed": terminal["features_passed"], "suites_total": len(info["features"]),
            "terminal_delivery": terminal["delivery_status"],
            "feedback_window_integrator_tokens": window.get("tokens"),
            "feedback_window_integrator_requests": window.get("requests"),
            "run_integrator_tokens": info["total_integrator_usage"]["tokens"],
            "run_stop_reason": info["outcome"]["reason"], "trajectory": info["trajectory"],
        })
        if len(submits) > 1:
            for mode, prev, after in [("first_to_last", submits[0], submits[-1]),
                                      *(("adjacent", a, b) for a, b in zip(submits, submits[1:]))]:
                for a, b in zip(prev["scores"], after["scores"], strict=True):
                    values = (a["case_fraction"], b["case_fraction"])
                    usage = info["feedback_window_usage"] if mode == "first_to_last" else after["interval_usage"]
                    pairs.append({"run": info["run"], "pair": mode, "feature": a["feature"],
                                  "from_step": prev["step"], "to_step": after["step"],
                                  "from_sha256": prev["sha256"], "to_sha256": after["sha256"],
                                  "from_public": prev["public_status"], "to_public": after["public_status"],
                                  "from_suite_status": a["suite_status"], "to_suite_status": b["suite_status"],
                                  "suite_pass_delta": int(b["suite_passed"]) - int(a["suite_passed"]),
                                  "from_cases_passed": a["cases_passed"], "from_cases_executed": a["cases_executed"],
                                  "to_cases_passed": b["cases_passed"], "to_cases_executed": b["cases_executed"],
                                  "case_fraction_delta": values[1] - values[0] if None not in values else None,
                                  "integrator_tokens_in_interval": usage["tokens"],
                                  "integrator_requests_in_interval": usage["requests"]})
    comparisons = diffs(output, workspaces, infos, candidates)
    if any(sha(path) != expected for path, expected in sources.items()):
        raise ValueError("An archived source changed during replay")
    for name, rows in (("feature-results.csv", feature_rows), ("pairs.csv", pairs), ("runs.csv", run_rows)):
        if rows:
            with (output / name).open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
    dump(output / "summary.json", {"model_api_calls": 0, "official_evaluations": len(jobs),
         "coverage": coverage, "runs": infos, "run_table": run_rows, "candidates": candidates,
         "pairs": pairs, "diffs": comparisons,
         "archive_sha256": {ref(path): expected for path, expected in sources.items()},
         "official_test_patch_sha256": {str(path.relative_to(benchmark)): sha(path) for path in patches}})
    print(f"{len(infos)} completed Strict runs, {len(jobs)} offline feature evaluations. {output}")


if __name__ == "__main__":
    main()
