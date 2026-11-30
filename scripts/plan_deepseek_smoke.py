#!/usr/bin/env python3
"""Create a no-request DeepSeek smoke plan with explicit cost ceilings."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = LAB_ROOT / "results" / "docker-deepseek-v1" / "api-preflight.json"


def positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return parsed


def positive_float(value: str) -> float:
    parsed = float(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return parsed


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["single", "team_direct"], required=True)
    parser.add_argument("--model", required=True, help="exact user-approved DeepSeek model id")
    parser.add_argument("--thinking", choices=["enabled", "disabled"], required=True)
    parser.add_argument("--max-requests", type=positive_int, required=True)
    parser.add_argument("--max-total-tokens", type=positive_int, required=True)
    parser.add_argument("--max-output-tokens", type=positive_int, required=True)
    parser.add_argument("--max-cost-cny", type=positive_float, required=True)
    parser.add_argument("--input-price-cny-per-million", type=positive_float, required=True)
    parser.add_argument("--output-price-cny-per-million", type=positive_float, required=True)
    parser.add_argument("--image", required=True, help="already prepared task image")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args(argv)


def build_plan(args: argparse.Namespace) -> dict[str, object]:
    seats = 1 if args.mode == "single" else 3
    if args.max_requests < seats:
        raise ValueError(f"max_requests must allow at least one request for each of {seats} seats")
    reserved_output_tokens = args.max_requests * args.max_output_tokens
    if reserved_output_tokens > args.max_total_tokens:
        raise ValueError("request output reservations exceed max_total_tokens")
    worst_rate = max(
        args.input_price_cny_per_million,
        args.output_price_cny_per_million,
    )
    conservative_cost = args.max_total_tokens * worst_rate / 1_000_000
    if conservative_cost > args.max_cost_cny:
        raise ValueError(
            f"worst-case token cost CNY {conservative_cost:.6f} exceeds cap {args.max_cost_cny:.6f}"
        )
    return {
        "schema_version": 1,
        "version": "docker-deepseek-v1",
        "api_authorized": False,
        "api_calls_made": 0,
        "requires_key_source": {
            "environment": "DEEPSEEK_API_KEY",
            "ignored_file": "configs/deepseek.local.env",
        },
        "base_url": "https://api.deepseek.com",
        "mode": args.mode,
        "seats": seats,
        "model": args.model,
        "thinking": {"type": args.thinking},
        "docker": {
            "image": args.image,
            "isolation": "docker-session",
            "network": "none",
            "host_mounts": 0,
        },
        "limits": {
            "max_requests": args.max_requests,
            "max_total_tokens": args.max_total_tokens,
            "max_output_tokens_per_request": args.max_output_tokens,
            "reserved_output_tokens": reserved_output_tokens,
            "max_cost_cny": args.max_cost_cny,
        },
        "pricing_assumptions_cny_per_million": {
            "input_uncached": args.input_price_cny_per_million,
            "output": args.output_price_cny_per_million,
            "cache_discount_assumed": False,
        },
        "conservative_max_cost_cny": round(conservative_cost, 6),
        "next_gate": (
            "configure the key locally, then obtain explicit user approval before "
            "making the bounded paid protocol probe"
        ),
    }


def main() -> int:
    args = parse_args()
    plan = build_plan(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
