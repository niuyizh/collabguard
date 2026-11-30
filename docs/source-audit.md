# Source-project audit

## Authoritative source

The source project was audited in an OpenCollab checkout at
`ba76e26005feb852916ce95cd7c4ade77b5dbdf1`. The checkout was detached and
dirty: OpenCollab adapter and message files, test configuration, and provider
tests had local changes; `projects/qwen_cooperbench_lab/` was untracked as a
whole. No project commit was found in the source repository history. Frozen
campaign files, SHA-256 records, patches, and raw result artifacts are therefore
the available version identities for the project code.

The public repository was created as a separate Git working tree. The source
checkout and all historical experiment records remain unchanged.

## Runtime entry points

| Purpose | Entry point | Main dependencies |
| --- | --- | --- |
| Initial matched Single/Team campaign | `scripts/run_docker_deepseek_campaign.py` | OpenCollab SDK, Docker, CooperBench task data |
| Single bounded pilot and evaluator | `scripts/run_docker_deepseek_pilot.py` | OpenCollab, Dirty Equals image, CooperBench tests |
| Three-role Team runner | `scripts/run_docker_deepseek_team.py` | role-isolated Docker seats, host patch transfer |
| Strict/Selective V2 campaign | `scripts/selective_v2/run_docker_deepseek_team_campaign.py` | StagedDispatch, HandoffAdmission, VerifiedSubmit |
| Rebuild normalized results | `scripts/build_results_index.py` | Python standard library and archived JSON/JSONL |
| Oracle and recovery replay | `scripts/replay_oracle_integration.py` | Docker and fixed historical patches |
| Strict final-delivery replay | `scripts/audit_strict_final_delivery.py` | Docker, frozen candidate snapshots, official evaluator |
| Public-repository checks | `scripts/check_public_repo.py` | Python standard library |

## Formal experiment content

The public archive includes completed campaigns listed in
`experiments/inventory.csv`, their manifests, run results, trajectories or role
sessions, candidate patches, and evaluator outputs. The main online comparisons
are `initial-single-vs-team` and `five-task-selective-guard-v2`. Historical Qwen,
early native screens, Hash–Regex ablations, and short interventions are retained
with separate labels.

Offline replays are stored under `results/offline/`. They use fixed patches and
zero model calls. They are evidence about artifacts and mechanisms, not extra
independent samples.

## Local-only material

The following source-project content is not a public Git candidate:

- `configs/deepseek.local.env`;
- `workspaces/`, mutable target checkouts, caches, and virtual environments;
- debug-only `formal20`, `repair-task43`, `smoke`, and temporary task-audit
  directories that were not designated as final experiments;
- incomplete R2/R3 campaign plans with no run results;
- duplicate ZIP attachments and the review bundle;
- working-note documents whose relative links target the original OpenCollab
  tree.

The copied working notes remain in the ignored local `archive/`; the source
project remains the authoritative copy.

## API, Mock, and replay evidence

- **Independent online run:** a model generated actions in a fresh run and the
  resulting patch was evaluated.
- **Historical real API compatibility check:** the same Qwen/vLLM service was
  called with unfolded and folded system messages; 400/200 results were saved.
- **Mock API regression:** the real OpenAI SDK request path targets
  `httpx.MockTransport`; no model is contacted.
- **Offline replay:** an already frozen patch is applied and tested in a clean
  Docker environment; no model response is generated.
- **Intermediate candidate evaluation:** a patch from inside one trajectory is
  evaluated counterfactually and is not counted as a new run.

