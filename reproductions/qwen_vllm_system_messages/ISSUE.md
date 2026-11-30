# Suggested title

Team requests fail with Qwen/vLLM when startup context contains multiple system messages

> Copy the fields below into OpenCollab's **Bug report** form. The headings follow
> `.github/ISSUE_TEMPLATE/bug_report.yml` in the order shown by GitHub.

## What happened?

The first model request from a Python SDK Team failed against Qwen3.5-27B served by vLLM:

```text
HTTP 400
System message must be at the beginning.
```

The outgoing request contained three leading `system` messages followed by the user message. The three messages came from the Team role identity, team context, and project context. OpenCollab keeps these sources separate in `ContextPlan.startup_system_messages()`, and the OpenAI-compatible provider forwards them as separate messages.

The Qwen/vLLM chat template used by this endpoint accepts the startup instruction as one leading system message. As a result, a normal Team startup request is rejected before generation begins.

I expected the provider integration to offer a compatibility path for OpenAI-compatible endpoints with this constraint. In a prototype, `_normalize_request_messages()` folds only contiguous leading, unnamed, plain-text system messages into one provider-facing message. OpenCollab's internal context sources remain separate. With that change, the same real endpoint returned HTTP 200.

The prototype is intentionally opt-in or route-specific because providers that already support multiple system messages may rely on the original boundaries.

## Steps to reproduce

The repository reproduction uses a local Mock API and the real OpenAI SDK request path. It covers both dynamically created and prebuilt Teams, and does not require an API key or a deployed Qwen model.

Reproduction directory:

https://github.com/<owner>/collabguard/tree/main/reproductions/qwen_vllm_system_messages

```bash
git clone https://github.com/RISE-X-Lab/OpenCollab.git
cd OpenCollab
git checkout 0d041faca476124d27f9e1d8ce9090decbfc166b

cp <COLLABGUARD>/reproductions/qwen_vllm_system_messages/test_qwen_team_mock_issue.py tests/runtime/
uv sync --locked --extra dev
uv run --locked pytest -q -s tests/runtime/test_qwen_team_mock_issue.py
```

Without the prototype, both Team forms send:

```text
[system, system, system, user] -> HTTP 400
```

Apply the prototype and rerun:

```bash
git apply <COLLABGUARD>/reproductions/qwen_vllm_system_messages/qwen-provider-prototype.patch
EXPECT_FOLDED=1 uv run --locked pytest -q -s \
  tests/runtime/test_qwen_team_mock_issue.py \
  tests/runtime/test_llm_provider_requests.py
```

The provider-facing request is then:

```text
[system, user] -> HTTP 200
```

The unpatched reproduction passes six assertions that confirm the rejected request shape. After applying the prototype, the reproduction and the existing provider request suite pass 73 tests.

Historical real-endpoint evidence is included separately in the reproduction directory. On that endpoint, requests with two or three leading system messages failed 3/3 times; folding them into one succeeded 3/3 times. The real-endpoint result was recorded on `ba76e260`; the current deterministic Mock API reproduction was run on `0d041fa`.

## Orchestration mode

Team

## Interface

Python SDK

## Model & provider

Qwen3.5-27B served by vLLM 0.30.0 through its OpenAI-compatible Chat Completions API

## Relevant logs

```text
# Historical real endpoint, unmodified provider request
request roles: [system, system, system, user]
HTTP 400
System message must be at the beginning.

# Historical real endpoint, provider-folded request
request roles: [system, user]
HTTP 200

# Current upstream Mock API reproduction
unpatched: 6 passed
patched reproduction plus provider request suite: 73 passed
```

All endpoint addresses, request identifiers, and credentials have been removed. The Mock API reproduction contains no secrets.

## OpenCollab version / commit

`0.9.6` / `ba76e26005feb852916ce95cd7c4ade77b5dbdf1` for the historical real-endpoint result; `0d041faca476124d27f9e1d8ce9090decbfc166b` for the current Mock API reproduction
