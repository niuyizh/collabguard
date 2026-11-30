"""Offline tests of the actual overlay VerifiedSubmit with mocked SDK boundary."""
from __future__ import annotations

import asyncio
import hashlib
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from test_selective_guard import load_local


def sha(data):
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


class StubSubmitTool:
    description = "Submit"
    def __init__(self):
        self.turn_submitted = False
        self.submitted_summary = None
    async def execute_with_runtime(self, params, runtime):
        summary = params.get("summary")
        if not isinstance(summary, str) or not summary.strip():
            return "Error: invalid summary"
        self.turn_submitted = True
        self.submitted_summary = summary
        return "Submitted. Your turn ends here."


class SubmitTests(unittest.TestCase):
    def setUp(self):
        counter = types.ModuleType("run_hash_regex_counterfactual")
        counter.BASE_COMMIT = "base"; counter.dump = lambda *a: None
        guard = types.ModuleType("verified_handoff_guard")
        guard.Contract = object; guard.verify = None
        patches = types.ModuleType("opencollab.patches")
        patches.patch_entries = patches.split_patch_blocks = None
        self.admission_module = load_local("handoff_admission", {m.__name__: m for m in (counter, guard, patches)})
        pilot = types.ModuleType("run_docker_deepseek_pilot")
        pilot.BASE_COMMIT = "base"; pilot._run = None
        patch_bytes = types.ModuleType("opencollab.adapters._git_patch_bytes")
        patch_bytes._complete = None
        submit = types.ModuleType("opencollab.adapters.tools.submit")
        submit.MAX_SUMMARY_CHARS = 2048; submit.SubmitTool = StubSubmitTool
        self.module = load_local("verified_team_delivery", {m.__name__: m for m in (self.admission_module, pilot, patch_bytes, submit)})
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "candidate.patch"; self.path.write_text("candidate")
        self.patch = self.path.read_text()

    def artifact(self, status, action, code=None):
        identity = {"candidate_sha256": sha(self.patch), "role": "coder_a"}
        decision = {"identity": identity, "status": status, "policy_action": action,
                    "verification_key": "key", "findings": [] if code is None else [{"code": code}]}
        return self.admission_module.PreparedHandoff(self.path, decision, decision, ())

    def delivery(self, artifact, *, selective=True, cap=2):
        admission = types.SimpleNamespace(recovery=True, selective=selective,
            prepare=AsyncMock(return_value=artifact), feedback=lambda d: "public evidence")
        delivery = self.module.VerifiedDelivery({"integrator": object(), "coder_a": object()}, self.root,
                    AsyncMock(return_value=self.patch), admission, max_submit_attempts=cap)
        delivery.aid_to_role[1] = "coder_a"
        return delivery

    def submit(self, tool, aid=1):
        return asyncio.run(tool.execute_with_runtime({"summary": "candidate ready"}, types.SimpleNamespace(aid=aid)))

    def test_soft_warning_ends_coder_turn_but_stays_unverified(self):
        a = self.artifact("abstain", "warn", "optional_feature_evidence_missing")
        d = self.delivery(a); tool = self.module.VerifiedSubmit(d)
        receipt = self.submit(tool)
        self.assertTrue(tool.turn_submitted); self.assertIn("UNVERIFIED", receipt)
        self.assertFalse(a.verified); self.assertTrue(a.forwardable)
        self.assertEqual(d.submit_attempts[-1]["status"], "abstain")
        self.assertEqual(d.submit_attempts[-1]["turn_outcome"], "submitted_unverified")
        self.assertEqual(d.submit_attempts[-1]["sha256"], sha(self.patch))
        self.assertFalse(d.closed)

    def test_strict_does_not_forward_soft_warning(self):
        d = self.delivery(self.artifact("abstain", "warn"), selective=False)
        tool = self.module.VerifiedSubmit(d)
        self.assertTrue(self.submit(tool).startswith("Error:")); self.assertFalse(tool.turn_submitted)

    def test_blocked_coder_stays_active(self):
        d = self.delivery(self.artifact("fail", "block", "package_import_failed"))
        tool = self.module.VerifiedSubmit(d)
        self.assertTrue(self.submit(tool).startswith("Error:")); self.assertFalse(tool.turn_submitted)

    def test_infrastructure_failure_not_forwardable(self):
        a = self.artifact("abstain", "warn", "checker_unavailable")
        self.assertFalse(a.forwardable)
        tool = self.module.VerifiedSubmit(self.delivery(a))
        self.assertTrue(self.submit(tool).startswith("Error:")); self.assertFalse(tool.turn_submitted)

    def test_verified_coder_turn_retains_pass(self):
        d = self.delivery(self.artifact("pass", "pass"))
        tool = self.module.VerifiedSubmit(d)
        self.assertTrue(self.submit(tool).startswith("Submitted")); self.assertTrue(tool.turn_submitted)
        self.assertEqual(d.submit_attempts[-1]["status"], "pass")
        self.assertEqual(d.submit_attempts[-1]["turn_outcome"], "submitted_verified")

    def test_coder_cap_optional_and_default_preserved(self):
        a = self.artifact("fail", "block")
        for cap, expected in ((2, 2), (None, 3)):
            d = self.delivery(a, cap=cap); tool = self.module.VerifiedSubmit(d)
            for _ in range(3): self.submit(tool)
            self.assertEqual(d.admission.prepare.await_count, expected)
            if cap == 2: self.assertEqual(d.submit_attempts[-1]["status"], "limit")

    def test_final_warning_cannot_close_integrator(self):
        d = self.delivery(self.artifact("abstain", "warn")); d.candidates_ready = True
        tool = self.module.VerifiedSubmit(d)
        self.assertTrue(self.submit(tool, 0).startswith("Error:"))
        self.assertFalse(tool.turn_submitted); self.assertFalse(d.closed)
        self.assertFalse((self.root / "accepted-final.patch").exists())
        self.assertTrue(d.admission.prepare.await_args.kwargs["final"])

    def test_final_pass_preserves_frozen_sha(self):
        d = self.delivery(self.artifact("pass", "pass")); d.candidates_ready = True
        tool = self.module.VerifiedSubmit(d)
        self.assertTrue(self.submit(tool, 0).startswith("Submitted")); self.assertTrue(d.closed)
        self.assertEqual(sha((self.root / "accepted-final.patch").read_bytes()), d.closed_patch_sha256)
        record = d.record("ignored", False, self.root / "accepted-final.patch")
        self.assertTrue(record["final_capture_matches_verification"])


if __name__ == "__main__":
    unittest.main()
