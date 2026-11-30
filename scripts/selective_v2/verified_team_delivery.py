"""Public acceptance and Git delivery checks inside the Integrator's Docker seat."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from handoff_admission import HandoffAdmission, PreparedHandoff, RejectedHandoff, digest
from run_docker_deepseek_pilot import BASE_COMMIT, _run

from opencollab.adapters._git_patch_bytes import _complete
from opencollab.adapters.tools.submit import MAX_SUMMARY_CHARS, SubmitTool

REVIEW_DRAFT = "/tmp/opencollab_public_acceptance.py"
REVIEW_FROZEN = "/tmp/opencollab_public_acceptance_frozen.py"


class VerifiedDelivery:
    def __init__(
        self, seats: dict[str, Any], run_dir: Path, export_candidate: Any,
        admission: HandoffAdmission | None = None, max_submit_attempts: int | None = None,
    ) -> None:
        self.seats = seats
        self.run_dir = run_dir
        self.export_candidate = export_candidate
        self.admission = admission
        self.dispatch_contract = None
        self.max_submit_attempts = max_submit_attempts
        self.submit_attempts: list[dict[str, Any]] = []
        self.aid_to_role: dict[int, str] = {0: "integrator"}
        self.candidates_ready = False
        self.closed_commit: str | None = None
        self.closed_patch_sha256: str | None = None
        self.missing_submit_reminder = False
        self.review: dict[str, Any] = {"status": "not_prepared"}
        self.notes: list[dict[str, str]] = []
        self.attempts: list[dict[str, Any]] = []
        self.last_failed_candidate: tuple[str, str] | None = None
        self.final_artifact: PreparedHandoff | None = None

    @property
    def recovery(self) -> bool:
        return self.admission is not None and self.admission.recovery

    @property
    def closed(self) -> bool:
        return self.final_artifact is not None if self.recovery else self.closed_commit is not None

    async def prepare_final(self, patch: str, route: str) -> PreparedHandoff:
        review = None
        if self.review["status"] == "frozen":
            source = self.run_dir / "public-acceptance.py"
            if digest(source.read_bytes()) != self.review["sha256"]:
                raise RuntimeError("Frozen public acceptance tests changed after preparation")
            review = source.read_text(encoding="utf-8")
        return await self.admission.prepare("integrator", patch, route, final=True, review_source=review)

    @property
    def lead(self):
        return self.seats["integrator"]

    async def freeze_review(self) -> None:
        checks = await self.lead.exec_cmd(f"test -s {REVIEW_DRAFT} && python -m py_compile {REVIEW_DRAFT}")
        if checks.returncode != 0:
            self.review = {"status": "missing_or_invalid", "detail": (checks.stderr or checks.stdout)[-600:]}
            return
        path = self.run_dir / "public-acceptance.py"
        _run("docker", "cp", f"{self.lead.container_reference}:{REVIEW_DRAFT}", str(path))
        self.review = {"status": "frozen", "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}

    async def protected_test_edits(self, role: str) -> list[str]:
        env = self.seats[role]
        original = _complete(await env.exec_cmd(
            f"git ls-tree -r --name-only -z {BASE_COMMIT} -- tests/",
        ), "list baseline tests")
        changed = _complete(await env.exec_cmd(
            f"git diff --name-only --no-renames -z {BASE_COMMIT} -- tests/",
        ), "list candidate test edits")
        return sorted((set(original.split("\0")) & set(changed.split("\0"))) - {""})

    @staticmethod
    def test_path_feedback(paths: list[str]) -> str:
        return (
            "Existing public test files changed: " + ", ".join(paths[:12])
            + ". Keep their baseline contents and put your added tests into a new feature-specific file."
        )

    async def verify_and_save(self) -> str | None:
        if self.recovery:
            raw = await self.export_candidate(self.lead)
            final = await self.prepare_final(raw, "final_submit")
            self.attempts.append({"role": "integrator", **final.record()})
            if not final.verified:
                return self.admission.feedback(final.decision)
            if raw != await self.export_candidate(self.lead):
                return "Workspace changed while the candidate was checked. Submit the current workspace again."
            # The delivered patch is the frozen, verified artifact. The original seat remains auditable.
            final_path = self.run_dir / "accepted-final.patch"
            final_path.write_bytes(final.path.read_bytes())
            if digest(final_path.read_bytes()) != final.decision["identity"]["candidate_sha256"]:
                raise RuntimeError("Final delivery differs from the verified patch")
            self.final_artifact = final
            self.closed_patch_sha256 = final.decision["identity"]["candidate_sha256"]
            return None
        state = await self.lead.exec_cmd(
            'test -z "$(git ls-files -u)" && test ! -e "$(git rev-parse --git-path CHERRY_PICK_HEAD)" '
            '&& test ! -e "$(git rev-parse --git-path MERGE_HEAD)"',
        )
        if state.returncode != 0:
            return "Finish the pending merge or cherry-pick before submitting."
        paths = await self.protected_test_edits("integrator")
        if paths:
            return self.test_path_feedback(paths)
        before = await self.export_candidate(self.lead)
        if not before.strip():
            return "The candidate is empty. Integrate both feature candidates before submitting."
        candidate_sha256 = hashlib.sha256(before.encode()).hexdigest()
        if self.last_failed_candidate and self.last_failed_candidate[0] == candidate_sha256:
            return "The candidate has not changed since this check failed. " + self.last_failed_candidate[1]

        command = (
            'cd /workspace && cache_dir=$(mktemp -d) && PYTHONPYCACHEPREFIX="$cache_dir" '
            "PYTHONPATH=/workspace PYTHONDONTWRITEBYTECODE=1 "
            "python -m pytest -q -p no:cacheprovider tests"
        )
        if self.review["status"] == "frozen":
            _run("docker", "cp", str(self.run_dir / "public-acceptance.py"),
                 f"{self.lead.container_reference}:{REVIEW_FROZEN}")
            command += f" {REVIEW_FROZEN}"
        checked = await self.lead.exec_cmd(command, timeout=120)
        check_index = len(self.attempts) + 1
        log = {"command": command, "exit_code": checked.returncode, "stdout": checked.stdout, "stderr": checked.stderr}
        (self.run_dir / f"public-verification-{check_index}.json").write_text(
            json.dumps(log, indent=2) + "\n", encoding="utf-8",
        )
        self.attempts.append({"role": "integrator", "check": check_index, "exit_code": checked.returncode})
        if checked.returncode != 0:
            failure = "Public verification failed. Fix the first reproducible failure and submit again.\n" + (
                checked.stdout + "\n" + checked.stderr
            )[-1600:]
            self.last_failed_candidate = candidate_sha256, failure
            return failure
        if before != await self.export_candidate(self.lead):
            return "The working tree changed while tests ran. Restore the intended candidate and submit again."

        _complete(await self.lead.exec_cmd(
            'if test -n "$(git status --porcelain)"; then git add -A && '
            'git -c user.name="OpenCollab Team" -c user.email="team@opencollab.invalid" '
            '-c core.hooksPath=/dev/null commit -qm "Integrate verified feature candidates"; fi',
        ), "save verified team candidate")
        head = _complete(await self.lead.exec_cmd("git rev-parse HEAD"), "read verified HEAD").strip()
        clean = _complete(await self.lead.exec_cmd("git status --porcelain"), "check verified HEAD").strip()
        if clean or head == BASE_COMMIT or before != await self.export_candidate(self.lead):
            return "The committed workspace did not match the verified candidate. Check Git status and submit again."
        self.closed_commit = head
        self.closed_patch_sha256 = candidate_sha256
        return None

    def record(self, head: str, clean: bool, patch: Path) -> dict[str, Any]:
        stable = (
            self.closed_commit is not None and head == self.closed_commit and clean and patch.is_file()
            and hashlib.sha256(patch.read_bytes()).hexdigest() == self.closed_patch_sha256
        )
        result = {
            "review": self.review, "attempts": self.attempts, "saved_commit": self.closed_commit,
            "final_capture_matches_verification": stable, "buffered_notes": self.notes,
        }
        if getattr(self.admission, "selective", False) or getattr(self, "audit_submit_attempts", False):
            result["coder_submit_attempts"] = self.submit_attempts
            result["coder_submit_cap"] = self.max_submit_attempts
        if self.recovery:
            result["accepted_artifact"] = self.final_artifact.record() if self.final_artifact else None
            result["final_capture_matches_verification"] = bool(
                self.final_artifact and patch.is_file() and digest(patch.read_bytes()) == self.closed_patch_sha256
            )
        return result


class VerifiedSubmit(SubmitTool):
    description = SubmitTool.description + (
        " During final integration, submit promptly once both candidates are merged. "
        "The host runs the public tests and commits a passing tree as part of this call."
    )
    default_timeout = 240.0

    def __init__(self, delivery: VerifiedDelivery) -> None:
        super().__init__()
        self.delivery = delivery
        self.default_timeout = 360.0 if delivery.recovery else type(self).default_timeout

    async def execute_with_runtime(self, params: dict[str, Any], runtime: Any) -> str:
        summary = params.get("summary")
        if not isinstance(summary, str) or not summary.strip() or len(summary) > MAX_SUMMARY_CHARS:
            return await super().execute_with_runtime(params, runtime)
        self.turn_submitted = False
        self.submitted_summary = None
        role = self.delivery.aid_to_role.get(runtime.aid)
        if role == "integrator" and self.delivery.dispatch_contract and not self.delivery.dispatch_contract.sealed:
            missing = self.delivery.dispatch_contract.missing()
            if missing:
                return "Error: stage validated dispatch_task assignments before submit for " + ", ".join(missing)
        if role == "integrator" and self.delivery.candidates_ready:
            problem = await self.delivery.verify_and_save()
            if problem:
                self.delivery.attempts.append({"role": role, "rejected": problem.splitlines()[0]})
                return "Error: " + problem
        elif role is not None and role != "integrator":
            attempt = {"role": role, "status": "pending"}
            if self.delivery.max_submit_attempts is not None:
                used = sum(item["role"] == role and item["status"] != "limit" for item in self.delivery.submit_attempts)
                if used >= self.delivery.max_submit_attempts:
                    self.delivery.submit_attempts.append({**attempt, "status": "limit"})
                    return "Error: The submission and one resubmission have been used."
            if self.delivery.admission is not None or self.delivery.max_submit_attempts is not None:
                self.delivery.submit_attempts.append(attempt)
            if self.delivery.recovery:
                patch = await self.delivery.export_candidate(self.delivery.seats[role])
                prepared = await self.delivery.admission.prepare(role, patch, "submit")
                attempt.update(prepared.record())
                if not prepared.verified:
                    if not (getattr(self.delivery.admission, "selective", False)
                            and prepared.forwardable):
                        return "Error: " + self.delivery.admission.feedback(prepared.decision)
                    # A soft warning may end a Coder turn; it is NOT verification.
                    # StagedTeam.settle_recovery still archives/transfers the patch.
                    receipt = await super().execute_with_runtime(params, runtime)
                    attempt["turn_outcome"] = "submitted_unverified" if self.turn_submitted else "not_submitted"
                    return receipt + ("\nCandidate remains UNVERIFIED; the host inventory will carry its public evidence."
                                      if self.turn_submitted else "")
            else:
                paths = await self.delivery.protected_test_edits(role)
                if paths:
                    attempt["status"] = "protected_paths"
                    self.delivery.attempts.append({"role": role, "protected_test_paths": paths})
                    return "Error: " + self.delivery.test_path_feedback(paths)
                if self.delivery.admission is not None:
                    patch = await self.delivery.export_candidate(self.delivery.seats[role])
                    try:
                        await self.delivery.admission.require(role, patch, "submit")
                    except RejectedHandoff as rejected:
                        attempt["status"] = "guard_rejected"
                        return "Error: " + str(rejected)
            if self.delivery.recovery and getattr(self.delivery.admission, "selective", False):
                # Keep the verifier's pass/abstain/fail distinct from submission.
                receipt = await super().execute_with_runtime(params, runtime)
                attempt["turn_outcome"] = "submitted_verified" if self.turn_submitted else "not_submitted"
                return receipt
            attempt["status"] = "accepted"
        receipt = await super().execute_with_runtime(params, runtime)
        if self.delivery.recovery and role == "integrator" and self.delivery.final_artifact:
            return receipt + "\nFinal delivery is the verified frozen patch " + self.delivery.closed_patch_sha256
        return receipt
