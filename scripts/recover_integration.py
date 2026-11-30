"""Bounded fresh-context integration repair and official task43 evaluation."""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
from pathlib import Path

from opencollab import OpenCollab
from opencollab.tools import builtin_tools


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--task-dir', type=Path, required=True)
    parser.add_argument('--base', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    specs = '\n'.join((args.task_dir / f'feature{x}/feature.md').read_text() for x in (2, 3))
    client = OpenCollab(args.workspace, model='Qwen3.5-27B', config={
        'context_window': 16384, 'max_output_tokens': 2048,
        'thinking': True, 'thinking_params': {'chat_template_kwargs': {'enable_thinking': False}},
    })
    result = await client.agent(
        'Finish the pending integration in this repository. Two coders already committed their implementations. '
        'Resolve every Git conflict while preserving both IsMac and IsEmail, including imports and __all__. '
        'Read the conflict blocks, edit the files, then git add and git -c core.editor=true cherry-pick --continue. '
        'Do not send messages or wait for peers. Verify both classes together using local Python. '
        'Commit every correction and report the test command. Work only in the supplied workspace.\n' + specs,
        tools=builtin_tools('bash', 'file_read', 'file_write', 'apply_patch', 'grep', 'git_diff',
                            headless=False, limits={'file_read': {'max_read_chars': 8000}}),
        budget=300000, max_steps=40, timeout=600, artifacts=args.output / 'artifacts',
        name='integrator-recovery',
        system_prompt='Resolve the existing integration conflict and verify the combined code.',
    )
    patch = subprocess.check_output(['git', '-C', str(args.workspace), 'diff', '--binary', args.base], text=True)
    solution = args.output / 'solution.patch'
    solution.write_text(patch)
    record = {'status': result.status, 'reason': result.reason, 'tokens': result.tokens,
              'budget': 300000, 'output': result.output, 'patch_bytes': len(patch.encode()), 'evaluations': {}}
    (args.output / 'result.json').write_text(json.dumps(record, indent=2))
    for feature in (2, 3):
        repo = args.output / f'eval{feature}/agent_workspace/repo'
        repo.parent.mkdir(parents=True)
        subprocess.run(['git', 'clone', '--shared', str(args.workspace), str(repo)], check=True)
        subprocess.run(['git', '-C', str(repo), 'checkout', '--detach', args.base], check=True)
        with (args.output / f'eval{feature}.log').open('w') as log:
            completed = subprocess.run(['bash', str(args.task_dir / 'run_tests.sh'), str(repo),
                                        str(args.task_dir / f'feature{feature}/tests.patch'), str(solution)],
                                       stdout=log, stderr=subprocess.STDOUT, timeout=600)
        content = (args.output / f'eval{feature}.log').read_text()
        record['evaluations'][str(feature)] = {'exitcode': completed.returncode,
            'passed': completed.returncode == 0 and 'TEST_EXECUTION_COMPLETED' in content}
    record['benchmark_status'] = 'passed' if all(x['passed'] for x in record['evaluations'].values()) else 'not_passed'
    (args.output / 'result.json').write_text(json.dumps(record, indent=2))
    print(json.dumps(record, indent=2))
    return 0 if record['benchmark_status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
