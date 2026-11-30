#!/usr/bin/env python3
"""Run a bounded DeepSeek protocol probe; never run a benchmark task."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from opencollab import OpenCollab

LAB_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = LAB_ROOT / "results" / "docker-deepseek-v1" / "deepseek-protocol-probe.json"
DEFAULT_ENV_FILE = LAB_ROOT / "configs" / "deepseek.local.env"
TOOLS = [{
    "type": "function",
    "function": {
        "name": "echo_value",
        "description": "Return the supplied short value.",
        "parameters": {
            "type": "object",
            "properties": {"value": {"type": "string"}},
            "required": ["value"],
            "additionalProperties": False,
        },
    },
}]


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
    parser.add_argument("--model", choices=["deepseek-flash"], default="deepseek-flash")
    parser.add_argument("--thinking", choices=["disabled"], default="disabled")
    parser.add_argument("--max-requests", type=positive_int, default=4)
    parser.add_argument("--max-input-tokens-per-request", type=positive_int, required=True)
    parser.add_argument("--max-output-tokens", type=positive_int, required=True)
    parser.add_argument("--max-cost-cny", type=positive_float, required=True)
    parser.add_argument("--input-price-cny-per-million", type=positive_float, required=True)
    parser.add_argument("--output-price-cny-per-million", type=positive_float, required=True)
    parser.add_argument("--base-url", default="https://api.deepseek.com")
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args(argv)


def load_api_key(env_file: Path) -> str:
    """Load the key without evaluating shell syntax or exposing it in output."""
    process_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if process_key:
        return process_key
    if not env_file.is_file():
        raise SystemExit(
            "DeepSeek key is not configured: set DEEPSEEK_API_KEY or create "
            f"the ignored local file {env_file}"
        )
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        if name.strip() == "DEEPSEEK_API_KEY":
            key = value.strip().strip("\"'")
            if key:
                return key
    raise SystemExit(f"DEEPSEEK_API_KEY is empty or missing in {env_file}")


@dataclass
class QuotaMeter:
    max_requests: int
    max_input_tokens_per_request: int
    max_output_tokens: int
    max_cost_cny: float
    input_price_cny_per_million: float
    output_price_cny_per_million: float
    requests: int = 0
    charged_cost_cny: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def per_request_reserve_cny(self) -> float:
        return (
            self.max_input_tokens_per_request * self.input_price_cny_per_million
            + self.max_output_tokens * self.output_price_cny_per_million
        ) / 1_000_000

    def admit(self) -> None:
        if self.requests >= self.max_requests:
            raise RuntimeError("request ceiling reached")
        if self.charged_cost_cny + self.per_request_reserve_cny > self.max_cost_cny:
            raise RuntimeError("CNY ceiling cannot reserve the next request")
        self.requests += 1

    def settle(self, usage: Any | None, *, failed: bool = False) -> None:
        if failed or usage is None:
            self.charged_cost_cny += self.per_request_reserve_cny
            return
        input_tokens = int(getattr(usage, "input_tokens", 0) or 0)
        output_tokens = int(getattr(usage, "output_tokens", 0) or 0)
        if input_tokens > self.max_input_tokens_per_request:
            raise RuntimeError("provider input usage exceeded the preflight reservation")
        if output_tokens > self.max_output_tokens:
            raise RuntimeError("provider output usage exceeded the request cap")
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        self.charged_cost_cny += (
            input_tokens * self.input_price_cny_per_million
            + output_tokens * self.output_price_cny_per_million
        ) / 1_000_000


def _result(response: Any) -> dict[str, Any]:
    usage = response.usage
    return {
        "status": "accepted",
        "provider_model": response.provider_model,
        "finish_reason": response.finish_reason,
        "content_present": bool(response.content),
        "reasoning_present": bool(response.reasoning),
        "tool_call_count": len(response.tool_calls),
        "usage": {
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "cache_read_tokens": usage.cache_read_tokens,
            "reasoning_tokens": usage.reasoning_tokens,
            "estimated": usage.estimated,
        },
    }


async def _complete(client: Any, meter: QuotaMeter, **kwargs: Any) -> Any:
    meter.admit()
    try:
        response = await client.complete(max_output_tokens=meter.max_output_tokens, **kwargs)
    except Exception:
        meter.settle(None, failed=True)
        raise
    meter.settle(response.usage)
    return response


async def run_probe(args: argparse.Namespace, api_key: str) -> dict[str, Any]:
    meter = QuotaMeter(
        max_requests=args.max_requests,
        max_input_tokens_per_request=args.max_input_tokens_per_request,
        max_output_tokens=args.max_output_tokens,
        max_cost_cny=args.max_cost_cny,
        input_price_cny_per_million=args.input_price_cny_per_million,
        output_price_cny_per_million=args.output_price_cny_per_million,
    )
    app = OpenCollab(
        LAB_ROOT,
        model=args.model,
        provider="openai",
        api_key=api_key,
        base_url=args.base_url,
        config={"llm_max_retries": 0, "provider_error_time_budget": 0, "llm_stream_chat": False},
    )
    cases: dict[str, Any] = {}

    async def record(name: str, **kwargs: Any) -> Any | None:
        try:
            response = await _complete(client, meter, **kwargs)
        except Exception as exc:
            cases[name] = {"status": "rejected", "error_type": type(exc).__name__, "detail": str(exc)[:500]}
            return None
        cases[name] = _result(response)
        return response

    async with app.create_model_client() as client:
        await record(
            "leading_systems_non_thinking",
            messages=[
                {"role": "system", "content": "Reply briefly."},
                {"role": "system", "content": "Do not use tools."},
                {"role": "user", "content": "Reply exactly OK."},
            ],
            thinking=False,
            thinking_params={"thinking": {"type": "disabled"}},
        )
        await record(
            "mid_history_system_non_thinking",
            messages=[
                {"role": "system", "content": "Reply briefly."},
                {"role": "user", "content": "Say first."},
                {"role": "assistant", "content": "first"},
                {"role": "system", "content": "Now reply exactly OK."},
                {"role": "user", "content": "Continue."},
            ],
            thinking=False,
            thinking_params={"thinking": {"type": "disabled"}},
        )
        params = {"thinking": {"type": "disabled"}}
        messages = [{
            "role": "user",
            "content": "Call echo_value once with value protocol-check, then report completion.",
        }]
        first = await record(
            "tool_roundtrip_non_thinking_first",
            messages=messages,
            tools=TOOLS,
            tool_choice="required",
            thinking=False,
            thinking_params=params,
        )
        if first is not None and first.tool_calls:
            messages.extend([
                {
                    "role": "assistant",
                    "content": first.content,
                    "reasoning_content": first.reasoning,
                    "tool_calls": first.tool_calls,
                },
                {
                    "role": "tool",
                    "tool_call_id": first.tool_calls[0]["id"],
                    "content": "protocol-check",
                },
            ])
            await record(
                "tool_roundtrip_non_thinking_followup",
                messages=messages,
                tools=TOOLS,
                thinking=False,
                thinking_params=params,
            )

    return {
        "schema_version": 1,
        "version": "docker-deepseek-v1-protocol-probe",
        "timestamp_asia_shanghai": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(),
        "model_requested": args.model,
        "thinking": {"type": args.thinking},
        "base_url_sha256": hashlib.sha256(args.base_url.encode()).hexdigest(),
        "limits": {
            "max_requests": meter.max_requests,
            "max_input_tokens_per_request": meter.max_input_tokens_per_request,
            "max_output_tokens": meter.max_output_tokens,
            "max_cost_cny": meter.max_cost_cny,
            "retries": 0,
        },
        "usage": {
            "requests": meter.requests,
            "input_tokens": meter.input_tokens,
            "output_tokens": meter.output_tokens,
            "conservative_charged_cost_cny": round(meter.charged_cost_cny, 6),
            "cache_discount_assumed": False,
        },
        "cases": cases,
    }


def main() -> int:
    args = parse_args()
    api_key = load_api_key(args.env_file)
    result = asyncio.run(run_probe(args, api_key))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"usage": result["usage"], "cases": result["cases"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
