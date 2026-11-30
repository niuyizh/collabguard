"""Deterministic V2 policy. No OpenCollab imports and no model requests."""
from __future__ import annotations

import ast
import re
from dataclasses import asdict
from pathlib import PurePosixPath


def normalize_dispatch_writes(host, sender, role, scope, revision, writes):
    """Narrow coarse file declarations only to host-owned mandatory symbols.

    This is valid ONLY when the host's frozen public brief is authoritative and
    free-form notes are not delivered to Coders (StagedDispatch). It is not a
    semantic validation of arbitrary natural-language instructions. Exact peer
    claims, identity mistakes, and dependency declarations are never rewritten.
    """
    if (sender != host.integrator_aid or role not in host.roles or role == "integrator"
            or scope != host.scopes.get(role)
            or revision != host.role_revisions.get(role, host.revision)):
        return writes, []
    result, changes = [], []
    required = host.required_writes.get(role, ())
    for claim in writes:
        registered = tuple(w for w in required if w.path == claim.path and w.kind in {"definition", "export"}
                           and host.owners.get(w) == role)
        # Never replace a file owned as a whole by someone else.
        file_owner = host.owners.get(claim)
        if claim.kind == "file" and registered and file_owner in (None, role):
            if any(resource.kind == "file" and resource.path == claim.path and owner != role
                   for resource, owner in host.owners.items()):
                result.append(claim)
                continue
            result.extend(registered)
            changes.append({"code": "host_owned_symbol_granularity", "before": asdict(claim),
                            "after": [asdict(w) for w in registered]})
        else:
            result.append(claim)
    return tuple(dict.fromkeys(result)), changes


def discover_test_paths(added):
    """Only new conventional Python test files; never discover config files."""
    result = []
    for value in sorted(added):
        p = PurePosixPath(value)
        if (len(p.parts) >= 2 and p.parts[0] == "tests" and ".." not in p.parts
                and p.as_posix() == value and not any(c in value for c in ("\\", ":", "\n", "\r"))
                and p.suffix == ".py" and (p.name.startswith("test_") or p.name.endswith("_test.py"))):
            result.append(value)
    return result


def related_test_nodes(source, owned, package):
    """Conservative static hint, not a coverage or semantic correctness proof."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, TypeError):
        return []
    aliases = set(owned)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and (
                node.module == package or node.module.startswith(package + ".")):
            aliases.update(item.asname or item.name for item in node.names if item.name in owned)

    def references(fn):
        return any((isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in aliases)
                   or (isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load) and n.attr in owned)
                   for stmt in fn.body for n in ast.walk(stmt))

    def is_test(fn):
        return isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name.startswith("test_") and references(fn)

    targets = []
    for node in tree.body:
        if is_test(node):
            targets.append(node.name)
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            targets.extend(node.name + "::" + fn.name for fn in node.body if is_test(fn))
    return targets


def pytest_has_passes(output):
    # In addition to exit 0: a skipped-only or deselected-only run is not evidence.
    return bool(re.search(r"\b[1-9]\d* passed\b", output))


SOFT_CODES = frozenset({"optional_feature_evidence_missing", "optional_focused_tests_inconclusive"})


def intervention_action(findings, *, final=False):
    """Pass/Block/Warn, preserving the original verification status.

    NORMALIZE is handled at dispatch or by the existing deterministic patch
    cleanup. Unknown infrastructure/scope/snapshot issues are not soft warnings.
    A final candidate must never receive a warning-as-acceptance shortcut.
    """
    if any(item.get("verdict") == "violation" for item in findings):
        return "block"
    unknown = [item for item in findings if item.get("verdict") == "abstain"]
    if not unknown:
        return "pass"
    if not final and all(item.get("code") in SOFT_CODES for item in unknown):
        return "warn"
    return "block"
