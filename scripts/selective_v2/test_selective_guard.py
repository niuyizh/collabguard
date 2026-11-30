"""Offline policy/adapter unit tests. No provider, Docker, or repository access."""
from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

from selective_guard import (discover_test_paths, intervention_action,
                             normalize_dispatch_writes, pytest_has_passes, related_test_nodes)


@dataclass(frozen=True)
class Resource:
    kind: str
    path: str
    symbol: str = ""


def host_state():
    a = Resource("definition", "pkg/model.py", "A")
    b = Resource("definition", "pkg/model.py", "B")
    return types.SimpleNamespace(integrator_aid=0, roles={"coder_a": 1, "coder_b": 2},
        scopes={"coder_a": "local/coder_a", "coder_b": "local/coder_b"}, revision="r",
        role_revisions={}, owners={a: "coder_a", b: "coder_b"}, required_writes={"coder_a": (a,), "coder_b": (b,)})


def finding(code, verdict="abstain"):
    return {"code": code, "verdict": verdict}


class PolicyTests(unittest.TestCase):
    def test_narrow_whole_file_to_owned_symbol(self):
        host = host_state()
        out, events = normalize_dispatch_writes(host, 0, "coder_a", "local/coder_a", "r", (Resource("file", "pkg/model.py"),))
        self.assertEqual(out, host.required_writes["coder_a"])
        self.assertEqual(len(events), 1)

    def test_never_hide_explicit_peer_claim(self):
        host = host_state()
        peer = host.required_writes["coder_b"][0]
        out, _ = normalize_dispatch_writes(host, 0, "coder_a", "local/coder_a", "r", (Resource("file", peer.path), peer))
        self.assertIn(peer, out)

    def test_stale_revision_untouched(self):
        h = host_state(); writes = (Resource("file", "pkg/model.py"),)
        self.assertEqual(normalize_dispatch_writes(h, 0, "coder_a", "local/coder_a", "stale", writes), (writes, []))

    def test_foreign_whole_file_not_narrowed(self):
        h = host_state(); item = Resource("file", "pkg/model.py"); h.owners[item] = "coder_b"
        self.assertEqual(normalize_dispatch_writes(h, 0, "coder_a", "local/coder_a", "r", (item,)), ((item,), []))

    def test_dynamic_discovery(self):
        self.assertEqual(discover_test_paths({"tests/test_is_ip.py", "tests/sub/a_test.py", "tests/conftest.py", "tests/../test_x.py", "tests/test_x.py::x", "src/test_x.py"}), ["tests/sub/a_test.py", "tests/test_is_ip.py"])

    def test_related_test_nodes(self):
        s = "from dirty_equals import IsIP as IP\ndef test_ip():\n    assert IP()\ndef test_other():\n    assert True\nclass TestMore:\n    def test_a(self):\n        assert pkg.IsIP()\n"
        self.assertEqual(related_test_nodes(s, ("IsIP",), "dirty_equals"), ["test_ip", "TestMore::test_a"])

    def test_pass_output(self):
        self.assertTrue(pytest_has_passes("2 passed, 1 skipped in 0.2s"))
        self.assertFalse(pytest_has_passes("1 skipped in 0.2s"))

    def test_warning_not_final(self):
        f = [finding("optional_feature_evidence_missing")]
        self.assertEqual(intervention_action(f), "warn")
        self.assertEqual(intervention_action(f, final=True), "block")
        self.assertEqual(intervention_action(f+[finding("checker_unavailable")]), "block")
        self.assertEqual(intervention_action(f+[finding("pytest_exit", "violation")]), "block")
        self.assertEqual(intervention_action([finding("ok", "pass")]), "pass")


def load_local(name, stubs):
    """Load isolated source with dependency stubs; never import actual runtime."""
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {**stubs, name: module}):
        spec.loader.exec_module(module)
    return module


class AdapterTests(unittest.TestCase):
    def setUp(self):
        counter = types.ModuleType("run_hash_regex_counterfactual")
        counter.BASE_COMMIT = "base"; counter.Checkout = object; counter.checkout = None
        self.guard = load_local("verified_handoff_guard", {counter.__name__: counter})
        self.counter = counter
        self.contract = self.guard.Contract("dirty_equals", "dirty_equals/__init__.py", ("dirty_equals/_other.py",),
            ("IsIP",), (), (), ("tests/test_other.py",), ("tests/test_ip.py",))

    def box(self, root, files, results):
        class Box:
            output = Path(root)
            def __init__(self): self.calls = []
            def command(self, *args):
                return types.SimpleNamespace(returncode=0 if args[-1] in files or args[-1] == "tests" else 1)
            def read(self, path): return files[path]
            def put(self, path, text): files[path] = text
            def check(self, label, *args):
                self.calls.append((label, args)); code, text = results[label]
                (self.output / f"{label}.json").write_text(json.dumps({"stdout": text, "stderr": ""}))
                return {"exit_code": code}
        return Box()

    def test_alternative_name_executes_actual_nodes(self):
        with tempfile.TemporaryDirectory() as tmp:
            box = self.box(tmp, {"tests/test_other.py": "", "tests/test_is_ip.py": "def test_ip():\n    assert IsIP()"},
                {"public-tests": (0, "3 passed"), "selective-focused-tests": (0, "1 passed")})
            findings = self.guard.selective_public_test_check(box, self.contract, {"tests/test_is_ip.py"})
            self.assertTrue(all(f.verdict == "pass" for f in findings))
            self.assertIn("tests/test_is_ip.py::test_ip", box.calls[1][1])

    def test_unrelated_tests_warn_not_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            box = self.box(tmp, {"tests/test_other.py": "", "tests/test_extra.py": "def test_x():\n    assert True"}, {"public-tests": (0, "3 passed")})
            findings = self.guard.selective_public_test_check(box, self.contract, {"tests/test_extra.py"})
            self.assertEqual(findings[-1].code, "optional_feature_evidence_missing")
            self.assertEqual(findings[-1].verdict, "abstain")

    def test_collection_error_is_violation(self):
        with tempfile.TemporaryDirectory() as tmp:
            box = self.box(tmp, {"tests/test_other.py": "", "tests/test_other_ip.py": "broken"}, {"public-tests": (2, "ERROR SyntaxError")})
            findings = self.guard.selective_public_test_check(box, self.contract, {"tests/test_other_ip.py"})
            self.assertEqual(findings[-1].verdict, "violation")

    def test_final_runs_full_suite_and_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            box = self.box(tmp, {"tests/test_other.py": ""}, {"public-tests": (0, "3 passed")})
            findings = self.guard.selective_public_test_check(box, self.contract, set(), final=True, review_source="def test_review():\n    assert True")
            self.assertTrue(all(f.verdict == "pass" for f in findings))
            self.assertIn("tests", box.calls[0][1]); self.assertTrue(any(a.startswith("/tmp/test_") for a in box.calls[0][1]))

    def test_v1_filename_rule_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            box = self.box(tmp, {"tests/test_other.py": "", "tests/test_is_ip.py": ""}, {"public-tests": (0, "3 passed")})
            findings = self.guard.public_test_check(box, self.contract)
            self.assertEqual(findings[0].code, "focused_tests_unavailable")

    def test_actual_dispatch_proposal_rechecks_narrowed_scope(self):
        base = types.ModuleType("opencollab.adapters.tools.base"); base.Tool = object
        runtime = types.ModuleType("opencollab.application.tool_execution"); runtime.ToolRuntime = object
        m = load_local("dispatch_contract_validation", {base.__name__: base, runtime.__name__: runtime})
        a = m.Write("definition", "pkg/model.py", "A"); b = m.Write("definition", "pkg/model.py", "B")
        h = m.HostState("r", 0, {"coder_a": 1, "coder_b": 2}, {"coder_a": "local/coder_a"}, {a: "coder_a", b: "coder_b"}, {("local/coder_a", "base:runtime"): "ready"}, required_writes={"coder_a": (a,)})
        async def read_host(): return h
        staged = []
        def stage(role, aid, params, status, event): staged.append(params); return "staged"
        params = {"to_role": "coder_a", "scope": "local/coder_a", "revision": "r", "writes": [{"kind": "file", "path": a.path}], "requires": ["base:runtime"], "note": "audit only"}
        tool = m.DispatchTask(None, read_host, stage, selective=True)
        self.assertEqual(asyncio.run(tool.execute_with_runtime(params, types.SimpleNamespace(aid=0))), "staged")
        self.assertEqual(m.parse_writes(staged[0]["writes"]), (a,))
        self.assertEqual(tool.events[-1]["policy_action"], "normalize")
        strict = m.DispatchTask(None, read_host, stage)
        self.assertIn("rejected", asyncio.run(strict.execute_with_runtime(params, types.SimpleNamespace(aid=0))))
        peer = {**params, "writes": params["writes"] + [{"kind": "definition", "path": a.path, "symbol": "B"}]}
        self.assertIn("rejected", asyncio.run(tool.execute_with_runtime(peer, types.SimpleNamespace(aid=0))))


if __name__ == "__main__":
    unittest.main()
