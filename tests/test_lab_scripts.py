from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path
from types import MappingProxyType

import yaml

LAB = Path(__file__).resolve().parents[1]


def test_comparison_arms_have_equal_budget_caps() -> None:
    module = load_script("run")
    assert module.TOTAL_BUDGET == 7_000_000
    for path in module.TEAM_CONFIGS.values():
        config = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert sum(role["budget"]["tokens"] for role in config["roles"].values()) == module.TOTAL_BUDGET


def test_delivery_rejects_empty_and_accepts_committed_patch(tmp_path: Path) -> None:
    module = load_script("run")
    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(tmp_path), *args], text=True
        ).strip()
    git("init", "-q")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.invalid")
    (tmp_path / "code.py").write_text("value = 1\n")
    git("add", ".")
    git("commit", "-qm", "Initial")
    base = git("rev-parse", "HEAD")
    assert module.delivery_errors(tmp_path, base, "") == [
        "empty_solution_patch", "no_delivery_commit"
    ]
    (tmp_path / "code.py").write_text("value = 2\n")
    patch = git("diff", base)
    assert "uncommitted_delivery_files" in module.delivery_errors(tmp_path, base, patch)
    git("add", ".")
    git("commit", "-qm", "Implement")
    assert module.delivery_errors(tmp_path, base, patch) == []
    assert "conflict_markers_in_patch" in module.delivery_errors(
        tmp_path, base, patch + "\n+<<<<<<< HEAD\n+=======\n+>>>>>>> peer\n"
    )


def load_script(name: str):
    path = LAB / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_task_prompt_includes_both_features() -> None:
    module = load_script("build_task_prompt")
    rendered = module.render("alpha requirement", "beta requirement")
    assert "alpha requirement" in rendered
    assert "beta requirement" in rendered
    assert "combined.patch" in rendered


def test_run_metadata_converts_read_only_configuration() -> None:
    module = load_script("run")
    value = MappingProxyType({"nested": MappingProxyType({"path": Path("x")})})
    assert module.json_safe(value) == {"nested": {"path": "x"}}


def test_trace_summary_counts_edges_and_refusals(tmp_path: Path) -> None:
    module = load_script("summarize_trace")
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()
    rows = [
        {
            "timestamp": 10.0,
            "type": "message_sent",
            "role": None,
            "payload": {"from_role": "coder_a", "to_role": "coder_b"},
        },
        {
            "timestamp": 12.5,
            "type": "message_refused",
            "role": None,
            "payload": {"reason": "topology_forbidden"},
        },
    ]
    (artifacts / "trajectory.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )
    (tmp_path / "result.json").write_text(
        json.dumps({"mode": "team_direct", "tokens": 42}), encoding="utf-8"
    )
    summary = module.summarize(tmp_path)
    assert summary["accepted_message_edges"] == {"coder_a->coder_b": 1}
    assert summary["message_refusal_reasons"] == {"topology_forbidden": 1}
    assert summary["trace_span_seconds"] == 2.5
