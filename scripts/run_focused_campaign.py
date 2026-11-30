"""Frozen five-pair CooperBench campaign with fresh commits and raw evaluations."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from projects.qwen_cooperbench_lab.scripts.build_task_prompt import feature_text, render

LAB = Path(__file__).resolve().parents[1]
ROOT = LAB.parents[1]


def command(argv, *, log=None, **kwargs):
    return subprocess.run(list(map(str, argv)), stdout=log, stderr=subprocess.STDOUT, **kwargs)


def checkout(source, destination, base):
    command(['git', 'init', '-q', destination], check=True)
    command(['git', '-C', destination, 'fetch', '--depth=1', source, base], check=True)
    command(['git', '-C', destination, 'checkout', '--detach', base], check=True)
    command(['git', '-C', destination, 'config', 'user.name', 'Benchmark Runner'], check=True)
    command(['git', '-C', destination, 'config', 'user.email', 'runner@example.invalid'], check=True)
    actual = subprocess.check_output(['git', '-C', str(destination), 'rev-parse', 'HEAD'], text=True).strip()
    if actual != base:
        raise RuntimeError('wrong starting commit')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--runtime', type=Path, required=True)
    parser.add_argument('--dataset', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--work-root', type=Path, required=True)
    args = parser.parse_args()
    spec = json.loads((LAB / 'experiments/tasks.json').read_text())
    if args.output.exists():
        raise ValueError('campaign output must be new')
    args.output.mkdir(parents=True)
    args.work_root.mkdir(parents=True, exist_ok=False)
    (args.output / 'tasks.json').write_text(json.dumps(spec, indent=2))
    for name in ('team.direct.yaml', 'team.no_peer.yaml'):
        (args.output / name).write_bytes((LAB / 'configs' / name).read_bytes())
    (args.output / 'run.py').write_bytes((LAB / 'scripts/run.py').read_bytes())
    # Freeze source state for provenance without exporting environment credentials.
    patch = subprocess.check_output(['git', 'diff', '--', 'opencollab', 'tests/runtime/test_llm_provider_requests.py',
                                     'tests/agents/test_message_ack_under_serialized_turns.py'], cwd=ROOT)
    (args.output / 'framework.patch').write_bytes(patch)
    records = []
    # Run every task once before the independent repetitions; alternate arm order.
    for repeat in range(1, spec['repetitions'] + 1):
        for task_index, task in enumerate(spec['tasks']):
            arms = spec['primary_arms'] if (task_index + repeat) % 2 else list(reversed(spec['primary_arms']))
            for arm in arms:
                key = f"{task['id']}-{arm}-r{repeat}"
                print(time.strftime('%Y-%m-%d %H:%M:%S'), 'START', key, flush=True)
                work = args.work_root / key
                run = args.output / key
                work.mkdir()
                run.mkdir()
                repo = work / 'repo'
                checkout(args.source, repo, spec['base_commit'])
                # All added validators must be absent, not merely the selected pair.
                content = (repo / 'dirty_equals/_other.py').read_text()
                if any('class ' + name + '(' in content for name in
                       ('IsIP', 'IsMac', 'IsEmail', 'IsURL', 'IsPhoneNumber', 'IsCreditCard',
                        'IsHash', 'IsRegex', 'IsColor')):
                    raise RuntimeError('contaminated task base')
                prompt = render(*(feature_text(args.dataset, spec['repo'], spec['task_id'], f)
                                  for f in task['features']))
                prompt += (f'\nUse {args.runtime} for Python checks with PYTHONPATH=$PWD. '
                           'Work only in the assigned repository. Do not access other runs, '
                           'external repositories, hidden tests or reference implementations.\n')
                task_file = work / 'task.md'
                task_file.write_text(prompt)
                with (run / 'generation.log').open('w') as log:
                    generated = command([sys.executable, LAB / 'scripts/run.py', '--mode', arm,
                        '--workspace', repo, '--task-file', task_file, '--run-dir', run / 'generation',
                        '--test-python', args.runtime, '--cache-policy', 'suppress',
                        '--allow-unisolated-shell', '--timeout', spec['timeout_seconds'],
                        '--max-steps', spec['max_steps_per_seat']], cwd=ROOT, log=log)
                record = {'id': key, 'arm': arm, 'repeat': repeat, 'features': task['features'],
                          'generation_exit': generated.returncode, 'evaluations': {}}
                result = run / 'generation/result.json'
                if result.exists():
                    record['generation'] = json.loads(result.read_text())
                solution = run / 'generation/solution.patch'
                if solution.exists() and solution.stat().st_size:
                    for feature in task['features']:
                        target = work / f'eval{feature}/agent_workspace/repo'
                        target.parent.mkdir(parents=True)
                        checkout(args.source, target, spec['base_commit'])
                        task_dir = args.dataset / spec['repo'] / f"task{spec['task_id']}"
                        with (run / f'eval_feature{feature}.log').open('w') as log:
                            try:
                                evaluated = command(['bash', task_dir / 'run_tests.sh', target,
                                    task_dir / f'feature{feature}/tests.patch', solution], log=log,
                                    env={**os.environ, 'UV_OFFLINE': '1'}, timeout=600)
                                code = evaluated.returncode
                            except subprocess.TimeoutExpired:
                                code = 124
                        content = (run / f'eval_feature{feature}.log').read_text()
                        record['evaluations'][str(feature)] = {
                            'exitcode': code, 'passed': code == 0 and 'TEST_EXECUTION_COMPLETED' in content}
                record['both_passed'] = (len(record['evaluations']) == 2 and
                                         all(x['passed'] for x in record['evaluations'].values()))
                record['end_to_end_success'] = record['both_passed'] and record.get('generation', {}).get('ok', False)
                (run / 'evaluation.json').write_text(json.dumps(record, indent=2) + '\n')
                records.append(record)
                (args.output / 'summary.json').write_text(json.dumps(records, indent=2) + '\n')
                print('FINISH', key, 'both_passed=', record['both_passed'],
                      'end_to_end=', record['end_to_end_success'], flush=True)
                # A missing result is an infrastructure exception, not an accuracy measurement.
                if not result.exists():
                    raise RuntimeError(f'{key}: no result; inspect generation.log before continuing')


if __name__ == '__main__':
    main()
