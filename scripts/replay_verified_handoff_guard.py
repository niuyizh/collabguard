"""Evaluate the handoff guard on archived and synthetic candidates, with no model."""

from __future__ import annotations

import argparse
import difflib
import json
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

from run_hash_regex_counterfactual import (
    FEATURES,
    HISTORY,
    RESULTS,
    TASK_ROOT,
    dump,
    require,
    run,
    sha,
    tree_hashes,
    write,
)
from verified_handoff_guard import Contract, verify

OUTPUT = RESULTS.with_name("verified-handoff-guard-offline-v1-verified")
PRIMED = RESULTS.with_name("hash-regex-counterfactual-docstring-control")
PAID = RESULTS.with_name("evidence-aware-exp2-paid-pilot")


@dataclass(frozen=True)
class Case:
    name: str
    patch: Path
    profile: str
    expected_handoff_ok: bool
    prior_official: str


def public_symbol(path: Path) -> str:
    title = path.read_text(encoding="utf-8").splitlines()[0]
    match = re.fullmatch(r"\*\*Title\*\*: Add \x60?([A-Z][A-Za-z0-9_]*)\x60?\s+.+", title)
    if match is None:
        raise ValueError(f"No single symbol found in the registered public title: {path}")
    return match[1]


def contracts() -> dict[str, Contract]:
    # Adapter for this benchmark. The guard only sees structured, publicly derived contracts.
    own = {role: public_symbol(TASK_ROOT / f"feature{row[3]}" / "feature.md") for role, row in FEATURES.items()}
    profile = {}
    shared = {
        "package": "dirty_equals",
        "export_file": "dirty_equals/__init__.py",
        "definition_files": ("dirty_equals/_other.py",),
        "public_tests": ("tests/test_other.py",),
        "other_allowed_paths": ("docs/types/other.md",),
    }
    for role in own:
        profile[role] = Contract(
            **shared,
            owned=(own[role],),
            peer=tuple(v for k, v in own.items() if k != role),
            feature_tests=(FEATURES[role][2],),
        )
    profile["integrator"] = Contract(
        **shared, owned=tuple(own.values()), peer=(), feature_tests=tuple(row[2] for row in FEATURES.values())
    )
    profile["synthetic"] = Contract(
        package="public_fixture",
        export_file="public_fixture/__init__.py",
        definition_files=("public_fixture/core.py",),
        owned=("Example",),
        peer=("Neighbor",),
        other_allowed_paths=(),
        public_tests=(),
        feature_tests=("tests/test_guard_example.py",),
    )
    return profile


def fixture(output: Path, label: str, test: str, public: str = '["Exam" + "ple"]') -> Path:
    files = {
        "public_fixture/__init__.py": f"from .core import Example\n\n__all__ = {public}\n",
        "public_fixture/core.py": "def Example():\n    return 7\n",
        "tests/test_guard_example.py": "from public_fixture import Example\n\n\ndef test_example():\n    "
        + test
        + "\n",
    }
    patch = output / "fixtures" / f"{label}.patch"
    contents = []
    for file, source in files.items():
        contents.append(f"diff --git a/{file} b/{file}\nnew file mode 100644\n")
        contents.extend(difflib.unified_diff([], source.splitlines(keepends=True), "/dev/null", f"b/{file}"))
    write(patch, "".join(contents))
    return patch


def register_cases(output: Path) -> list[Case]:
    generation = HISTORY / "generation"
    cases = [
        Case("historical-a", generation / "coder_a-candidate.patch", "coder_a", False, "import collection error"),
        Case("historical-b", generation / "coder_b-candidate.patch", "coder_b", False, "syntax collection error"),
        Case("historical-integrated", generation / "raw-candidate.patch", "integrator", True, "both pass"),
        Case(
            "archived-docstring-error",
            RESULTS / "G2/coder_b/candidate.patch",
            "coder_b",
            False,
            "syntax collection error",
        ),
        Case(
            "primed-unexported-peer-stub",
            PRIMED / "G1-prime/coder_b/candidate.patch",
            "coder_b",
            False,
            "own suite passes",
        ),
        Case(
            "primed-exported-peer-stub",
            PRIMED / "G0-prime/coder_b/candidate.patch",
            "coder_b",
            False,
            "own suite passes",
        ),
        Case(
            "primed-integrated-shadow",
            PRIMED / "G0-prime/merge/resolved/integrated.patch",
            "integrator",
            False,
            "20 failures in one suite",
        ),
        Case("primed-good-a", PRIMED / "G2-prime/coder_a/candidate.patch", "coder_a", True, "own suite passes"),
        Case("primed-good-b", PRIMED / "G2-prime/coder_b/candidate.patch", "coder_b", True, "own suite passes"),
        Case(
            "primed-good-integrated",
            PRIMED / "G2-prime/merge/resolved/integrated.patch",
            "integrator",
            True,
            "both pass",
        ),
        Case(
            "synthetic-dynamic-export",
            fixture(output, "dynamic-export", "assert Example() == 7"),
            "synthetic",
            True,
            "n/a",
        ),
        Case(
            "synthetic-test-failure",
            fixture(output, "test-failure", "assert Example() == 8"),
            "synthetic",
            False,
            "n/a",
        ),
        Case(
            "synthetic-missing-public-export",
            fixture(output, "missing-public-export", "assert Example() == 7", public="[]"),
            "synthetic",
            False,
            "n/a",
        ),
    ]
    for role in FEATURES:
        for arm in ("G0", "G2"):
            case = f"{role}-{arm}"
            score = "syntax collection error" if role == "coder_b" else "import collection error"
            cases.append(Case(f"exp2-{case}", PAID / case / "final-candidate.patch", role, False, score))
    return cases


def run_case(image: str, output: Path, case: Case, profiles: dict[str, Contract]) -> dict:
    start = time.monotonic()
    outcome = verify(image, case.patch, profiles[case.profile], output / case.name)
    outcome.update(
        {
            "case": case.name,
            "profile": case.profile,
            "source_patch": str(case.patch),
            "fixture_expected_handoff_ok": case.expected_handoff_ok,
            "prior_official_result": case.prior_official,
            "elapsed_seconds": round(time.monotonic() - start, 3),
        }
    )
    dump(output / case.name / "findings.json", outcome)
    return outcome


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    output = args.output.resolve()
    archives = (HISTORY, RESULTS, PRIMED, PAID)
    if any(output.is_relative_to(path.resolve()) for path in archives):
        parser.error("Output must be outside archived experiments")
    output.mkdir(parents=True)
    image = json.loads((RESULTS / "summary.json").read_text(encoding="utf-8"))["image_id"]
    assert require(run("docker", "image", "inspect", "--format", "{{.Id}}", image)).strip() == image
    before = {path.name: tree_hashes(path) for path in archives}
    briefs = [TASK_ROOT / f"feature{row[3]}" / "feature.md" for row in FEATURES.values()]
    profiles = contracts()
    dump(
        output / "contract.json",
        {
            "profiles": {profile: asdict(contract) for profile, contract in profiles.items()},
            "public_brief_sha256": {f.parent.name: sha(f.read_bytes()) for f in briefs},
        },
    )
    cases = register_cases(output)
    dump(output / "case-manifest.json", [{**asdict(case), "patch": str(case.patch)} for case in cases])
    try:
        with ThreadPoolExecutor(max_workers=3) as workers:
            jobs = [workers.submit(run_case, image, output, case, profiles) for case in cases]
            outcomes = [job.result() for job in jobs]
    finally:
        unchanged = {path.name: tree_hashes(path) == before[path.name] for path in archives}
        dump(output / "archive-integrity.json", unchanged)
        assert all(unchanged.values())
    counts = Counter()
    for outcome in outcomes:
        known_good = outcome["fixture_expected_handoff_ok"]
        blocked = outcome["verdict"] == "would_block"
        counts[f"{'good' if known_good else 'bad'}_{'blocked' if blocked else 'allowed'}"] += 1
    dump(
        output / "summary.json",
        {
            "api_calls": 0,
            "image_id": image,
            "hypothetical_gate_decisions": dict(counts),
            "unique_patch_sha256": len({item["candidate_sha256"] for item in outcomes}),
            "actual_blocked_handoffs": 0,
            "actual_repaired_handoffs": 0,
            "cases": outcomes,
        },
    )
    print(output / "summary.json")


if __name__ == "__main__":
    main()
