#!/usr/bin/env python3
"""Run one bounded DeepSeek single-agent CooperBench pilot in Docker."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import tempfile
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from delivery_protocol import capture_delivery
from probe_deepseek_endpoint import load_api_key

from opencollab import OpenCollab
from opencollab.adapters._git_patch_bytes import _complete, _complete_patch
from opencollab.adapters.git_patch import guarded_staged_diff_command
from opencollab.environments import DockerOptions, attach_container, docker_environment
from opencollab.tools import builtin_tools

LAB_ROOT = Path(__file__).resolve().parents[1]
OPEN_COLLAB_ROOT = Path(os.environ.get("OPENCOLLAB_ROOT", LAB_ROOT.parents[1])).resolve()
COOPERBENCH_ROOT = Path(
    os.environ.get("COOPERBENCH_ROOT", OPEN_COLLAB_ROOT.parent / "CooperBench")
).resolve()
TASK_ROOT = COOPERBENCH_ROOT / "dataset" / "samuelcolvin_dirty_equals_task" / "task43"
BASE_COMMIT = "593bcccf738ab8b724d7cb860881d74344171f5f"
REPOSITORY = "https://github.com/samuelcolvin/dirty-equals.git"
DEFAULT_IMAGE = "opencollab-cooperbench-dirty-equals-task43:py311"
DEFAULT_ENV_FILE = LAB_ROOT / "configs" / "deepseek.local.env"
DEFAULT_WORKSPACE = LAB_ROOT / "workspaces" / "docker-deepseek-v1" / "ip-url-single-r1"
DEFAULT_TASK = "ip-url"
TASK_FEATURES = {
    task["id"]: tuple(task["features"])
    for task in json.loads((LAB_ROOT / "experiments" / "tasks.json").read_text(encoding="utf-8"))["tasks"]
}
MODEL = "deepseek-flash"
THINKING = "disabled"
MAX_STEPS = 40
MAX_TOTAL_TOKENS = 500_000
MAX_OUTPUT_TOKENS = 4_096
MAX_COST_CNY = 2.00
PEAK_INPUT_PRICE_CNY_PER_MILLION = 2.0
PEAK_OUTPUT_PRICE_CNY_PER_MILLION = 8.0
EVALUATION_STARTED = "CooperBench: official feature tests started"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="authorize paid model requests")
    parser.add_argument(
        "--isolation-check",
        action="store_true",
        help="acquire and inspect the Docker workspace without creating a model client",
    )
    parser.add_argument("--image", default=DEFAULT_IMAGE)
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE)
    parser.add_argument("--task", choices=TASK_FEATURES, default=DEFAULT_TASK)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--prompt", type=Path)
    parser.add_argument("--run-dir", type=Path)
    args = parser.parse_args(argv)
    if args.prompt is None:
        args.prompt = LAB_ROOT / "workspaces" / "docker-deepseek-v1" / f"{args.task}.md"
    if args.run_dir is None:
        args.run_dir = LAB_ROOT / "results" / "docker-deepseek-v1" / f"{args.task}-single-r1"
    return args


def worst_case_cost_cny(tokens: int = MAX_TOTAL_TOKENS) -> float:
    maximum_output = min(tokens, MAX_STEPS * MAX_OUTPUT_TOKENS)
    maximum_input = tokens - maximum_output
    return (
        maximum_input * PEAK_INPUT_PRICE_CNY_PER_MILLION
        + maximum_output * PEAK_OUTPUT_PRICE_CNY_PER_MILLION
    ) / 1_000_000


def _run(*command: str, cwd: Path | None = None, input_text: str | None = None) -> str:
    return subprocess.run(
        command,
        cwd=cwd,
        input=input_text,
        check=True,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ).stdout


def _git(workspace: Path, *args: str) -> str:
    return _run("git", "-C", str(workspace), *args)


def require_new_path(path: Path, label: str) -> None:
    if path.exists():
        raise FileExistsError(f"{label} must not already exist: {path}")


def prepare_workspace(workspace: Path) -> None:
    require_new_path(workspace, "pilot workspace")
    workspace.parent.mkdir(parents=True, exist_ok=True)
    _run("git", "clone", "--no-checkout", REPOSITORY, str(workspace))
    _git(workspace, "checkout", "--detach", BASE_COMMIT)
    _git(workspace, "switch", "-c", "docker-deepseek-v1-ip-url-single-r1")
    _git(workspace, "config", "user.name", "OpenCollab Pilot")
    _git(workspace, "config", "user.email", "pilot@opencollab.invalid")
    if _git(workspace, "status", "--porcelain").strip():
        raise RuntimeError("prepared pilot workspace is not clean")


def render_prompt(output: Path, features: tuple[int, int]) -> None:
    require_new_path(output, "pilot prompt")
    template = (LAB_ROOT / "prompts" / "task_template.md").read_text(encoding="utf-8")
    feature_a, feature_b = [
        (TASK_ROOT / f"feature{feature}" / "feature.md").read_text(encoding="utf-8").strip()
        for feature in features
    ]
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        template.replace("{{FEATURE_A}}", feature_a).replace("{{FEATURE_B}}", feature_b) + "\n",
        encoding="utf-8",
    )


def image_id(image: str) -> str:
    return _run("docker", "image", "inspect", "--format", "{{.Id}}", image).strip()


@asynccontextmanager
async def isolated_pilot_workspace(workspace: Path, image: str):
    if _git(workspace, "rev-parse", "HEAD").strip() != BASE_COMMIT:
        raise RuntimeError("pilot source HEAD does not match the registered base")
    container = docker_environment(
        image, options=DockerOptions(image=image, network="none", cpus=2, memory="2g", pids_limit=256),
    )
    try:
        container_id = await container.setup()
        environment = attach_container(container_id=container_id, workspace="/workspace")
        # Transfer Git objects only so the Docker checkout uses the commit's
        # file modes and carries no incidental host files or second worktree.
        remote_bundle = f"/tmp/opencollab-pilot-{uuid.uuid4().hex}.bundle"
        with tempfile.TemporaryDirectory(prefix="opencollab-pilot-bundle-") as directory:
            bundle = Path(directory) / "source.bundle"
            _git(workspace, "bundle", "create", str(bundle), "HEAD")
            _run("docker", "cp", str(bundle), f"{container_id}:{remote_bundle}")
        quoted_bundle = shlex.quote(remote_bundle)
        _complete(await environment.exec_cmd(
            "test -z \"$(ls -A)\" && git init -q && "
            f"git fetch -q -- {quoted_bundle} HEAD && "
            f"rm -- {quoted_bundle} && git checkout -q --detach {BASE_COMMIT}",
            timeout=120,
        ), "initialize pilot workspace")
        root = _complete(await environment.exec_cmd("git rev-parse --show-toplevel"), "check Git root").strip()
        status = _complete(await environment.exec_cmd("git status --porcelain"), "check initial workspace status")
        if root != environment.workspace or status.strip():
            raise RuntimeError("pilot workspace does not contain a clean checkout at its registered root")
        yield environment
    finally:
        await container.cleanup()


async def inspect_isolated_workspace(args: argparse.Namespace) -> dict[str, Any]:
    async with isolated_pilot_workspace(args.workspace, args.image) as environment:
        return {"api_calls_made": 0, "workspace": environment.workspace, "base_commit": BASE_COMMIT, "clean": True}


def _evaluation_command() -> str:
    return (
        "set -euo pipefail; cd /opt/repo; "
        "git reset --hard " + BASE_COMMIT + "; git clean -fdx; "
        "git apply --binary /patches/solution.patch; "
        "git apply --binary /patches/tests.patch; "
        f"printf '%s\\n' {shlex.quote(EVALUATION_STARTED)}; "
        "python -m pytest -q tests/test_other.py"
    )


def evaluate_feature(image: str, solution_patch: Path, feature: int, output: Path) -> dict[str, Any]:
    test_patch = TASK_ROOT / f"feature{feature}" / "tests.patch"
    with tempfile.TemporaryDirectory(prefix=f"opencollab-eval-f{feature}-") as directory:
        staging = Path(directory)
        shutil.copy2(solution_patch, staging / "solution.patch")
        shutil.copy2(test_patch, staging / "tests.patch")
        completed = subprocess.run(
            [
                "docker", "run", "--rm", "--network", "none", "--cpus", "2",
                "--memory", "2g", "--pids-limit", "256",
                "--mount", f"type=bind,source={staging},target=/patches,readonly",
                image, "bash", "-lc", _evaluation_command(),
            ],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=600,
        )
    tests_started = EVALUATION_STARTED in completed.stdout.splitlines()
    record = {
        "feature": feature,
        "tests_started": tests_started,
        "passed": completed.returncode == 0 if tests_started else None,
        "exit_code": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
    }
    output.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return record


async def run_pilot(
    args: argparse.Namespace,
    api_key: str,
    *,
    max_requests: int = MAX_STEPS,
    max_total_tokens: int = MAX_TOTAL_TOKENS,
    max_output_tokens: int = MAX_OUTPUT_TOKENS,
    max_cost_cny: float = MAX_COST_CNY,
    timeout_seconds: int = 1_200,
    preserve_existing_tests: bool = False,
) -> dict[str, Any]:
    features = TASK_FEATURES[args.task]
    arm = f"{args.task}-single-r{getattr(args, 'repeat', 1)}"
    require_new_path(args.run_dir, "pilot run directory")
    args.run_dir.mkdir(parents=True)
    artifacts = args.run_dir / "generation" / "artifacts"
    deliveries = args.run_dir / "generation" / "deliveries"
    usage_log = args.run_dir / "generation" / "api-usage.jsonl"
    os.environ["OPENCOLLAB_API_USAGE_LOG"] = str(usage_log.resolve())
    started = time.monotonic()
    run_id = f"{arm}-{uuid.uuid4().hex[:8]}"
    result: Any = None
    delivery: dict[str, Any] | None = None
    failure: str | None = None
    run_error: dict[str, str] | None = None
    raw_candidate_sha256: str | None = None
    candidate_capture_error: str | None = None
    raw_patch_path = args.run_dir / "generation" / "raw-candidate.patch"
    async with isolated_pilot_workspace(args.workspace, args.image) as environment:
        client = OpenCollab(
            args.workspace,
            model=MODEL,
            provider="openai",
            api_key=api_key,
            base_url="https://api.deepseek.com",
            environment=environment,
            config={
                "thinking": False,
                "thinking_params": {"thinking": {"type": THINKING}},
                "temperature": 0.2,
                "max_output_tokens": max_output_tokens,
                "context_window": 1_000_000,
                "llm_max_retries": 0,
                "provider_error_time_budget": 0,
                "llm_stream_chat": False,
                "llm_timeout": 180,
            },
        )
        try:
            result = await client.agent(
                args.prompt.read_text(encoding="utf-8"),
                name=arm,
                system_prompt=(
                    "Implement both requirements in the current repository only. Do not inspect benchmark "
                    "reference patches or hidden tests. Keep responses concise, call tools immediately, and "
                    "never paste code into prose when a file tool can apply it. Use narrow reads, run focused "
                    "tests, and batch related read-only shell checks instead of spending one model turn per "
                    "command. Unless a concrete blocker exists, begin editing by the third model turn. Do not "
                    "reread unchanged files. Commit every intended file, and finish with the full commit SHA "
                    "plus exact verification outcomes."
                ) + (
                    " Keep existing tests intact. Put new tests in separate files."
                    if preserve_existing_tests else ""
                ),
                tools=builtin_tools(
                    "bash", "file_read", "file_write", "apply_patch", "grep", "git_diff", "submit",
                    headless=True,
                    limits={
                        "file_read": {"max_read_chars": 6_000},
                        "bash": {"max_output_chars": 4_000},
                        "grep": {"max_grep_chars": 4_000},
                    },
                ),
                budget=max_total_tokens,
                timeout=timeout_seconds,
                max_steps=max_requests,
                artifacts=artifacts,
                trace=True,
                run_id=run_id,
            )
        except Exception as exc:
            run_error = {"type": type(exc).__name__, "detail": str(exc)[:1_000]}
            failure = "agent_runtime_error"
        try:
            head = _complete(await environment.exec_cmd("git rev-parse HEAD"), "read candidate HEAD").strip()
            status = _complete(await environment.exec_cmd(
                "git status --porcelain --untracked-files=normal",
            ), "read candidate status")
            patch_command = guarded_staged_diff_command(base_revision=BASE_COMMIT, reject_ignored_untracked=False)
            patch = await _complete_patch(
                await environment.exec_cmd(patch_command, timeout=120), "capture pilot candidate",
                environment, environment.workspace, BASE_COMMIT, None, captured_blobs=True,
            )
            patch_bytes = patch.encode("utf-8")
            raw_patch_path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=raw_patch_path.parent, delete=False) as temporary:
                pending_patch = Path(temporary.name)
                try:
                    temporary.write(patch_bytes)
                    temporary.close()
                    pending_patch.replace(raw_patch_path)
                finally:
                    pending_patch.unlink(missing_ok=True)
            raw_candidate_sha256 = hashlib.sha256(patch_bytes).hexdigest()
        except (OSError, RuntimeError, ValueError) as exc:
            candidate_capture_error = f"{type(exc).__name__}: {exc}"[:1_000]
        if candidate_capture_error is not None:
            failure = failure or "candidate_capture_failed"
        elif run_error is not None:
            pass
        elif head == BASE_COMMIT:
            failure = "no_delivery_commit"
        elif status.strip():
            failure = "uncommitted_delivery_files"
        else:
            delivery = await capture_delivery(
                environment,
                deliveries,
                run_id=run_id,
                agent_id="single",
                feature_id=args.task,
                base_commit=BASE_COMMIT,
                verification_command="python -m pytest -q",
            )

    generation_elapsed_seconds = round(time.monotonic() - started, 3)
    evaluations = []
    evaluation_source = None
    if delivery is not None:
        solution = Path(delivery["artifact_path"]) / "solution.patch"
        evaluation_source = "delivery"
    elif raw_candidate_sha256 and raw_patch_path.stat().st_size:
        solution = raw_patch_path
        evaluation_source = "retained_worktree"
    if evaluation_source is not None:
        for feature in features:
            evaluations.append(evaluate_feature(
                args.image,
                solution,
                feature,
                args.run_dir / f"evaluation-feature{feature}.json",
            ))
    record = {
        "schema_version": 1,
        "experiment": f"docker-deepseek-v1-{arm}",
        "task": args.task,
        "features": list(features),
        "run_id": run_id,
        "model": MODEL,
        "thinking": {"type": THINKING},
        "image": args.image,
        "image_id": image_id(args.image),
        "base_commit": BASE_COMMIT,
        "limits": {
            "max_steps_or_requests": max_requests,
            "max_total_tokens": max_total_tokens,
            "max_output_tokens_per_request": max_output_tokens,
            "max_cost_cny": max_cost_cny,
            "timeout_seconds": timeout_seconds,
            "retries": 0,
        },
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "generation_elapsed_seconds": generation_elapsed_seconds,
        "framework": None if result is None else {
            "status": result.status,
            "reason": result.reason,
            "tokens": result.tokens,
            "metrics": result.metrics,
        },
        "run_error": run_error,
        "delivery": delivery,
        "delivery_failure": failure,
        "raw_candidate_patch_sha256": raw_candidate_sha256,
        "candidate_capture_error": candidate_capture_error,
        "evaluation_source": evaluation_source,
        "evaluations": evaluations,
        "both_features_passed": bool(evaluations) and all(item["passed"] for item in evaluations),
        "usage_log_sha256": (
            hashlib.sha256(usage_log.read_bytes()).hexdigest() if usage_log.is_file() else None
        ),
    }
    (args.run_dir / "result.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return record


def main() -> int:
    args = parse_args()
    if worst_case_cost_cny() > MAX_COST_CNY:
        raise RuntimeError("token ceiling can exceed the configured CNY ceiling")
    image_id(args.image)
    if not args.workspace.exists():
        prepare_workspace(args.workspace)
    if not args.prompt.exists():
        render_prompt(args.prompt, TASK_FEATURES[args.task])
    if args.isolation_check:
        print(json.dumps(asyncio.run(inspect_isolated_workspace(args)), ensure_ascii=False, indent=2))
        return 0
    if not args.execute:
        print(json.dumps({
            "ready": True,
            "api_calls_made": 0,
            "model": MODEL,
            "thinking": THINKING,
            "workspace": str(args.workspace),
            "prompt": str(args.prompt),
            "run_dir": str(args.run_dir),
            "worst_case_cost_cny": worst_case_cost_cny(),
        }, ensure_ascii=False, indent=2))
        return 0
    api_key = load_api_key(args.env_file)
    record = asyncio.run(run_pilot(args, api_key))
    print(json.dumps({
        "run_id": record["run_id"],
        "framework": record["framework"],
        "delivery_failure": record["delivery_failure"],
        "candidate_capture_error": record["candidate_capture_error"],
        "evaluation_source": record["evaluation_source"],
        "evaluations": [
            {"feature": item["feature"], "passed": item["passed"], "exit_code": item["exit_code"]}
            for item in record["evaluations"]
        ],
        "both_features_passed": record["both_features_passed"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
