"""Project-local admission, feedback, and audit records for actual handoffs."""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from run_hash_regex_counterfactual import BASE_COMMIT, dump
from verified_handoff_guard import Contract, verify
from selective_guard import intervention_action

from opencollab.patches import patch_entries, split_patch_blocks


class RejectedHandoff(ValueError):
    pass


def digest(value: str | bytes) -> str:
    return hashlib.sha256(value.encode() if isinstance(value, str) else value).hexdigest()


@dataclass(frozen=True)
class PreparedHandoff:
    path: Path
    original: dict[str, Any]
    decision: dict[str, Any]
    removed_paths: tuple[str, ...]

    @property
    def verified(self) -> bool:
        return self.decision["status"] == "pass"

    @property
    def recoverable_for_evaluation(self) -> bool:
        return self.path.stat().st_size > 0 and not any(
            item["code"] in {
                "protected_validation_changed", "patch_could_not_apply", "checker_unavailable", "no_role_contract",
            }
            for item in self.decision["findings"]
        )

    @property
    def forwardable(self) -> bool:
        # Warning is never equivalent to verified acceptance.
        return self.verified or (self.decision["status"] == "abstain"
                                 and self.decision.get("policy_action") == "warn"
                                 and self.recoverable_for_evaluation)

    def record(self) -> dict[str, Any]:
        return {
            "path": str(self.path), "sha256": self.decision["identity"]["candidate_sha256"],
            "original_sha256": self.original["identity"]["candidate_sha256"],
            "verification_key": self.decision["verification_key"], "status": self.decision["status"],
            "removed_paths": list(self.removed_paths), "evaluation_eligible": self.recoverable_for_evaluation,
            **({"policy_action": self.decision["policy_action"]} if "policy_action" in self.decision else {}),
        }


class HandoffAdmission:
    def __init__(self, image_id: str, profiles: dict[str, Contract], root: Path, *, recovery: bool = False,
                 selective: bool = False) -> None:
        self.image_id = image_id
        self.profiles = profiles
        self.root = root
        self.recovery = recovery
        if selective and not recovery:
            raise ValueError("Selective policy requires recovery")
        self.selective = selective
        self.prepared: list[tuple[str, str, PreparedHandoff]] = []
        self.events: list[dict[str, Any]] = []
        self._lock = asyncio.Lock()
        files = (Path(__file__), Path(__file__).with_name("verified_handoff_guard.py"))
        if selective:
            files += (Path(__file__).with_name("selective_guard.py"),)
        self.validator_version = digest(b"".join(path.read_bytes() for path in files))

    @classmethod
    def from_file(cls, image_id: str, contract_file: Path, root: Path, *, recovery: bool = False,
                  selective: bool = False) -> HandoffAdmission:
        profiles = json.loads(contract_file.read_text(encoding="utf-8"))["profiles"]
        return cls(
            image_id,
            {
                name: Contract(
                    **{key: tuple(value) if isinstance(value, list) else value for key, value in body.items()}
                )
                for name, body in profiles.items()
            },
            root,
            recovery=recovery, selective=selective,
        )

    def contract_version(self, role: str) -> str | None:
        contract = self.profiles.get(role)
        if contract is None:
            return None
        data = asdict(contract)
        if data["publish_exports"]:
            data.pop("publish_exports")
        if not data["allowed_validation_edits"]:
            data.pop("allowed_validation_edits")
        return digest(json.dumps(data, sort_keys=True))

    async def check(
        self, role: str, patch: str, route: str, *, final: bool = False, review_source: str | None = None,
    ) -> dict[str, Any]:
        contract = self.profiles.get(role)
        identity = {
            "role": role,
            "candidate_sha256": digest(patch),
            "base_commit": BASE_COMMIT,
            "contract_version": self.contract_version(role),
            "validator_version": self.validator_version,
            "image_id": self.image_id,
        }
        if self.recovery:
            identity.update(
                validation_mode="final" if final else "handoff",
                frozen_review_sha256=digest(review_source) if review_source is not None else None,
            )
        if self.selective:
            identity["intervention_policy"] = "selective-v2"
        key = digest(json.dumps(identity, sort_keys=True))
        async with self._lock:
            record_path = self.root / key / "verification.json"
            cached = record_path.is_file()
            if cached:
                verdict = json.loads(record_path.read_text(encoding="utf-8"))
                if verdict["identity"] != identity:
                    raise RuntimeError("Cached verification identity mismatch")
            else:
                record_path.parent.mkdir(parents=True, exist_ok=True)
                candidate = record_path.parent / "candidate.patch"
                candidate.write_bytes(patch.encode())
                start = time.monotonic()
                detail = None
                if contract and patch.strip():
                    try:
                        options = dict(recovery=True, final=final, review_source=review_source) if self.recovery else {}
                        if self.selective:
                            options["selective"] = True
                        detail = await asyncio.to_thread(
                            verify, self.image_id, candidate, contract, record_path.parent, **options,
                        )
                        if detail.get("candidate_sha256", identity["candidate_sha256"]) != identity["candidate_sha256"]:
                            raise RuntimeError("Validator inspected a different patch")
                    except Exception as exc:
                        detail = {
                            "verdict": "allow_with_abstention",
                            "findings": [
                                {
                                    "check": "infrastructure",
                                    "verdict": "abstain",
                                    "code": "checker_unavailable",
                                    "evidence": type(exc).__name__,
                                }
                            ],
                        }
                if detail is None:
                    empty = not patch.strip()
                    detail = {
                        "verdict": "would_block" if empty else "allow_with_abstention",
                        "findings": [
                            {
                                "check": "snapshot",
                                "verdict": "violation" if empty else "abstain",
                                "code": "empty_candidate" if empty else "no_role_contract",
                            }
                        ],
                    }
                status = {"would_block": "fail", "allow": "pass", "allow_with_abstention": "abstain"}[detail["verdict"]]
                verdict = {
                    "identity": identity,
                    "status": status,
                    "findings": detail["findings"],
                    "elapsed_seconds": round(time.monotonic() - start, 3),
                }
                if self.selective:
                    verdict["policy_action"] = intervention_action(detail["findings"], final=final)
                if self.recovery:
                    verdict["recoverable_paths"] = detail.get("recoverable_paths", [])
                dump(record_path, verdict)
            event = {"route": route, "cached": cached, "verification_key": key, **verdict}
            self.events.append(event)
            dump(self.root / "events.json", self.events)
            return event

    async def prepare(
        self, role: str, patch: str, route: str, *, final: bool = False, review_source: str | None = None,
    ) -> PreparedHandoff:
        if not self.recovery:
            raise ValueError("Validation and recovery is disabled")
        options = dict(final=final, review_source=review_source)
        raw = await self.check(role, patch, route, **options)
        paths = set(raw.get("recoverable_paths", ()))
        removed, retained = set(), []
        if paths:
            for block in split_patch_blocks(patch):
                text = "".join(block)
                entries = patch_entries(text)
                if len(entries) != 1:
                    removed.clear()
                    break
                old, new = entries[0]
                if not {old, new} & paths:
                    retained.append(text)
                elif old in paths and new == old:
                    removed.add(old)
                else:
                    removed.clear()
                    break
        selected = raw
        if paths and removed == paths:
            cleaned = "".join(retained)
            selected = await self.check(role, cleaned, route + ":recovered", **options)
        else:
            removed.clear()
        path = self.root / selected["verification_key"] / "candidate.patch"
        if digest(path.read_bytes()) != selected["identity"]["candidate_sha256"]:
            raise RuntimeError("Archived candidate no longer matches the validation record")
        prepared = PreparedHandoff(path, raw, selected, tuple(sorted(removed)))
        self.prepared.append((role, route, prepared))
        dump(self.root / "recovery.json", [
            {"role": owner, "route": source, **artifact.record()} for owner, source, artifact in self.prepared
        ])
        return prepared

    async def require(self, role: str, patch: str, route: str) -> dict[str, Any]:
        decision = await self.check(role, patch, route)
        if decision["status"] == "fail":
            raise RejectedHandoff(self.feedback(decision))
        return decision

    def feedback(self, decision: dict[str, Any]) -> str:
        lines = ["Handoff rejected by public checks. Verify the failure in your workspace and resubmit the candidate."]
        verdict = "violation"
        if decision.get("policy_action") == "warn":
            lines = ["Optional focused evidence is incomplete. The candidate remains unverified; forward with this evidence for integration."]
            verdict = "abstain"
        elif self.recovery and decision["status"] == "abstain":
            lines = ["The candidate is unverified. Resolve these public-check uncertainties and resubmit if possible."]
            verdict = "abstain"
        for finding in decision["findings"]:
            if finding["verdict"] != verdict:
                continue
            code, evidence = finding["code"], finding.get("evidence")
            if code == "public_export_inconsistent" and isinstance(evidence, Mapping):
                evidence = evidence.get("wildcard_error") or evidence.get("unbound_exports") or evidence
            if finding["check"] == "public_tests" and code == "pytest_exit":
                evidence = self._pytest_feedback(decision["verification_key"], evidence)
            detail = "" if evidence is None else str(evidence)[:550]
            lines.append(f"{finding['check']} ({code}) {detail}")
        role = decision["identity"]["role"]
        module = self.profiles[role].package if role in self.profiles else None
        if module and any(
            finding["check"] == "public_exports" and finding["verdict"] == "violation"
            for finding in decision["findings"]
        ):
            lines.append(f"Reproduce the public export check with python -c 'from {module} import *'.")
        return "\n".join(lines)[:1700]

    def _pytest_feedback(self, key: str, evidence: Any) -> Any:
        log = self.root / key / "public-tests.json"
        try:
            result = json.loads(log.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return evidence
        if not isinstance(result, Mapping):
            return evidence
        output = "\n".join(str(result.get(stream) or "") for stream in ("stdout", "stderr")).splitlines()
        excerpt = [line.strip() for line in output if line.lstrip().startswith(("E ", "FAILED ", "ERROR "))]
        priority = [
            line for line in excerpt
            if any(error in line for error in ("SyntaxError:", "ImportError:", "AssertionError:", "AttributeError:"))
        ]
        details = dict(evidence) if isinstance(evidence, Mapping) else {"evidence": evidence}
        return {
            "command": result.get("command"),
            "public_failure": list(dict.fromkeys(priority + excerpt))[:3],
            **details,
        }
