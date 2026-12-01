#!/usr/bin/env python3
"""Redact machine-specific paths and credentials from public artifacts.

The source experiment archive is never modified.  For every changed UTF-8 file,
the script records the pre-redaction and post-redaction SHA-256 digests.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path


DEFAULT_REPLACEMENTS = (
    (re.compile(r"/mnt/[a-z]/code/opencollab-local-work/OpenCollab", re.I), "<OPENCOLLAB_ROOT>", "opencollab_root"),
    (re.compile(r"/mnt/[a-z]/code/opencollab-local-work/CooperBench", re.I), "<COOPERBENCH_ROOT>", "cooperbench_root"),
    (re.compile(r"[A-Za-z]:\\code\\opencollab-local-work\\OpenCollab", re.I), "<OPENCOLLAB_ROOT>", "opencollab_root"),
    (re.compile(r"[A-Za-z]:/code/opencollab-local-work/OpenCollab", re.I), "<OPENCOLLAB_ROOT>", "opencollab_root"),
    (re.compile(r"[A-Za-z]:\\Users\\[A-Za-z0-9._-]+", re.I), "<USER_HOME>", "user_home"),
    (re.compile(r"[A-Za-z]:/Users/[A-Za-z0-9._-]+", re.I), "<USER_HOME>", "user_home"),
    (re.compile(r"/home/[A-Za-z0-9._-]+"), "<USER_HOME>", "user_home"),
    (re.compile(r"/nfs-data[0-9]*/[A-Za-z0-9._-]+"), "<SERVER_HOME>", "server_home"),
    # Historical `ls -la` snippets can truncate the account owner even after
    # the surrounding absolute path has already been redacted.
    (re.compile(r"\bniuyizh[A-Za-z0-9._-]*\b", re.I), "<USER>", "user_identity"),
    (re.compile(r"(?i)(authorization\s*:\s*bearer\s+)[A-Za-z0-9._-]{8,}"), r"\1<REDACTED>", "bearer_token"),
    (re.compile(r"(?i)((?:api[_-]?key|access[_-]?token|secret)\s*[=:]\s*[\"']?)(?!<REDACTED>|<YOUR_)[^\s\"']{8,}"), r"\1<REDACTED>", "credential"),
)

SKIP_SUFFIXES = {
    ".7z",
    ".docx",
    ".gif",
    ".gz",
    ".jpeg",
    ".jpg",
    ".pdf",
    ".png",
    ".pyc",
    ".tar",
    ".webp",
    ".xlsx",
    ".zip",
}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("docs/public-redaction-manifest.json"),
    )
    args = parser.parse_args()
    root = args.root.resolve()
    manifest_path = args.manifest
    if not manifest_path.is_absolute():
        manifest_path = root / manifest_path

    existing: dict[str, dict[str, object]] = {}
    if manifest_path.exists():
        previous = json.loads(manifest_path.read_text(encoding="utf-8"))
        existing = {record["path"]: record for record in previous.get("records", [])}
        for record in existing.values():
            old_counts = record.get("replacement_counts") or {}
            record["replacement_counts"] = {"machine_specific_path": sum(old_counts.values())}
    records: list[dict[str, object]] = []
    for path in sorted(root.rglob("*")):
        if (
            not path.is_file()
            or ".git" in path.parts
            or "archive" in path.parts
            or path in {manifest_path, Path(__file__).resolve()}
        ):
            continue
        if path.suffix.lower() in SKIP_SUFFIXES:
            continue
        original = path.read_bytes()
        try:
            text = original.decode("utf-8")
        except UnicodeDecodeError:
            continue
        counts: dict[str, int] = {}
        redacted = text
        identities = set(re.findall(r"/(?:home|nfs-data[0-9]*)/([A-Za-z0-9._-]+)", text))
        for pattern, replacement, label in DEFAULT_REPLACEMENTS:
            redacted, count = pattern.subn(lambda _match: replacement, redacted)
            if count:
                counts[label] = counts.get(label, 0) + count
        for identity in identities:
            # Some trajectory snippets truncate an owner name mid-token.  Once
            # an identity is learned from a path in the same file, redact its
            # unambiguous prefixes as well as the full token.
            aliases = {identity[:length] for length in range(6, len(identity) + 1)}
            for alias in sorted(aliases, key=len, reverse=True):
                redacted, count = re.subn(rf"\b{re.escape(alias)}\b", "<USER>", redacted)
                if count:
                    counts["username"] = counts.get("username", 0) + count
        relative = path.relative_to(root).as_posix()
        if redacted == text:
            previous = existing.get(relative)
            if previous and previous.get("public_sha256") == sha256(original):
                records.append(previous)
            continue
        public = redacted.encode("utf-8")
        path.write_bytes(public)
        records.append(
            {
                "path": relative,
                "source_sha256": sha256(original),
                "public_sha256": sha256(public),
                "replacement_counts": counts,
            }
        )

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "schema": "collabguard.public_redaction.v1",
                "scope": "machine-specific paths, user identities, and credential-shaped values",
                "files_changed": len(records),
                "records": records,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"redacted {len(records)} files; manifest={manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
