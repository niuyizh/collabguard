"""Compare original layered system messages and the provider fix, three times."""
import asyncio
import json
import time
from pathlib import Path

from openai import BadRequestError

from opencollab import OpenCollab
from opencollab.adapters.llm.openai_provider import _build_request_kwargs


async def main():
    client = OpenCollab('.')
    config = client.configuration
    model = config['model_routes'][config['model']]['model']
    transport = client.create_model_client()
    messages = [{'role': 'system', 'content': part} for part in ['Identity: be concise.',
                'Team: you are a coder.', 'Project: this is a compatibility probe.']]
    messages.append({'role': 'user', 'content': 'Reply OK.'})
    rows = []
    try:
        for repeat in range(1, 4):
            for variant in ('original', 'folded'):
                request = _build_request_kwargs(model, messages, None, 0.2, max_output_tokens=32)
                if variant == 'original':
                    request['messages'] = messages
                request['extra_body'] = {'chat_template_kwargs': {'enable_thinking': False}}
                start = time.monotonic()
                row = {'repeat': repeat, 'variant': variant, 'model': model,
                       'message_roles': [x['role'] for x in request['messages']]}
                try:
                    response = await transport._openai.chat.completions.create(**request)
                    row.update(status=200, tokens=response.usage.total_tokens,
                               answer=response.choices[0].message.content)
                except BadRequestError as exc:
                    row.update(status=400, tokens=0, error=str(exc))
                row['seconds'] = round(time.monotonic() - start, 3)
                rows.append(row)
                print(json.dumps(row), flush=True)
    finally:
        await transport.close()
    output = Path(__file__).resolve().parents[1] / 'results/system-context-probe.json'
    output.write_text(json.dumps(rows, indent=2) + '\n')
    assert all(r['status'] == (400 if r['variant'] == 'original' else 200) for r in rows)


if __name__ == '__main__':
    asyncio.run(main())
