"""Probe official Team/Single from an isolated, unmodified HEAD archive.

The child uses the current environment's dependencies but imports framework
code exclusively from the archive. No benchmark adapter or local patch is used.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path


async def probe(args):
    import httpx

    import opencollab
    from opencollab import OpenCollab

    root = Path.cwd()
    assert Path(opencollab.__file__).resolve().is_relative_to(root)
    output = Path(args.output).resolve()
    output.mkdir(exist_ok=False)
    original_send = httpx.AsyncClient.send
    requests = []
    case = ""

    async def capture(client, request, *positional, **kwargs):
        item = None
        if request.url.path.endswith("/chat/completions"):
            item = {"case": case, "method": request.method, "path": request.url.path,
                    "headers": {"Authorization": "Bearer <REDACTED>",
                                "Content-Type": "application/json"},
                    "body": json.loads(request.content)}
            requests.append(item)
        response = await original_send(client, request, *positional, **kwargs)
        if item is not None:
            item["http_status"] = response.status_code
        return response

    httpx.AsyncClient.send = capture
    results = []
    try:
        for case in ("team", "single"):
            client = OpenCollab(root / "examples/team-issue/workspace", model=args.model,
                                model_routes={}, config={
                "base_url": args.base_url, "api_key": "local-audit", "provider": "openai",
                "wire_protocol": "chat_completions", "temperature": 0.2,
                "thinking": True, "thinking_params": {
                    "chat_template_kwargs": {"enable_thinking": False}},
                "max_output_tokens": 128, "llm_max_retries": 0})
            common = dict(budget=60000, max_steps=1, timeout=120,
                          artifacts=output / case, trace=True)
            start = time.monotonic()
            if case == "team":
                result = await client.team(
                    (root / "examples/team-issue/issue.md").read_text(),
                    config=root / "examples/team-issue/team.yaml", use_worktrees=False, **common)
            else:
                result = await client.agent("Read labeler.py and report its behavior.",
                                            tools="read", **common)
            rows = [r for r in requests if r["case"] == case]
            results.append({"case": case, "status": result.status, "reason": result.reason,
                            "http_statuses": [r.get("http_status") for r in rows],
                            "roles": [m["role"] for m in rows[0]["body"]["messages"]],
                            "seconds": round(time.monotonic() - start, 3)})
    finally:
        httpx.AsyncClient.send = original_send
        evidence = {"source": "git archive HEAD; no local modifications",
                    "commit": args.commit, "results": results, "requests": requests}
        serialized = json.dumps(evidence, indent=2).replace(str(root), "<UPSTREAM_ARCHIVE>")
        (output / "evidence.json").write_text(serialized)
    print(json.dumps(results), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--commit", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.child:
        asyncio.run(probe(args))
        return
    repo = Path(__file__).resolve().parents[3]
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
    with tempfile.TemporaryDirectory(prefix="opencollab-clean-audit-") as directory:
        archive = subprocess.check_output(["git", "archive", commit], cwd=repo)
        subprocess.run(["tar", "-xf", "-", "-C", directory], input=archive, check=True)
        env = dict(os.environ, PYTHONPATH=directory)
        subprocess.run([sys.executable, str(Path(__file__).resolve()), "--child", "--commit", commit,
                        "--model", args.model, "--base-url", args.base_url,
                        "--output", str(Path(args.output).resolve())],
                       cwd=directory, env=env, check=True)


if __name__ == "__main__":
    main()
