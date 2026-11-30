"""Replay the three archived Team evaluation collisions without invoking a model."""

from __future__ import annotations

import argparse
import asyncio
import difflib
import json
import re
from pathlib import Path

from handoff_admission import HandoffAdmission
from replay_verified_handoff_guard import public_symbol
from run_docker_deepseek_pilot import DEFAULT_IMAGE, evaluate_feature, image_id
from run_hash_regex_counterfactual import BASE_COMMIT, HISTORY, INIT, OTHER, TASK_ROOT, checkout, dump, sha, tree_hashes
from verified_handoff_guard import Contract

from opencollab.patches import patch_entries, patch_paths, split_patch_blocks

CASES = ("hash-regex-team-r2", "ip-url-team-r1", "ip-url-team-r3")


def derive_candidate(source: Path, folder: Path, protected: set[str]) -> tuple[Path, Path, set[str]]:
    original = source.read_bytes()
    retained, removed = [], []
    removed_paths = set()
    for block in split_patch_blocks(original.decode("utf-8")):
        text = "".join(block)
        entries = patch_entries(text)
        if len(entries) != 1:
            raise ValueError(f"Cannot identify a unique path pair in {source.name}")
        old, new = entries[0]
        if {old, new} & protected:
            if old != new:
                raise ValueError(f"Protected path {old} -> {new} needs individual review.")
            removed.append(text)
            removed_paths.add(old)
        else:
            retained.append(text)
    if len(removed_paths) != 1:
        raise ValueError(f"Expected exactly one protected path in archived case {source}")
    g0, g1 = folder / "G0.patch", folder / "G1.patch"
    g0.write_bytes(original)
    g1.write_bytes("".join(retained).encode("utf-8"))
    (folder / "removed-protected-edit.patch").write_bytes("".join(removed).encode("utf-8"))
    delta = difflib.diff_bytes(
        difflib.unified_diff, original.splitlines(keepends=True), g1.read_bytes().splitlines(keepends=True),
        fromfile=b"G0.patch", tofile=b"G1.patch",
    )
    (folder / "G0-to-G1.diff").write_bytes(b"".join(delta))
    g0_retained = [
        "".join(block).encode("utf-8")
        for block in split_patch_blocks(g0.read_bytes().decode("utf-8"))
        if not (set(patch_paths("".join(block))) & protected)
    ]
    if b"".join(g0_retained) != g1.read_bytes():
        raise RuntimeError("G1 changed a non-protected diff block")
    return g0, g1, removed_paths


def verify_applied_trees(image: str, folder: Path, g0: Path, g1: Path, removed: set[str]) -> dict:
    trees, full_diffs = {}, {}
    for group, patch in (("G0", g0), ("G1", g1)):
        with checkout(image, folder / group / "tree-verification") as box:
            box.apply(patch)
            box.get("git", "add", "-A")
            full_diffs[group] = box.get("git", "diff", "--cached", "--binary", "--full-index", BASE_COMMIT)
            if group == "G0":
                box.get("git", "restore", f"--source={BASE_COMMIT}", "--staged", "--", *sorted(removed))
            trees[group] = box.get("git", "write-tree", log="compared-tree").strip()
    if trees["G0"] != trees["G1"]:
        raise RuntimeError("G1 does not equal the G0 Git tree with only protected paths restored")
    (folder / "G0-applied-full.diff").write_bytes(full_diffs["G0"].encode())
    (folder / "G1-applied-full.diff").write_bytes(full_diffs["G1"].encode())
    return {"excluded_paths": sorted(removed), "compared_trees": trees, "all_other_paths_identical": True}


def evaluate(image: str, candidate: Path, feature: int, folder: Path) -> dict:
    folder.mkdir(parents=True)
    report = evaluate_feature(image, candidate, feature, folder / "official.json")
    collection = {"status": "not_started", "collected": None}
    official_patch = TASK_ROOT / f"feature{feature}" / "tests.patch"
    with checkout(image, folder / "collection-workspace") as box:
        box.apply(candidate)
        test_apply = box.command(
            "git", "apply", "--binary", "-", stdin=official_patch.read_text(encoding="utf-8"), log="official-apply",
        )
        applied = test_apply.returncode == 0
        if applied != report["tests_started"]:
            raise RuntimeError("Unmodified official evaluator and independent patch application disagree")
        if applied:
            result = box.command(
                "python", "-m", "pytest", "--collect-only", "-q", "tests/test_other.py", log="pytest-collection",
            )
            match = re.search(r"(\d+) tests? collected", result.stdout)
            collection = {
                "status": "collected" if result.returncode == 0 else "failed",
                "collected": int(match[1]) if match else None, "exit_code": result.returncode,
            }
            if collection["status"] == "collected" and not collection["collected"]:
                raise RuntimeError("No nonempty official collection count recorded")
    output = report["stdout"] + "\n" + report["stderr"]
    counts = {key: int(value) for value, key in re.findall(r"(\d+) (passed|failed|errors?|skipped)\b", output)}
    print(
        f"{folder.parent.parent.name}/{folder.parent.name}/{folder.name}: "
        f"applied={applied}, collection={collection}, counts={counts}",
        flush=True,
    )
    return {
        "feature": feature, "official_test_patch_applied": applied, "collection": collection,
        "passed": report["passed"], "tests_started": report["tests_started"],
        "official_exit_code": report["exit_code"], "pytest_counts": counts,
    }


def score(rows: dict[str, list[dict]]) -> dict:
    suites = [suite for pair in rows.values() for suite in pair]
    return {
        "runs_total": len(rows),
        "runs_both_passed": sum(all(suite["passed"] is True for suite in pair) for pair in rows.values()),
        "features_total": len(suites),
        "features_started": sum(suite["tests_started"] for suite in suites),
        "features_passed": sum(suite["passed"] is True for suite in suites),
        "features_started_failed": sum(suite["tests_started"] and suite["passed"] is False for suite in suites),
        "features_not_started": sum(not suite["tests_started"] for suite in suites),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--image", default=DEFAULT_IMAGE)
    parser.add_argument("--handoff-recovery", action="store_true", help="derive G1 through the live Guard code")
    args = parser.parse_args()
    archive = HISTORY.parent.resolve()
    output = args.output.resolve()
    if output.is_relative_to(archive):
        parser.error("Save new results outside the historical campaign.")
    output.mkdir(parents=True)
    before = tree_hashes(archive)
    recorded = {
        path.parent.name: json.loads(path.read_bytes()) for path in sorted(archive.glob("*-team-r*/result.json"))
    }
    if len(recorded) != 15:
        raise ValueError("Expected the 15 formal Team records")
    frozen_image = image_id(args.image)
    for name in CASES:
        if recorded[name]["base_commit"] != BASE_COMMIT or recorded[name]["image_id"] != frozen_image:
            raise RuntimeError(f"Docker/Git baseline differs from recorded run {name}")
    with checkout(frozen_image, output / "baseline") as box:
        paths = box.get("git", "ls-tree", "-r", "--name-only", BASE_COMMIT, "--", "tests", log="public-tests")
    protected = set(paths.splitlines())
    original = {name: run["evaluations"] for name, run in recorded.items()}
    if tuple(sorted(name for name, pair in original.items() if not any(s["tests_started"] for s in pair))) != CASES:
        raise RuntimeError("Archived evaluation collisions differ from the frozen case list")
    oracle = dict(original)
    cases = {}
    for name in CASES:
        folder = output / name
        folder.mkdir()
        source = archive / name / "generation" / "raw-candidate.patch"
        g0, g1, removed = derive_candidate(source, folder, protected)
        if args.handoff_recovery:
            names = tuple(
                public_symbol(TASK_ROOT / f"feature{feature}" / "feature.md") for feature in recorded[name]["features"]
            )
            contract = Contract("dirty_equals", INIT, (OTHER,), names, (), ("docs/types/other.md",),
                                ("tests/test_other.py",), ())
            admission = HandoffAdmission(frozen_image, {"integrator": contract}, folder / "guard", recovery=True)
            candidate = asyncio.run(admission.prepare(
                "integrator", source.read_bytes().decode("utf-8"), "archived_final_collection", final=True,
            ))
            if candidate.path.read_bytes() != g1.read_bytes() or set(candidate.removed_paths) != removed:
                raise RuntimeError("The Guard recovery differs from the separately derived Oracle patch")
            g1.write_bytes(candidate.path.read_bytes())
            dump(folder / "guard-result.json", candidate.record())
        invariant = verify_applied_trees(frozen_image, folder, g0, g1, removed)
        groups = {}
        for group, candidate in (("G0", g0), ("G1", g1)):
            features = [
                evaluate(frozen_image, candidate, feature, folder / group / f"feature{feature}")
                for feature in recorded[name]["features"]
            ]
            groups[group] = {
                "patch_sha256": sha(candidate.read_bytes()), "features": features,
                "both_passed": all(suite["passed"] is True for suite in features),
            }
        if any(suite["official_test_patch_applied"] for suite in groups["G0"]["features"]):
            raise RuntimeError(f"G0 no longer reproduces the recorded patch collision: {name}")
        oracle[name] = groups["G1"]["features"]
        cases[name] = {
            "archived_patch_sha256": sha(source.read_bytes()), "provenance": invariant, "groups": groups,
        }
        dump(folder / "summary.json", cases[name])
    unchanged = before == tree_hashes(archive)
    if not unchanged:
        raise RuntimeError("Archived campaign hashes changed")
    summary = {
        "base_commit": BASE_COMMIT, "image_id": frozen_image, "api_requests": 0,
        "historical_archive_unchanged": unchanged, "historical_files_checked": len(before),
        "generated_through_handoff_recovery": args.handoff_recovery,
        "G0_formal": score(original), "G1_oracle_only_three_replacements": score(oracle), "cases": cases,
    }
    dump(output / "summary.json", summary)
    print(json.dumps({key: value for key, value in summary.items() if key != "cases"}, indent=2))


if __name__ == "__main__":
    main()
