# Third-party sources and licenses

Project-authored CollabGuard code is licensed under MulanPSL-2.0. That license
does not replace the licenses of OpenCollab, CooperBench, Dirty Equals, model
services, or benchmark-derived artifacts.

| Component | Pinned revision used here | Source | Notes |
| --- | --- | --- | --- |
| OpenCollab | `ba76e26005feb852916ce95cd7c4ade77b5dbdf1` for experiments; `0d041faca476124d27f9e1d8ce9090decbfc166b` for the Qwen mock reproduction | https://github.com/RISE-X-Lab/OpenCollab | Upstream currently uses MulanPSL-2.0. Prototype patches and adapted snippets retain upstream notices; see `third_party/notices/OpenCollab-NOTICE.txt`. |
| CooperBench | `63b9d44d9f39a02fccf5bf0052db48a917a011fd` | https://github.com/cooperbench/CooperBench | The upstream `pyproject.toml` declares MIT and the dataset card declares MIT. Task text and evaluator-derived records remain benchmark material. |
| Dirty Equals | `593bcccf738ab8b724d7cb860881d74344171f5f` | https://github.com/samuelcolvin/dirty-equals | MIT; copyright Samuel Colvin. Candidate patches are diffs against this repository. The notice is preserved in `third_party/licenses/dirty-equals-MIT.txt`. |
| Qwen3.5-27B | model deployment used in the historical compatibility test | https://huggingface.co/Qwen/Qwen3.5-27B | No model weights are included. |
| DeepSeek API | `deepseek-flash` service alias used by archived runs | https://api-docs.deepseek.com/ | No credentials or raw account data are included. |

No OpenCollab or CooperBench checkout, model weights, Docker image, or hidden
test patch is redistributed here. Dependencies installed from upstream retain
their own licenses. If a third-party artifact conflicts with the project-level
LICENSE, the third-party license governs that artifact.

