# Patch inventory

| File | Base | Purpose | Status |
| --- | --- | --- | --- |
| `qwen-provider-prototype.patch` | OpenCollab `0d041faca476124d27f9e1d8ce9090decbfc166b` | Fold eligible leading Team system fragments at the provider boundary | Prototype; clean reverse-check confirms it is applied in the independent validation checkout; 73 targeted tests recorded |
| `selective-guard-v2-overlay.diff` | project `scripts/*.py` before the V2 overlay | Shows the project-level Selective Guard changes | Experiment artifact, not an upstream OpenCollab patch |
| `historical-opencollab-worktree.patch` | OpenCollab `ba76e26005feb852916ce95cd7c4ade77b5dbdf1` | Frozen framework worktree used by the initial campaign | Historical provenance only; includes more than the Qwen compatibility change and is not proposed for upstream application |

The current project implementation is stored directly under `scripts/` and
`scripts/selective_v2/`. The V2 diff is kept to show how the overlay differs
from the earlier project scripts without rewriting the frozen source archive.

