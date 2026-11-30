# Final training assessment checklist

| Requirement | Status | Evidence |
| --- | --- | --- |
| Substantive multi-agent project | **Complete** | Three-role architecture and executable workflow in `scripts/selective_v2/`; design in `docs/project-design.md` |
| Explicit goal, input, output, and acceptance | **Complete** | `docs/project-design.md`; separate framework, delivery, and official metrics in `experiments/results.csv` |
| At least five representative tasks | **Complete** | `experiments/tasks.json`; five two-feature tasks |
| Single-agent or default baseline | **Complete** | 15 Single and 15 Team runs in `results/online/initial-single-vs-team/` |
| Fixed model, task, and budget within comparisons | **Complete** | Frozen manifests and per-run results for both main campaigns |
| At least three independent runs for key stochastic claims | **Partial** | Initial Single/Team has three repeats; Baseline/Strict has one run per task |
| Raw results, trajectories, and failures retained | **Complete** | `results/online/`, `results/offline/`, redaction manifest |
| One framework issue or design limitation with source analysis and minimal reproduction | **Complete locally** | Qwen reproduction and Team design request under `reproductions/`; upstream URLs pending submission |
| At least one implemented and tested improvement | **Complete** | Dispatch Guard, Handoff Recovery, final validation, regression tests, online and offline evidence |
| Commands, environment, and dependencies | **Complete** | root README, `docs/environment.md`, reproduction READMEs |
| Public project repository link | **Not complete** | Local repository prepared at publication stage; no remote created |
| Issue feedback link | **Not complete** | Final drafts prepared; neither Issue has been published |

## Minimum missing experiment

The broad claim that Strict improves over Baseline needs two more independent
runs of both methods on all five tasks under the frozen V2 configuration: 20
online runs total. The prepared R2/R3 manifests in the source archive contain no
results and are not included here. No further mechanism change is needed before
those repeats.

The Team final-delivery feature request already has one paired online repair
chain and fixed-patch replay evidence. It supports the existence and practical
use of the extension point, but not a general accuracy-improvement claim.

