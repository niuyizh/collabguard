"""Freeze the five-task pairwise campaign and execute each authorized cell once."""
import hashlib
import json
import os
import subprocess
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parents[2]
REPO = LAB.parents[1]
SCRIPTS = LAB / "scripts"
sys.path.insert(0, str(SCRIPTS))

from replay_verified_handoff_guard import public_symbol
from run_docker_deepseek_pilot import BASE_COMMIT, COOPERBENCH_ROOT, DEFAULT_IMAGE, DEFAULT_WORKSPACE, TASK_ROOT, image_id
from run_docker_deepseek_team import TEAM_CONFIG
from verified_handoff_guard import Contract


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, payload):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def git(cwd, *args):
    return subprocess.check_output(["git", "-C", str(cwd), *args], text=True).strip()


def freeze():
    previous = ROOT.with_name("hash-regex-native-ablation-rerun-v1")
    prior = read(previous / "campaign.json")
    tasks_file = LAB / "experiments" / "tasks.json"
    tasks = read(tasks_file)
    image = image_id(DEFAULT_IMAGE)
    if image != prior["image_id"] or git(DEFAULT_WORKSPACE, "rev-parse", "HEAD") != BASE_COMMIT:
        raise SystemExit("Docker or base checkout differs from the frozen rerun.")
    if git(COOPERBENCH_ROOT, "rev-parse", "HEAD") != tasks["benchmark_commit"]:
        raise SystemExit("CooperBench revision differs from the task manifest.")
    roots = [REPO / relative for relative in prior["sha256"] if not relative.endswith("public-contract.json")]
    for path in roots:
        if sha(path) != prior["sha256"][str(path.relative_to(REPO))]:
            raise SystemExit(f"Frozen Workflow input changed: {path.name}")
    features = {number for task in tasks["tasks"] for number in task["features"]}
    for number in sorted(features):
        folder = TASK_ROOT / f"feature{number}"
        for filename in ("feature.md", "tests.patch"):
            target = folder / filename
            if git(COOPERBENCH_ROOT, "status", "--porcelain", "--", str(target)):
                raise SystemExit(f"Evaluation asset differs from the pinned dataset: {target}")
        roots.append(folder / "feature.md")
    test_names = {1: "ip", 4: "url", 5: "phone_number", 6: "credit_card", 7: "hash", 8: "regex", 9: "color"}
    plans = []
    for task in tasks["tasks"]:
        task_name = task["id"]
        feature_ids = task["features"]
        names = [public_symbol(TASK_ROOT / f"feature{n}" / "feature.md") for n in feature_ids]
        test_paths = [f"tests/test_{test_names[n]}.py" for n in feature_ids]
        common_contract = {
            "package": "dirty_equals", "export_file": "dirty_equals/__init__.py",
            "definition_files": ("dirty_equals/_other.py",), "public_tests": ("tests/test_other.py",),
            "other_allowed_paths": ("docs/types/other.md",),
        }
        profiles = {
            "integrator": Contract(**common_contract, owned=tuple(names), peer=(), feature_tests=tuple(test_paths)),
            **{role: Contract(**common_contract, owned=(names[i],), peer=(names[1-i],), feature_tests=(test_paths[i],))
               for i, role in enumerate(("coder_a", "coder_b"))},
        }
        (ROOT / task_name).mkdir(exist_ok=True)
        contract = ROOT / task_name / "public-contract.json"
        save(contract, {"profiles": {role: asdict(profile) for role, profile in profiles.items()}})
        if task_name == "hash-regex" and sha(contract) != sha(previous / "public-contract.json"):
            raise SystemExit("Hash–Regex contract no longer matches the verified rerun.")
        roots.append(contract)
        for arm in ("baseline", "combined"):
            original = next(row for row in prior["runs"] if row["arm"] == arm)
            argv = [
                task_name if part == "hash-regex" else str(contract) if part == str(previous / "public-contract.json")
                else part for part in original["argv"][2:-2]
            ]
            plans.append({"arm": f"{task_name}/{arm}", "task": task_name, "group": arm, "features": feature_ids,
                          "argv": [sys.executable, str(SCRIPTS / "run_docker_deepseek_team.py"), *argv,
                                   "--run-dir", str(ROOT / task_name / arm)]})
    roots.extend((tasks_file, TEAM_CONFIG, Path(__file__)))
    return {"started_utc": now(), "fixed": prior["fixed"], "base_commit": BASE_COMMIT, "image_id": image,
            "cooperbench_commit": tasks["benchmark_commit"], "prior_manifest_sha256": sha(previous / "campaign.json"),
            "sha256": {str(path): sha(path) for path in roots}, "runs": plans}


def main():
    index = ROOT / "campaign.json"
    manifest = read(index) if index.exists() else freeze()
    save(index, manifest)
    for run in manifest["runs"]:
        if run.get("started_utc"):
            continue
        if any(sha(Path(path)) != expected for path, expected in manifest["sha256"].items()):
            raise SystemExit("A frozen input changed; preserved completed runs.")
        folder = ROOT / run["arm"]
        if folder.exists():
            raise SystemExit(f"A run already exists: {run['arm']}")
        run["started_utc"] = now()
        save(index, manifest)
        print(f"{run['arm']}: starting", flush=True)
        with folder.with_suffix(".console.log").open("xb") as console:
            done = subprocess.run(run["argv"], cwd=REPO, stdout=console, stderr=subprocess.STDOUT, check=False,
                                  env={**os.environ, "OPENCOLLAB_UNBOUNDED_LIMITS": "0",
                                       "OPENCOLLAB_INPUT_USD_PER_MTOK": "0.15",
                                       "OPENCOLLAB_CACHED_INPUT_USD_PER_MTOK": "0.003",
                                       "OPENCOLLAB_CACHE_CREATION_USD_PER_MTOK": "0.15",
                                       "OPENCOLLAB_OUTPUT_USD_PER_MTOK": "0.6"})
        run.update(exit_code=done.returncode, finished_utc=now(), result_exists=(folder / "result.json").exists())
        save(index, manifest)
        print(f"{run['arm']}: ended rc={done.returncode}; result={run['result_exists']}", flush=True)
    if all(run.get("finished_utc") for run in manifest["runs"]):
        manifest["finished_utc"] = now()
        save(index, manifest)


if __name__ == "__main__":
    main()
