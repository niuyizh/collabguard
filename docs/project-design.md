# Project design

## Goal, input, output, and acceptance

The project takes one CooperBench task containing two public feature requests.
Its output is a Git patch against the pinned Dirty Equals baseline. A run is
reported on three independent axes:

1. framework completion;
2. candidate delivery status;
3. official CooperBench feature results.

End-to-end success requires both official features to pass and the run to meet
the delivery criterion defined by that campaign. A candidate that passes the
official evaluator but was never accepted is reported as functionally correct
but not a valid delivery.

## Roles

- **Integrator** reads the two-feature task, assigns work, receives candidate
  patches, resolves conflicts, runs public checks, and produces the final patch.
- **Coder A** owns the first feature and works in an isolated Docker workspace.
- **Coder B** owns the second feature in a separate Docker workspace.

The Team is useful only if the features can be developed locally and combined
without losing interface or integration information. The single-agent arm is
the matched baseline.

## Collaboration flow

Formal dispatch can be staged as a structured contract. The project-level
validator checks declared writes, workspace scope, and dependency readiness
before the message is placed in a Coder inbox. Ordinary discussion remains
possible after dispatch but does not silently change the sealed contract.

Coder candidates are transferred as Git patches. Handoff validation records the
patch SHA, baseline, contract version, validator version, and runtime identity.
Rejected candidates remain available for audit. If the failure is deterministic
and repairable under the public contract—such as an unauthorized edit to an
existing protected test—the recovery path can produce a cleaned candidate and
revalidate it without changing feature source.

At final delivery, an optional application check runs on a frozen Integrator
candidate. Failure evidence can be returned to the same Integrator while budget
remains. Official CooperBench feature tests are not part of this feedback loop.

## Method variants

| Method | Dispatch contract | Coder handoff recovery | Final validation | Selective normalization / WARN forwarding |
| --- | --- | --- | --- | --- |
| Single | n/a | n/a | campaign-specific baseline capture | no |
| Team / Baseline | host dispatch only | no | candidate capture, no Strict recovery | no |
| Dispatch Only | yes | no | common base delivery path | no |
| Handoff Recovery Only | no | yes | verified delivery path | no |
| Strict / Combined | yes | yes | yes | no |
| Selective | yes | yes | yes | yes |

The exact flags and frozen commands are stored in each campaign manifest.

