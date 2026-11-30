"""Offline HTTP and context repro for strict Chat Completions templates."""

import json
import os
from copy import deepcopy
from pathlib import Path

import httpx
import openai
import pytest

from opencollab import OpenCollab
from opencollab.adapters.llm.openai_provider import _build_request_kwargs
from opencollab.domain.context import ContextLayer, ContextPlan, ContextPosition, ContextSource

EXPECT_FOLDED = os.environ.get("EXPECT_FOLDED") == "1"


@pytest.mark.asyncio
@pytest.mark.parametrize("prebuilt", [False, True])
async def test_team_against_strict_mock(tmp_path, monkeypatch, prebuilt):
    requests = []
    client_type = openai.AsyncOpenAI

    def mock_endpoint(request):
        assert str(request.url) == "https://strict-template.invalid/v1/chat/completions"
        body = json.loads(request.content)
        messages = body["messages"]
        roles = [m["role"] for m in messages]
        assert all("_ctx" not in m for m in messages)
        status = 400 if any(role == "system" for role in roles[1:]) else 200
        requests.append((status, roles))
        if status == 400:
            return httpx.Response(400, json={
                "error": {"message": "System message must be at the beginning.", "type": "invalid_request_error"},
            })
        return httpx.Response(200, json={
            "id": "mock-1", "object": "chat.completion", "created": 0, "model": body["model"],
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "OK"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 1, "total_tokens": 11},
        })

    clients = []

    def create_client(**kwargs):
        assert kwargs["base_url"] == "https://strict-template.invalid/v1"
        client = client_type(**kwargs, http_client=httpx.AsyncClient(transport=httpx.MockTransport(mock_endpoint)))
        clients.append(client)
        return client

    monkeypatch.setattr(openai, "AsyncOpenAI", create_client)
    (tmp_path / "AGENTS.md").write_text("Project context fixture.\n", encoding="utf-8")
    example = Path(__file__).resolve().parents[2] / "examples" / "team-issue" / "team.yaml"
    if prebuilt:
        # The official example uses dynamic spawn. A prebuilt topology needs message_agent.
        prebuilt_team = tmp_path / "prebuilt.yaml"
        prebuilt_team.write_text(
            example.read_text(encoding="utf-8").replace("file_read, spawn_agent", "file_read, message_agent"),
            encoding="utf-8",
        )
        example = prebuilt_team
    sdk = OpenCollab(
        tmp_path, model="Qwen3.5-27B", provider="openai", api_key="test-key",
        base_url="https://strict-template.invalid/v1",
        config={"wire_protocol": "chat_completions", "llm_max_retries": 0},
    )
    try:
        result = await sdk.team("Reply OK.", config=example, prebuild_team=prebuilt, use_worktrees=False, max_steps=1)
    finally:
        for client in clients:
            await client.close()
    print(f"prebuilt={prebuilt}: HTTP and wire roles: {requests}. Run status: {result.status}")
    if EXPECT_FOLDED:
        assert len(requests) == 1
        assert requests[0] == (200, ["system", "user"])
        assert result.ok and result.output == "OK"
    else:
        assert len(requests) == 1
        assert requests[0] == (400, ["system", "system", "system", "user"])
        assert not result.ok and result.error is not None


def startup_messages():
    plan = ContextPlan(tuple(
        ContextSource(layer.value, layer, ContextPosition.SYSTEM, text)
        for layer, text in [(ContextLayer.IDENTITY, "Identity"), (ContextLayer.TEAM, "Team"),
                            (ContextLayer.PROJECT, "Project")]
    ))
    return plan.startup_system_messages()


def wire(messages):
    return _build_request_kwargs("Qwen3.5-27B", messages, None, 0.2)["messages"]


def test_fold_preserves_order_and_internal_provenance():
    messages = startup_messages() + [
        {"role": "user", "content": "Task"}, {"role": "system", "content": "Later"}
    ]
    original = deepcopy(messages)
    expected = [{"role": "system", "content": "Identity\n\nTeam\n\nProject"}] if EXPECT_FOLDED else [
        {"role": "system", "content": text} for text in ("Identity", "Team", "Project")
    ]
    assert wire(messages) == expected + messages[-2:]
    assert messages == original


@pytest.mark.parametrize("replacement", [
    {"content": [{"type": "text", "text": "Structured"}]},
    {"name": "named_system"},
    {"_ctx": None},
])
def test_mixed_prefix_is_preserved(replacement):
    messages = startup_messages()
    messages[1].update(replacement)
    assert wire(messages) == [{k: v for k, v in msg.items() if k != "_ctx"} for msg in messages]
