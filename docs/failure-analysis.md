# Failure analysis

Failures are assigned to the earliest stage supported by concrete trajectory,
patch, or evaluator evidence. A final stop reason is recorded separately from
the root cause.

## Stages

1. **Local implementation**: a Coder or single agent does not implement the
   required semantics or public interface.
2. **Dispatch and communication**: the formal assignment contains overlapping
   ownership, an unready dependency, or a false interface assumption.
3. **Candidate delivery**: useful work exists but is not exported, is rejected,
   or is lost when a role exhausts budget.
4. **Integration**: applying or merging candidates drops one feature, creates a
   conflict, or preserves a temporary substitute over the real implementation.
5. **Acceptance mismatch**: public delivery checks and official feature
   correctness disagree.
6. **Infrastructure or stopping**: API connection failure, role-token exhaustion,
   step limit, or repeated unproductive tool batches ends the run.

## Confirmed examples

- Hash–Regex Team r3 propagated an unverified cross-role export convention to
  both Coders. Both encountered `ImportError` and spent extra tool calls on
  workarounds and retesting.
- Three historical Team runs edited an existing protected test file, preventing
  the official test patch from applying. Removing only those edits restored
  evaluation startup; four of six feature suites then passed.
- Selective IP–URL repeatedly attempted conflicting patch operations. The run
  stopped after three unproductive tool batches and the final artifact omitted
  available Coder work.
- Strict IP–Color passed both official suites but had no accepted final delivery.
- Strict Phone–Card had an accepted delivery but failed the Card suite during
  collection.
- Baseline IP–URL in the new-budget campaign ended with an API connection error.

Detailed evidence remains in the archived trajectories and result files linked
from [experiments/results.csv](../experiments/results.csv).

The 17-slot stage-attribution audit and Figure 06 cover only the original
15-run Baseline/Strict/Selective screening batch. R2 and R3 were added to the
aggregate outcome tables, but were not retroactively assigned to those detailed
failure categories. No new stage-attribution claim is made for them.

