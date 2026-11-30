#!/usr/bin/env python3
"""Exercise three isolated OpenCollab Docker workspaces without a model API."""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import tempfile
import uuid
from pathlib import Path

from delivery_protocol import capture_delivery

from opencollab.adapters.docker_isolation import DockerIsolationPool
from opencollab.adapters.env import LocalEnvironment
from opencollab.environments import DockerOptions


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", default="opencollab-offline-smoke:py311")
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def _git(workspace: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(workspace), *args], check=True, capture_output=True)


async def smoke(image: str, artifact_root: Path) -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="opencollab-docker-smoke-") as directory:
        source = Path(directory) / "source"
        source.mkdir()
        _git(source, "init", "-q")
        _git(source, "config", "user.name", "Offline Smoke")
        _git(source, "config", "user.email", "offline-smoke@example.invalid")
        (source / "value.py").write_text("VALUE = 1\n", encoding="utf-8")
        (source / "escape-link").symlink_to("/etc/passwd")
        _git(source, "add", ".")
        _git(source, "commit", "-qm", "fixture")
        base_commit = subprocess.check_output(
            ["git", "-C", str(source), "rev-parse", "HEAD"], text=True
        ).strip()
        base = LocalEnvironment(str(source))
        pool = DockerIsolationPool(
            str(source),
            base_environment=base,
            scope="session",
            options=DockerOptions(image=image, network="none", cpus=1, memory="256m", pids_limit=64),
        )
        roles = {}
        try:
            for role in ("integrator", "coder_a", "coder_b"):
                roles[role] = await pool.acquire(role)
            container_ids = {
                role: environment._delegate.container_reference
                for role, environment in roles.items()
            }
            if len(set(container_ids.values())) != 3:
                raise AssertionError("docker-session did not allocate one container per role")
            for role, container_id in container_ids.items():
                inspected = json.loads(
                    subprocess.check_output(["docker", "inspect", container_id], text=True)
                )[0]
                if inspected["HostConfig"]["NetworkMode"] != "none":
                    raise AssertionError(f"{role} container has network access")
                if inspected["Mounts"]:
                    raise AssertionError(f"{role} container unexpectedly has host mounts")
            integrator = roles["integrator"]
            coder_a = roles["coder_a"]
            coder_b = roles["coder_b"]
            assert (await integrator.exec_cmd("test ! -e /mnt/d/code")).returncode == 0
            assert (await coder_a.exec_cmd("printf private > /tmp/role-marker")).returncode == 0
            assert (await coder_b.exec_cmd("test ! -e /tmp/role-marker")).returncode == 0
            await coder_a.write_file("value.py", "VALUE = 2\n")
            assert await coder_a.read_file("value.py") == "VALUE = 2\n"
            assert await coder_b.read_file("value.py") == "VALUE = 1\n"
            symlink_blocked = False
            try:
                await coder_a.read_file("escape-link")
            except (OSError, ValueError):
                symlink_blocked = True
            if not symlink_blocked:
                raise AssertionError("file tool followed a workspace escape symlink")
            committed = await coder_a.exec_cmd(
                "git add value.py && git -c user.name='Offline Smoke' "
                "-c user.email='offline-smoke@example.invalid' commit -m delivery"
            )
            if committed.returncode != 0:
                raise AssertionError(committed.stderr or committed.stdout)
            delivery = await capture_delivery(
                coder_a,
                artifact_root,
                run_id=f"offline-smoke-{uuid.uuid4().hex[:8]}",
                agent_id="coder_a",
                feature_id="A",
                base_commit=base_commit,
                verification_command="python -c 'import value; assert value.VALUE == 2'",
            )
            if delivery["changed_files"] != ["value.py"]:
                raise AssertionError("authoritative delivery paths do not match the commit")
            return {
                "schema_version": 1,
                "image": image,
                "roles": sorted(roles),
                "distinct_containers": True,
                "network": "none",
                "host_mounts": 0,
                "host_project_path_hidden": True,
                "role_tmp_isolated": True,
                "file_and_shell_workspace_consistent": True,
                "symlink_escape_blocked": True,
                "patch_exported_before_cleanup": True,
                "delivery_persisted": True,
                "delivery_artifact_id": delivery["artifact_id"],
                "api_calls": 0,
            }
        finally:
            await pool.release()


def main() -> int:
    args = parse_args()
    artifact_root = (
        args.output.parent / "deliveries"
        if args.output
        else Path(tempfile.mkdtemp(prefix="opencollab-delivery-smoke-"))
    )
    result = asyncio.run(smoke(args.image, artifact_root))
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
