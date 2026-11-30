# Third-party sources and licenses

CollabGuard does not relicense OpenCollab, CooperBench, Dirty Equals, model
weights, or benchmark data.

| Component | Pinned revision used here | Source | Notes |
| --- | --- | --- | --- |
| OpenCollab | `ba76e26005feb852916ce95cd7c4ade77b5dbdf1` for experiments; `0d041faca476124d27f9e1d8ce9090decbfc166b` for the current Qwen mock reproduction | https://github.com/RISE-X-Lab/OpenCollab | Follow the license in the upstream checkout. |
| CooperBench | `63b9d44d9f39a02fccf5bf0052db48a917a011fd` | https://github.com/cooperbench/CooperBench | Task definitions and evaluation patches retain the upstream license and terms. |
| Dirty Equals | `593bcccf738ab8b724d7cb860881d74344171f5f` | https://github.com/samuelcolvin/dirty-equals | Used as the task-43 target repository. |
| Qwen3.5-27B | model deployment used in the historical compatibility test | https://huggingface.co/Qwen/Qwen3.5-27B | No model weights are included. |
| DeepSeek API | `deepseek-flash` service alias used by archived runs | https://api-docs.deepseek.com/ | No credentials or raw account data are included. |

The repository currently has no blanket license covering third-party material.
Choose a license for the project-authored code before publication and keep the
third-party notices intact.

