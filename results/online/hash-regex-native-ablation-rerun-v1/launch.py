"""Freeze and execute the four authorized arms, once each."""

from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parents[2]
REPO = LAB.parents[1]
SCRIPTS = LAB / "scripts"
sys.path.insert(0, str(SCRIPTS))

from replay_verified_handoff_guard import contracts
from run_docker_deepseek_pilot import BASE_COMMIT, DEFAULT_IMAGE, DEFAULT_WORKSPACE, image_id
from run_docker_deepseek_team import TEAM_CONFIG


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def main():
    started = ROOT / "campaign.json"
    if started.exists() or (ROOT / "public-contract.json").exists():
        raise SystemExit("A campaign is already frozen at this path. No arms will be replayed.")
    image = image_id(DEFAULT_IMAGE)
    if image != "sha256:a46ada7ecc1c2fd6fe16ba938974e2168627e734fa9a843eae7f2c0517db7077":
        raise SystemExit("Pinned image digest differs from the frozen formal task.")
    if subprocess.check_output(["git", "-C", str(DEFAULT_WORKSPACE), "rev-parse", "HEAD"], text=True).strip() != BASE_COMMIT:
        raise SystemExit("Pinned starting repository differs from the frozen formal task.")
    profiles = contracts()
    contract = ROOT / "public-contract.json"
    save(contract, {"profiles": {role: asdict(profiles[role]) for role in ("integrator", "coder_a", "coder_b")}})
    common = [
        "--task", "hash-regex", "--execute", "--generous", "--verified-delivery", "--native-budget",
        "--native-team-tokens", "600000", "--integrator-tokens", "240000",
        "--native-steps-per-seat", "18", "--native-output-tokens", "2048",
    ]
    use_contract = ["--handoff-guard-contract", str(contract)]
    arms = [
        ("baseline", []),
        ("dispatch-only", ["--dispatch-contract", "--dispatch-only", *use_contract]),
        ("handoff-recovery-only", ["--handoff-recovery", *use_contract]),
        ("combined", ["--dispatch-contract", "--handoff-recovery", *use_contract]),
    ]
    roots = [SCRIPTS / name for name in (
        "run_docker_deepseek_team.py", "verified_team_delivery.py", "verified_handoff_guard.py",
        "handoff_admission.py", "staged_dispatch.py", "dispatch_contract_validation.py", "run_docker_deepseek_pilot.py",
    )] + [TEAM_CONFIG, LAB / "prompts" / "task_template.md", contract]
    config = {
        "started_utc": now(), "repository_head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "base_commit": BASE_COMMIT, "image_id": image, "workspace": str(DEFAULT_WORKSPACE),
        "fixed": {"model": "deepseek-flash", "thinking": "disabled", "temperature": 0.2, "top_p": 1.0,
                  "token_budget": 600000, "role_tokens": [240000, 180000, 180000],
                  "max_steps_per_seat": 18, "max_output_tokens": 2048, "retries": 0,
                  "usd_per_million": {"uncached_input": 0.15, "cached_input": 0.003, "output": 0.6},
                  "pricing_source": "https://api-docs.deepseek.com/quick_start/pricing/"},
        "sha256": {str(path.relative_to(REPO)): sha(path) for path in roots}, "runs": [],
    }
    prior_root = ROOT.with_name("hash-regex-native-ablation-v1")
    prior = json.loads((prior_root / "campaign.json").read_text(encoding="utf-8"))
    if (not prior.get("finished_utc") or config["fixed"] != prior["fixed"]
            or config["base_commit"] != prior["base_commit"] or config["image_id"] != prior["image_id"]
            or config["workspace"] != prior["workspace"] or sha(contract) != sha(prior_root / "public-contract.json")):
        raise SystemExit("Rerun controls do not match the original campaign.")
    allowed_fixes = {"staged_dispatch.py", "handoff_admission.py", "run_docker_deepseek_team.py"}
    for path in roots:
        if path == contract or path.name in allowed_fixes:
            continue
        relative = str(path.relative_to(REPO))
        if config["sha256"][relative] != prior["sha256"][relative]:
            raise SystemExit(f"Unexpected change in frozen input: {relative}")
    if [name for name, _ in arms] != [run["arm"] for run in prior["runs"]]:
        raise SystemExit("Rerun group names or order differ from the original campaign.")
    for (name, options), original in zip(arms, prior["runs"], strict=True):
        expected = [str(contract) if part == str(prior_root / "public-contract.json") else part
                    for part in original["argv"][2:-2]]
        if [*common, *options] != expected:
            raise SystemExit(f"Rerun CLI options differ for {name}.")
    config["repeats_campaign_sha256"] = sha(prior_root / "campaign.json")
    config["unchanged_public_contract_sha256"] = sha(contract)
    config["changes_present"] = sorted(path.name for path in roots if path.name in allowed_fixes
                                       and sha(path) != prior["sha256"][str(path.relative_to(REPO))])
    save(started, config)
    for arm, options in arms:
        if any(sha(path) != config["sha256"][str(path.relative_to(REPO))] for path in roots):
            raise SystemExit("Frozen experiment inputs changed. No remaining arm started.")
        argv = [sys.executable, str(SCRIPTS / "run_docker_deepseek_team.py"), *common, *options,
                "--run-dir", str(ROOT / arm)]
        run = {"arm": arm, "argv": argv, "started_utc": now()}
        config["runs"].append(run)
        save(started, config)
        print(f"{arm}: starting full team", flush=True)
        with (ROOT / f"{arm}.console.log").open("xb") as console:
            result = subprocess.run(
                argv, cwd=REPO, stdout=console, stderr=subprocess.STDOUT, check=False,
                env={**os.environ, "OPENCOLLAB_UNBOUNDED_LIMITS": "0",
                     "OPENCOLLAB_INPUT_USD_PER_MTOK": "0.15", "OPENCOLLAB_CACHED_INPUT_USD_PER_MTOK": "0.003",
                     "OPENCOLLAB_CACHE_CREATION_USD_PER_MTOK": "0.15", "OPENCOLLAB_OUTPUT_USD_PER_MTOK": "0.6"},
            )
        run.update(exit_code=result.returncode, finished_utc=now(), result_exists=(ROOT / arm / "result.json").is_file())
        save(started, config)
        print(f"{arm}: ended with {result.returncode}; result={run['result_exists']}", flush=True)
    config["finished_utc"] = now()
    save(started, config)


if __name__ == "__main__":
    main()
