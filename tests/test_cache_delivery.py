"""Use real pytest/imports to reproduce ignored-cache delivery refusal."""
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from opencollab.adapters.env import WorktreeEnvironment
from scripts.run_collab_team import TEST_ARTIFACT_ENV


@pytest.mark.parametrize("suppress", [False, True])
async def test_native_pytest_cache_delivery(tmp_path, monkeypatch, suppress):
    monkeypatch.delenv("PYTHONPYCACHEPREFIX", raising=False)
    for key in TEST_ARTIFACT_ENV:
        monkeypatch.delenv(key, raising=False)
    if suppress:
        for key, value in TEST_ARTIFACT_ENV.items():
            monkeypatch.setenv(key, value)
    source = tmp_path / "source"
    source.mkdir()
    def git(*args):
        subprocess.run(["git", "-C", str(source), *args], check=True, capture_output=True)
    git("init", "-q")
    git("config", "user.name", "Regression")
    git("config", "user.email", "regression@example.invalid")
    (source / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n*.pyc\n")
    (source / "app.py").write_text("VALUE = 1\n")
    (source / "test_app.py").write_text("import app\ndef test_value():\n    assert app.VALUE == 2\n")
    git("add", ".")
    git("commit", "-qm", "Base")
    env = WorktreeEnvironment(str(source))
    folder = Path(await env.setup())
    try:
        await env.write_file("app.py", "VALUE = 2\n")
        result = await env.exec_cmd(shlex.join([sys.executable, "-m", "pytest", "-q", "test_app.py"]))
        assert result.returncode == 0, result.stdout + result.stderr
        assert "1 passed" in result.stdout
        if suppress:
            patch = await env.get_diff()
            assert "+VALUE = 2" in patch
            assert "__pycache__" not in patch
        else:
            with pytest.raises(RuntimeError, match="ignored untracked files"):
                await env.get_diff()
            assert Path(env.recovery_location) == folder
    finally:
        # Remove only this fixture's disposable runtime caches to release its lease.
        for name in ("__pycache__", ".pytest_cache"):
            cache = folder / name
            if cache.is_dir():
                shutil.rmtree(cache)
        await env.get_diff()
        await env.cleanup()
    assert not folder.exists()
