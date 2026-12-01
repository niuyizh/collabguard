#!/usr/bin/env python3
"""Deterministic public-repository safety and link checks."""

from __future__ import annotations

import csv
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[1]
TEXT_SUFFIXES = {
    ".cfg", ".csv", ".diff", ".env", ".example", ".html", ".ini", ".json",
    ".jsonl", ".md", ".patch", ".py", ".sh", ".toml", ".txt", ".yaml", ".yml",
}
LOCAL_PATH_PATTERNS = (
    re.compile(r"C:\\Users\\", re.I),
    re.compile(r"/home/[A-Za-z0-9._-]+"),
    re.compile(r"/mnt/[a-z]/code/", re.I),
    re.compile(r"/nfs-data[0-9]*/[A-Za-z0-9._-]+", re.I),
    re.compile(r"D:\\code\\", re.I),
)
SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"Authorization:\s*Bearer\s+(?!<REDACTED>)[A-Za-z0-9._-]{8,}", re.I),
    re.compile(r"BEGIN (?:RSA |OPENSSH )?PRIVATE KEY"),
)
LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


def iter_text_files():
    for path in ROOT.rglob("*"):
        if not path.is_file() or ".git" in path.parts or "archive" in path.parts:
            continue
        if path.name in {"public-redaction-manifest.json", "sanitize_public_artifacts.py"}:
            continue
        if path.suffix.lower() in TEXT_SUFFIXES or path.name.endswith(".env.example"):
            try:
                yield path, path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue


def main() -> int:
    errors: list[str] = []
    warnings: list[str] = []
    for path, text in iter_text_files():
        rel = path.relative_to(ROOT).as_posix()
        for pattern in LOCAL_PATH_PATTERNS:
            if pattern.search(text):
                errors.append(f"private absolute path in {rel}: {pattern.pattern}")
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                errors.append(f"possible secret in {rel}: {pattern.pattern}")
        if path.suffix.lower() == ".md":
            for raw_target in LINK.findall(text):
                target = raw_target.strip().split("#", 1)[0]
                if not target or target.startswith(("http://", "https://", "mailto:", "<")):
                    continue
                candidate = (path.parent / unquote(target)).resolve()
                try:
                    candidate.relative_to(ROOT)
                except ValueError:
                    errors.append(f"link escapes repository in {rel}: {raw_target}")
                    continue
                if not candidate.exists():
                    errors.append(f"broken local link in {rel}: {raw_target}")

    for path in ROOT.rglob("*"):
        if path.is_file() and ".git" not in path.parts and path.stat().st_size >= 100 * 1024 * 1024:
            errors.append(f"GitHub file-size limit exceeded: {path.relative_to(ROOT)}")

    tracked = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    for relative in tracked:
        path = ROOT / relative
        if not path.exists():
            continue
        lower = relative.lower()
        name = path.name.lower()
        if lower.startswith("archive/"):
            errors.append(f"local archive would be published: {relative}")
        if name == ".env" or (name.startswith(".env.") and not name.endswith(".example")):
            errors.append(f"environment credential file would be published: {relative}")
        if path.suffix.lower() in {".key", ".pem", ".token"}:
            errors.append(f"credential-shaped file would be published: {relative}")
        if lower.startswith("results/") and (
            name.endswith(".console.log") or name.endswith(".lock") or name == ".opencollab-run"
        ):
            errors.append(f"transient result artifact would be published: {relative}")

    required_license_files = [
        ROOT / "LICENSE",
        ROOT / "NOTICE",
        ROOT / "THIRD_PARTY.md",
        ROOT / "third_party" / "licenses" / "dirty-equals-MIT.txt",
        ROOT / "third_party" / "notices" / "OpenCollab-NOTICE.txt",
    ]
    for path in required_license_files:
        if not path.exists() or path.stat().st_size == 0:
            errors.append(f"missing or empty license/notice file: {path.relative_to(ROOT)}")

    result_path = ROOT / "experiments" / "results.csv"
    with result_path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    expected = {
        "initial-single-vs-team": 30,
        "native-baseline-combined": 10,
        "five-task-selective-guard-v2": 15,
        "five-task-selective-guard-v2-r2": 10,
        "five-task-selective-guard-v2-r3": 10,
        "hash-regex-native-ablation-v1": 4,
        "hash-regex-native-ablation-rerun-v1": 4,
        "evidence-aware-exp2-paid-pilot": 4,
        "exp3-verified-handoff-pair": 2,
    }
    for group, count in expected.items():
        actual = sum(row["experiment_group"] == group for row in rows)
        if actual != count:
            errors.append(f"results.csv count for {group}: expected {count}, got {actual}")
    if len(rows) != sum(expected.values()):
        errors.append(f"results.csv total: expected {sum(expected.values())}, got {len(rows)}")
    run_ids = [row["run_id"] for row in rows]
    if len(run_ids) != len(set(run_ids)):
        errors.append("results.csv contains duplicate run_id values")
    for row in rows:
        if not (ROOT / row["result_path"]).is_file():
            errors.append(f"missing indexed result: {row['result_path']}")
        if row["trace_path"] and not (ROOT / row["trace_path"]).is_file():
            errors.append(f"missing indexed trace: {row['trace_path']}")

    main_groups = {
        "five-task-selective-guard-v2": "1",
        "five-task-selective-guard-v2-r2": "2",
        "five-task-selective-guard-v2-r3": "3",
    }
    main = [row for row in rows if row["experiment_group"] in main_groups and row["method"] in {"baseline", "strict"}]
    for row in main:
        expected_round = main_groups[row["experiment_group"]]
        if row.get("repeat_round") != expected_round:
            errors.append(f"incorrect repeat_round for {row['run_id']}: expected {expected_round}")
    expected_main = {
        "baseline": {"runs": 15, "both": 4, "features": 15, "accepted": 3, "e2e": 2,
                     "tokens": 13_535_895, "requests": 1_091},
        "strict": {"runs": 15, "both": 5, "features": 19, "accepted": 8, "e2e": 3,
                   "tokens": 12_499_695, "requests": 1_012},
    }
    for method, expected_values in expected_main.items():
        subset = [row for row in main if row["method"] == method]
        actual_values = {
            "runs": len(subset),
            "both": sum(row["official_both_passed"] == "True" for row in subset),
            "features": sum(int(row["official_features_passed"]) for row in subset),
            "accepted": sum(row["accepted_delivery"] == "True" for row in subset),
            "e2e": sum(row["end_to_end_success"] == "True" for row in subset),
            "tokens": sum(int(row["total_tokens"]) for row in subset),
            "requests": sum(int(row["requests"]) for row in subset),
        }
        if actual_values != expected_values:
            errors.append(f"main aggregate for {method}: expected {expected_values}, got {actual_values}")

    historical_path = ROOT / "experiments" / "historical-qwen-results.csv"
    with historical_path.open(encoding="utf-8", newline="") as handle:
        historical = list(csv.DictReader(handle))
    if len(historical) != 30:
        errors.append(f"historical Qwen index: expected 30, got {len(historical)}")
    if any(row.get("comparison_class") != "historical_invalidated" for row in historical):
        errors.append("historical Qwen index contains a non-invalidated row")
    if any(row.get("experiment_group") == "historical-qwen-single-vs-team" for row in rows):
        errors.append("historical Qwen rows leaked into the formal online index")

    if errors:
        print("PUBLIC REPOSITORY CHECK FAILED")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PUBLIC REPOSITORY CHECK PASSED: {len(rows)} online records")
    if warnings:
        for warning in warnings:
            print(f"- warning: {warning}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
