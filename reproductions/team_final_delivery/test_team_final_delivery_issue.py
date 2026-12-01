"""Show the boundary between the SDK's run status and artifact acceptance."""

import json

import httpx
import openai
import pytest

from opencollab import OpenCollab


@pytest.mark.asyncio
@pytest.mark.parametrize("explicit_submit", [True, False])
async def test_team_completion_does_not_imply_artifact_acceptance(tmp_path, monkeypatch, explicit_submit):
    candidate = tmp_path / "candidate.py"
    candidate.write_text("def broken(:\n", encoding="utf-8")
    team = tmp_path / "team.yaml"
    team.write_text(
        "entry: integrator\nroles:\n  integrator:\n"
        "    prompt: Deliver the candidate.\n    tools: [submit]\n"
        "topology:\n  integrator: []\n", encoding="utf-8",
    )
    client_type = openai.AsyncOpenAI
    clients = []
    requests = []

    def mock_endpoint(request):
        assert str(request.url) == "https://team-fixture.invalid/v1/chat/completions"
        body = json.loads(request.content)
        requests.append(body)
        message = {"role": "assistant", "content": "Done"}
        reason = "stop"
        if explicit_submit:
            assert any(tool["function"]["name"] == "submit" for tool in body["tools"])
            message.update(content=None, tool_calls=[{
                "id": "call-submit", "type": "function",
                "function": {"name": "submit", "arguments": '{"summary":"Done"}'},
            }])
            reason = "tool_calls"
        return httpx.Response(200, json={
            "id": "mock-1", "object": "chat.completion", "created": 0, "model": body["model"],
            "choices": [{"index": 0, "message": message, "finish_reason": reason}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 1, "total_tokens": 11},
        })

    def create_client(**kwargs):
        assert kwargs["base_url"] == "https://team-fixture.invalid/v1"
        client = client_type(**kwargs, http_client=httpx.AsyncClient(transport=httpx.MockTransport(mock_endpoint)))
        clients.append(client)
        return client

    monkeypatch.setattr(openai, "AsyncOpenAI", create_client)
    sdk = OpenCollab(
        tmp_path, model="gpt-4o", provider="openai", api_key="test-key",
        base_url="https://team-fixture.invalid/v1",
        config={"wire_protocol": "chat_completions", "llm_max_retries": 0},
    )
    try:
        result = await sdk.team("Hand over candidate.py.", config=team, prebuild_team=True, use_worktrees=False)
    finally:
        for client in clients:
            await client.close()

    assert len(requests) == 1 and result.status == "completed" and result.output == "Done"
    with pytest.raises(SyntaxError):
        compile(candidate.read_text(encoding="utf-8"), "candidate.py", "exec")
    print(f"explicit_submit={explicit_submit}: Team {result.status}; external compile check failed")
