# Qwen/vLLM multiple-system-message reproduction

This directory reproduces a Team startup failure against an OpenAI-compatible
endpoint whose chat template accepts a `system` message only at the beginning.
No API key or model deployment is required: the test uses the real OpenAI SDK
with `httpx.MockTransport`.

## Reproduce on the pinned upstream revision

```bash
git clone https://github.com/RISE-X-Lab/OpenCollab.git
cd OpenCollab
git checkout 0d041faca476124d27f9e1d8ce9090decbfc166b
cp <COLLABGUARD>/reproductions/qwen_vllm_system_messages/test_qwen_team_mock_issue.py \
  tests/runtime/
uv sync --locked --extra dev
uv run --locked pytest -q -s tests/runtime/test_qwen_team_mock_issue.py
```

Expected result before the patch: dynamic and prebuilt Team requests contain
`[system, system, system, user]`; the mock endpoint returns HTTP 400.

Apply the request-adapter prototype and rerun the reproduction plus the existing
provider request tests:

```bash
git apply <COLLABGUARD>/reproductions/qwen_vllm_system_messages/qwen-provider-prototype.patch
EXPECT_FOLDED=1 uv run --locked pytest -q -s \
  tests/runtime/test_qwen_team_mock_issue.py \
  tests/runtime/test_llm_provider_requests.py
```

Expected result after the patch: both Team forms send `[system, user]`, receive
HTTP 200, and complete. The patch does not mutate the internal `ContextPlan` and
does not fold named, structured, or later system messages.

## Evidence

- `qwen-redacted-results.json`: historical real-service 400/200 controls and
  latest mock results.
- `qwen-provider-before-after.svg` and `.png`: request-shape diagram.
- `qwen-provider-prototype.patch`: minimal provider-boundary change.
- `ISSUE.md`: copy-ready English Issue draft.

The historical real-service evidence used OpenCollab `ba76e260`, Qwen3.5-27B,
vLLM 0.30.0, and OpenAI SDK 2.36.0. The latest upstream check uses Mock API at
`0d041fa`; these are reported as separate validations.

