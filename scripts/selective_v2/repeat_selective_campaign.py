#!/usr/bin/env python3
"""Prepare two independent Baseline/Strict rounds from the completed V2 campaign."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

import launch_selective_campaign as frozen


SOURCE = frozen.ROOT
ARMS = ("baseline", "strict")
ROUNDS = ("r2", "r3")
TASK_SPEC = frozen.LAB / "experiments/tasks.json"
BENCHMARK = frozen.REPO.parent / "CooperBench"


def check_inputs(manifest):
    spec = frozen.read(TASK_SPEC)
    if frozen.cmd("git", "rev-parse", "HEAD") != manifest["repository_head"]:
        raise SystemExit("OpenCollab HEAD differs from the frozen campaign.")
    if frozen.cmd("git", "-C", manifest["workspace"], "rev-parse", "HEAD") != manifest["base_commit"]:
        raise SystemExit("Dirty Equals workspace HEAD differs from the frozen campaign.")
    if frozen.cmd("docker", "image", "inspect", manifest["image_id"], "--format", "{{.Id}}") != manifest["image_id"]:
        raise SystemExit("Frozen Docker image is missing or differs.")
    if frozen.cmd("git", "rev-parse", "HEAD", cwd=BENCHMARK) != spec["benchmark_commit"]:
        raise SystemExit("CooperBench HEAD differs from the frozen task specification.")
    artifact_root = Path("dataset") / spec["repo"] / f"task{spec['task_id']}"
    features = sorted({feature for task in spec["tasks"] for feature in task["features"]})
    evaluation_inputs = [artifact_root / f"feature{feature}" / name
                         for feature in features for name in ("feature.md", "tests.patch")]
    subprocess.run(["git", "diff", "--quiet", "HEAD", "--", *map(str, evaluation_inputs)],
                   cwd=BENCHMARK, check=True)
    for path, expected in manifest["sha256"].items():
        if frozen.sha(path) != expected:
            raise SystemExit(f"Frozen input differs: {path}")
    return [TASK_SPEC, Path(__file__), SOURCE / "campaign.json",
            *(BENCHMARK / path for path in evaluation_inputs)]


def prepare(root, historical):
    index = root / "campaign.json"
    extra_inputs = check_inputs(historical)
    if index.exists():
        check_inputs(frozen.read(index))
        print(f"Existing round checked; manifest and results preserved. {index}")
        return
    root.mkdir(exist_ok=False)
    hashes = historical["sha256"] | {str(path): frozen.sha(path) for path in extra_inputs}
    runs = []
    for run in historical["runs"]:
        task, group = run["arm"].split("/")
        if group not in ARMS:
            continue
        folder = root / task
        folder.mkdir(exist_ok=True)
        source_contract = SOURCE / task / "public-contract.json"
        contract = folder / source_contract.name
        if not contract.exists():
            contract.write_bytes(source_contract.read_bytes())
        hashes[str(contract)] = frozen.sha(contract)
        argv = run["argv"].copy()
        if argv[0] != sys.executable or argv[-1] != "--execute":
            raise SystemExit("Use the original .venv interpreter and inspect the frozen command.")
        argv[argv.index("--run-dir") + 1] = str(root / run["arm"])
        if "--handoff-guard-contract" in argv:
            argv[argv.index("--handoff-guard-contract") + 1] = str(contract)
        plan = json.loads(frozen.cmd(*argv[:-1]))
        if plan != run["dry_run"] or plan["api_calls_made"] != 0:
            raise SystemExit(f"Dry run differs from the historical arm: {run['arm']}")
        runs.append({"arm": run["arm"], "argv": argv, "dry_run": plan})
    if [run["arm"] for run in runs] != [f"{task}/{group}" for task in frozen.TASKS for group in ARMS]:
        raise SystemExit("Frozen campaign does not have the expected ten arms in order.")
    manifest = {key: historical[key] for key in ("repository_head", "image_id", "base_commit", "workspace", "model")}
    manifest.update(prepared_utc=frozen.now(), source_campaign=str(SOURCE / "campaign.json"),
                    preflight={"matching_runner_dry_runs": len(runs), "api_calls_made": 0},
                    sha256=hashes, runs=runs)
    frozen.save(index, manifest)
    print(f"Prepared {len(runs)} arms with zero API calls. {index}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--round", choices=ROUNDS)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--prepare", action="store_true")
    modes.add_argument("--execute", action="store_true")
    modes.add_argument("--summary", action="store_true")
    args = parser.parse_args()
    if not args.prepare and args.round is None:
        parser.error("--execute and --summary require --round")
    historical = frozen.read(SOURCE / "campaign.json")
    for round_name in (args.round,) if args.round else ROUNDS:
        frozen.ROOT = SOURCE.with_name(f"{SOURCE.name}-{round_name}")
        frozen.INDEX = frozen.ROOT / "campaign.json"
        frozen.GROUPS = ARMS
        if args.prepare:
            prepare(frozen.ROOT, historical)
        elif args.execute:
            check_inputs(frozen.read(frozen.INDEX))
            frozen.execute()
        else:
            frozen.summarize()


if __name__ == "__main__":
    main()
