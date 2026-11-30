"""Capture native official Team/Single requests and probe the same live service."""
from __future__ import annotations

import ast
import asyncio
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import httpx
from openai import BadRequestError

from opencollab import OpenCollab
from opencollab.adapters.llm import openai_provider

ROOT = Path(__file__).resolve().parents[3]
LAB = Path(__file__).resolve().parents[1]


async def main():
    output = LAB / 'results/system-message-audit'
    output.mkdir(exist_ok=False)
    work = Path(tempfile.mkdtemp(prefix='opencollab-official-team-audit-'))
    shutil.copytree(ROOT / 'examples/team-issue/workspace', work / 'workspace')
    workspace = work / 'workspace'
    config = OpenCollab(ROOT).configuration
    model = config['model_routes'][config['model']]['model']
    patched = openai_provider._normalize_request_messages
    original_source = subprocess.check_output(
        ['git', 'show', 'HEAD:opencollab/adapters/llm/openai_provider.py'], cwd=ROOT, text=True)
    tree = ast.parse(original_source)
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == '_normalize_request_messages')
    namespace = dict(openai_provider.__dict__)
    exec(compile(ast.Module(body=[function], type_ignores=[]), '<upstream-normalizer>', 'exec'), namespace)
    original = namespace['_normalize_request_messages']
    original_send = httpx.AsyncClient.send
    case = ''
    captured = []
    def clean(value):
        if isinstance(value, str):
            return value.replace(str(work), '<AUDIT_WORKSPACE>').replace(str(ROOT), '<OPENCOLLAB_ROOT>')
        if isinstance(value, list):
            return [clean(v) for v in value]
        if isinstance(value, dict):
            return {k: clean(v) for k, v in value.items()}
        return value
    async def send(client, request, *args, **kwargs):
        item = None
        if request.url.path.endswith('/chat/completions'):
            item = {'case': case, 'method': request.method, 'path': request.url.path,
                    'headers': {'Authorization': 'Bearer <REDACTED>', 'Content-Type': 'application/json'},
                    'body': clean(json.loads(request.content))}
            captured.append(item)
            (output / f'{case}-request-{len(captured)}.json').write_text(json.dumps(item, indent=2))
        response = await original_send(client, request, *args, **kwargs)
        if item is not None:
            item['http_status'] = response.status_code
        return response
    httpx.AsyncClient.send = send
    results = []
    try:
        for case, team, use_patch in [('official-team-upstream', True, False),
                                      ('official-single-upstream', False, False),
                                      ('official-team-local-fold', True, True)]:
            openai_provider._normalize_request_messages = patched if use_patch else original
            client = OpenCollab(workspace, model=model, config={
                'thinking': True, 'thinking_params': {'chat_template_kwargs': {'enable_thinking': False}},
                'max_output_tokens': 128, 'llm_max_retries': 0,
            })
            start = time.monotonic()
            if team:
                result = await client.team(
                    (ROOT / 'examples/team-issue/issue.md').read_text(),
                    config=ROOT / 'examples/team-issue/team.yaml',
                    budget=60000, max_steps=1, timeout=120, use_worktrees=False,
                    artifacts=output / case, trace=True,
                )
            else:
                result = await client.agent(
                    'Read labeler.py and report its behavior.', tools='read', budget=60000,
                    max_steps=1, timeout=120, artifacts=output / case, trace=True,
                )
            rows = [r for r in captured if r['case'] == case]
            record = {'case': case, 'http_statuses': [r.get('http_status') for r in rows],
                      'roles': [m['role'] for m in rows[0]['body']['messages']] if rows else [],
                      'runtime_status': result.status, 'reason': result.reason,
                      'seconds': round(time.monotonic() - start, 3)}
            results.append(record)
            print(json.dumps(record), flush=True)
        openai_provider._normalize_request_messages = patched
        transport = OpenCollab(ROOT).create_model_client()
        try:
            s1, s2 = 'Identity: reply concisely.', 'Team: answer the user directly.'
            for repeat in range(1, 4):
                for variant, systems in [('one-system', [s1]), ('two-systems', [s1, s2]),
                                         ('merged-system', [s1 + '\n\n' + s2])]:
                    case = f'{variant}-r{repeat}'
                    request = {'model': model, 'messages': [
                        *({'role': 'system', 'content': s} for s in systems),
                        {'role': 'user', 'content': 'Reply OK.'}], 'temperature': 0.2,
                        'max_tokens': 32, 'extra_body': {'chat_template_kwargs': {'enable_thinking': False}}}
                    start = time.monotonic()
                    try:
                        response = await transport._openai.chat.completions.create(**request)
                        record = {'case': case, 'http_status': 200, 'tokens': response.usage.total_tokens,
                                  'answer': response.choices[0].message.content}
                    except BadRequestError as exc:
                        record = {'case': case, 'http_status': 400, 'tokens': 0, 'error': str(exc)}
                    record['seconds'] = round(time.monotonic() - start, 3)
                    results.append(record)
                    print(json.dumps(record), flush=True)
        finally:
            await transport.close()
        historical = next((LAB / 'results/smoke/team_direct/run-01/artifacts').glob('agent_0_*.json'))
        snapshot = OpenCollab.read_session_snapshot(historical)
        (output / 'historical-system-messages.json').write_text(json.dumps([
            m for m in snapshot['messages'] if m['role'] == 'system'], indent=2))
    finally:
        openai_provider._normalize_request_messages = patched
        httpx.AsyncClient.send = original_send
        (output / 'results.json').write_text(json.dumps(results, indent=2))
        (output / 'captured-requests.json').write_text(json.dumps(captured, indent=2))
        (output / 'upstream-normalizer.py').write_text(ast.unparse(function) + '\n')
    print('OUTPUT', output)


if __name__ == '__main__':
    asyncio.run(main())
