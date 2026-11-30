#!/usr/bin/env python3
"""Check an OpenAI-compatible local endpoint without printing credentials."""

from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.request

from opencollab.bootstrap.config import get_config, resolve_model_route


def parse_args() -> argparse.Namespace:
    config = get_config()
    route = resolve_model_route(config, str(config["model"]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default=os.environ.get("OPENCOLLAB_BASE_URL") or route.get("base_url"),
        help="defaults to the resolved OpenCollab route from configs/.env",
    )
    parser.add_argument(
        "--api-key",
        default=os.environ.get("OPENCOLLAB_API_KEY") or route.get("api_key") or "local-placeholder",
    )
    parser.add_argument("--timeout", type=float, default=5.0)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.base_url:
        raise SystemExit("set OPENCOLLAB_BASE_URL or pass --base-url")
    url = args.base_url.rstrip("/") + "/models"
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {args.api_key}"})
    try:
        with urllib.request.urlopen(request, timeout=args.timeout) as response:
            payload = json.load(response)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise SystemExit(f"endpoint check failed for {url}: {type(exc).__name__}: {exc}") from exc
    models = [str(item.get("id")) for item in payload.get("data", []) if isinstance(item, dict)]
    if not models:
        raise SystemExit(f"{url} responded, but no model ids were returned")
    print("OpenAI-compatible endpoint is reachable.")
    print("Model ids:")
    for model in models:
        print(f"- {model}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
