#!/usr/bin/env python3
"""Build an OpenCollab task prompt from two public CooperBench feature specs."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

SAFE_REPO = re.compile(r"^[A-Za-z0-9_.-]+$")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True, help="CooperBench dataset directory")
    parser.add_argument("--repo", required=True, help="dataset repository directory")
    parser.add_argument("--task", type=int, required=True, help="numeric task id")
    parser.add_argument("--features", nargs=2, type=int, required=True, metavar=("A", "B"))
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def feature_text(dataset: Path, repo: str, task: int, feature: int) -> str:
    if not SAFE_REPO.fullmatch(repo) or task < 0 or feature < 1:
        raise ValueError("unsafe or invalid CooperBench task identity")
    path = dataset.resolve() / repo / f"task{task}" / f"feature{feature}" / "feature.md"
    if not path.is_file():
        raise FileNotFoundError(f"public feature description not found: {path}")
    return path.read_text(encoding="utf-8").strip()


def render(feature_a: str, feature_b: str) -> str:
    template = (Path(__file__).resolve().parents[1] / "prompts" / "task_template.md").read_text(
        encoding="utf-8"
    )
    return template.replace("{{FEATURE_A}}", feature_a).replace("{{FEATURE_B}}", feature_b)


def main() -> int:
    args = parse_args()
    first, second = args.features
    if first == second:
        raise ValueError("the two feature ids must differ")
    output = render(
        feature_text(args.dataset, args.repo, args.task, first),
        feature_text(args.dataset, args.repo, args.task, second),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(output + "\n", encoding="utf-8")
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
