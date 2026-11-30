# Environment and versions

## Experiment checkout

| Component | Version / identity |
| --- | --- |
| OpenCollab experiment checkout | `ba76e26005feb852916ce95cd7c4ade77b5dbdf1` plus the archived project overlay |
| CooperBench | `63b9d44d9f39a02fccf5bf0052db48a917a011fd` |
| Dirty Equals baseline | `593bcccf738ab8b724d7cb860881d74344171f5f` |
| Docker image | `sha256:a46ada7ecc1c2fd6fe16ba938974e2168627e734fa9a843eae7f2c0517db7077` for the latest campaign |
| Online model alias | `deepseek-flash` |
| Thinking mode | disabled for the DeepSeek campaigns |
| Host environment | WSL2 Ubuntu with Docker Desktop |

Per-run result files contain the exact image, base commit, model alias, limits,
status, use, duration, and evaluator records. The service provider manages the
model behind the alias; the archive does not contain a model-weight checksum.

## Qwen compatibility reproduction

| Component | Version / identity |
| --- | --- |
| Historical real-service OpenCollab | `ba76e26005feb852916ce95cd7c4ade77b5dbdf1`, OpenCollab 0.9.6 |
| Latest mock-reproduction OpenCollab | `0d041faca476124d27f9e1d8ce9090decbfc166b` |
| Model | Qwen3.5-27B served by vLLM 0.30.0 |
| OpenAI SDK | 2.36.0 |
| HTTPX in mock test | 0.28.1 |

The historical HTTP 400/200 evidence and latest Mock API regression are reported
separately. The mock test does not require a model deployment or API key.

## Secrets

Only `.env.example` files are public. Real credentials are loaded from local
environment files ignored by Git. Docker tasks do not receive the host secret
directory, Docker socket, hidden tests, or gold patches.

