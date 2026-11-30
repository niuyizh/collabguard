#!/usr/bin/env python3
"""Summarize token, tool, and inter-agent traffic from an OpenCollab run."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--json", action="store_true", dest="as_json")
    return parser.parse_args()


def load_rows(path: Path) -> list[dict[str, Any]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def summarize(run_dir: Path) -> dict[str, Any]:
    trace = run_dir / "artifacts" / "trajectory.jsonl"
    if not trace.is_file():
        raise FileNotFoundError(f"trajectory not found: {trace}")
    rows = load_rows(trace)
    result_path = run_dir / "result.json"
    result = json.loads(result_path.read_text(encoding="utf-8")) if result_path.is_file() else {}
    kinds = Counter(str(row.get("type")) for row in rows)
    roles = Counter(str(row.get("role")) for row in rows if row.get("role") is not None)
    edges: Counter[str] = Counter()
    refusals: Counter[str] = Counter()
    for row in rows:
        payload = row.get("payload") or {}
        if row.get("type") == "message_sent":
            edges[f"{payload.get('from_role')}->{payload.get('to_role')}"] += 1
        elif row.get("type") == "message_refused":
            refusals[str(payload.get("reason", "unknown"))] += 1
    timestamps = [float(row["timestamp"]) for row in rows if row.get("timestamp") is not None]
    return {
        "mode": result.get("mode"),
        "status": result.get("status"),
        "tokens": result.get("tokens"),
        "elapsed_seconds": result.get("elapsed_seconds"),
        "trace_span_seconds": round(max(timestamps) - min(timestamps), 3) if timestamps else 0,
        "records": len(rows),
        "record_types": dict(sorted(kinds.items())),
        "records_by_role": dict(sorted(roles.items())),
        "accepted_message_edges": dict(sorted(edges.items())),
        "message_refusal_reasons": dict(sorted(refusals.items())),
    }


def main() -> int:
    args = parse_args()
    summary = summarize(args.run_dir.resolve())
    if args.as_json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"mode={summary['mode']} status={summary['status']}")
        print(f"tokens={summary['tokens']} elapsed={summary['elapsed_seconds']}s")
        print(f"messages={summary['accepted_message_edges']}")
        print(f"refusals={summary['message_refusal_reasons']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
