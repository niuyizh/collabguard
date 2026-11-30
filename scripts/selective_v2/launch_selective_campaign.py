#!/usr/bin/env python3
"""Freeze and run a new 5-task x 3-arm native-budget campaign. No V1 edits."""
from __future__ import annotations
import argparse, datetime, hashlib, json, os, shutil, subprocess, sys, xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
REPO = LAB.parents[1]
SCRIPTS = LAB / 'scripts'
OLD = LAB / 'results/docker-deepseek-v1/five-task-native-baseline-combined-v1'
ROOT = OLD.parent / 'five-task-selective-guard-v2'
INDEX = ROOT / 'campaign.json'
REVIEW = HERE / 'run_docker_deepseek_team.py'
RUNNER = HERE / 'run_docker_deepseek_team_campaign.py'
TASKS = ('ip-url', 'phone-card', 'hash-regex', 'ip-color', 'url-card')
GROUPS = ('baseline', 'strict', 'selective')
GUARD = '    if selective and transport is None:\n        raise RuntimeError("V2 review bundle: local OpenCollab + Docker mocked-provider integration is still required before paid execution.")\n'
ENV = {**os.environ, 'OPENCOLLAB_UNBOUNDED_LIMITS': '0',
       'OPENCOLLAB_INPUT_USD_PER_MTOK': '0.15', 'OPENCOLLAB_CACHED_INPUT_USD_PER_MTOK': '0.003',
       'OPENCOLLAB_CACHE_CREATION_USD_PER_MTOK': '0.15', 'OPENCOLLAB_OUTPUT_USD_PER_MTOK': '0.6'}

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def now(): return datetime.datetime.now(datetime.timezone.utc).isoformat()
def read(p): return json.loads(Path(p).read_text(encoding='utf-8'))
def save(p, data):
    p = Path(p); tmp = p.with_suffix(p.suffix + '.tmp')
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False)+'\n', encoding='utf-8'); tmp.replace(p)
def cmd(*args, cwd=REPO): return subprocess.check_output(list(map(str,args)), cwd=cwd, text=True).strip()

def run_checked(argv, label, env):
    log = ROOT / 'preflight' / (label+'.log')
    print(f'Preflight: {label} (log: {log})', flush=True)
    with log.open('w', encoding='utf-8') as f:
        done = subprocess.run(argv, cwd=REPO, env=env, stdout=f, stderr=subprocess.STDOUT)
    print(log.read_text(encoding='utf-8', errors='replace')[-3500:], flush=True)
    if done.returncode: raise SystemExit(f'Preflight failed: {label}; no paid runs started.')

def pytest_checked(label, paths, expr=None):
    xml = ROOT / 'preflight' / (label+'.xml')
    argv = [sys.executable, '-m', 'pytest', '-q', '-x', '-rs', '--junitxml', str(xml), *map(str,paths)]
    if expr: argv.extend(['-k',expr])
    run_checked(argv, label, ENV)
    cases = ET.parse(xml).findall('.//testcase')
    if not cases or any(c.find('skipped') is not None or c.find('failure') is not None or c.find('error') is not None for c in cases):
        raise SystemExit(f'Preflight {label}: skipped, failed, or empty tests; no paid runs started.')
    return len(cases)

def original_hashes():
    for name, expected in read(HERE/'original_sha256.json').items():
        if sha(SCRIPTS/name) != expected: raise SystemExit(f'Original V1 source changed: {name}. Stop and inspect.')

def replace_once(text, old, new):
    if text.count(old) != 1: raise SystemExit('Unexpected local test/runner source; inspect rather than applying a blind edit.')
    return text.replace(old,new,1)

def prepare():
    if INDEX.exists(): raise SystemExit('Campaign already prepared. Use --execute or --summary; do not recreate it.')
    if ROOT.exists() and any(ROOT.glob('*/baseline/result.json')): raise SystemExit('Existing campaign results: refusing to overwrite.')
    original_hashes()
    old = read(OLD/'campaign.json')
    # Old launcher recorded the pinned image, base and workspace. Fall back only to its direct precursor manifest.
    prev = read(OLD.parent/'hash-regex-native-ablation-rerun-v1/campaign.json')
    image = old.get('image_id') or prev['image_id']
    workspace = Path(old.get('workspace') or prev['workspace']).resolve()
    base = old.get('base_commit') or prev['base_commit']
    if cmd('docker','image','inspect',image,'--format','{{.Id}}') != image: raise SystemExit('Pinned image mismatch')
    if cmd('git','-C',workspace,'rev-parse','HEAD') != base: raise SystemExit('Pinned workspace HEAD mismatch')
    ENV['OPENCOLLAB_DOCKER_TEST_IMAGE'] = image
    ROOT.mkdir(parents=True,exist_ok=True); (ROOT/'preflight').mkdir(exist_ok=True)
    # Reuse only key regression cases, not any real provider. Run V1 and overlay in fresh processes.
    exp = LAB/'tests/test_exp4_dispatch.py'; docker = LAB/'tests/test_local_docker_migration.py'
    expr = 'native_dispatch_seals or native_handoff_recovery or final_recovery_delivery'
    # User's two V2 Docker tests already passed. Recheck unit tests and flag-off behavior; no paid API calls.
    run_checked([sys.executable,'-m','unittest','discover','-s',str(HERE),'-p','test_selective_guard.py'], 'v2-rules',ENV)
    run_checked([sys.executable,'-m','unittest','discover','-s',str(HERE),'-p','test_submit_policy.py'], 'v2-submit',ENV)
    v1 = pytest_checked('v1-dispatch',[exp]) + pytest_checked('v1-docker',[docker],expr)
    copied = ROOT/'preflight'/'overlay_tests'; copied.mkdir(exist_ok=True)
    exp2 = copied/'test_overlay_dispatch.py'; docker2 = copied/'test_overlay_docker.py'
    text = replace_once(exp.read_text(encoding='utf-8'), 'sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))',
                        f'sys.path[:0] = [{str(HERE)!r}, {str(SCRIPTS)!r}]')
    exp2.write_text(text,encoding='utf-8')
    text = replace_once(docker.read_text(encoding='utf-8'), 'LAB = Path(__file__).resolve().parents[1]', f'LAB = Path({str(LAB)!r})\nOVERLAY = Path({str(HERE)!r})')
    text = text.replace('monkeypatch.syspath_prepend(str(LAB / "scripts"))', 'monkeypatch.syspath_prepend(str(LAB / "scripts"))\n    monkeypatch.syspath_prepend(str(OVERLAY))')
    text = replace_once(text, 'path = LAB / "scripts" / f"{name}.py"', 'path = OVERLAY / f"{name}.py"\n    if not path.is_file():\n        path = LAB / "scripts" / f"{name}.py"')
    docker2.write_text(text,encoding='utf-8')
    v2off = pytest_checked('overlay-flagoff-dispatch',[exp2]) + pytest_checked('overlay-flagoff-docker',[docker2],expr)
    # Keep review runner unchanged; release a separate byte-identical copy except the exact paid gate.
    text = replace_once(REVIEW.read_text(encoding='utf-8'),GUARD,'')
    if RUNNER.exists() and RUNNER.read_text(encoding='utf-8') != text: raise SystemExit('Existing campaign runner differs; refusing overwrite')
    if not RUNNER.exists(): RUNNER.write_text(text,encoding='utf-8')
    compile(text,str(RUNNER),'exec')
    runs=[]; paths={REVIEW,RUNNER,Path(__file__).resolve(),HERE/'original_sha256.json'}
    paths.update(HERE.glob('*.py')); paths.update(SCRIPTS.glob('*.py'))
    paths.update((LAB/'configs').glob('*.yaml')); paths.update((LAB/'prompts').glob('*.md'))
    # Freeze tracked SDK code and dependency configuration as well.
    paths.update(REPO/p for p in cmd('git','ls-files','opencollab','src/opencollab','pyproject.toml','uv.lock').splitlines()
                 if (REPO/p).is_file())
    # Also retain historical frozen inputs when available (no hidden tests supplied to agents).
    for p, expected in old.get('sha256',{}).items():
        path=Path(p); path=path if path.is_absolute() else REPO/path
        if not path.is_file() or sha(path)!=expected:
            raise SystemExit(f'Historical frozen input mismatch: {path}')
        paths.add(path)
    for task in TASKS:
        contract=ROOT/task/'public-contract.json'; contract.parent.mkdir(exist_ok=True)
        source=OLD/task/'public-contract.json'
        if contract.exists() and sha(contract)!=sha(source): raise SystemExit(f'Contract mismatch: {contract}')
        if not contract.exists(): shutil.copyfile(source,contract)
        paths.add(contract); paths.add(source)
        for group in GROUPS:
            folder=ROOT/task/group
            if folder.exists(): raise SystemExit(f'Run folder exists: {folder}')
            argv=[sys.executable,str(RUNNER),'--task',task,'--image',image,'--workspace',str(workspace),
                  '--generous','--verified-delivery','--native-budget','--native-team-tokens','1200000',
                  '--integrator-tokens','480000','--native-steps-per-seat','36','--native-output-tokens','2048',
                  '--native-submit-budget','--run-dir',str(folder)]
            if group!='baseline': argv+=['--dispatch-contract','--handoff-recovery','--handoff-guard-contract',str(contract)]
            if group=='selective': argv+=['--selective-guard']
            runs.append({'arm':f'{task}/{group}','argv':argv+['--execute']})
    # Confirm actual runner arguments without API calls for every arm.
    for r in runs:
        plan=json.loads(cmd(*r['argv'][:-1])); assert plan['api_calls_made']==0 and plan['max_total_tokens']==1200000
        assert plan['role_token_limits']=={'integrator':480000,'coder_a':360000,'coder_b':360000}
        assert plan['max_steps_per_seat']==36 and plan['coder_submit_cap'] is None
        assert plan['selective_guard']==r['arm'].endswith('/selective')
        r['dry_run']=plan
    original_hashes()
    manifest={'prepared_utc':now(),'repository_head':cmd('git','rev-parse','HEAD'),'repository_status':cmd('git','status','--short'),
              'image_id':image,'base_commit':base,'workspace':str(workspace),'model':prev['fixed']['model'],
              'preflight':{'v1_regression_cases':v1,'overlay_flagoff_cases':v2off,'v2_docker_cases_user_reported_passed':2,
                           'native_submit_budget':True,'api_calls_made':0},
              'sha256':{str(p.resolve()):sha(p) for p in sorted(paths)},'runs':runs}
    save(INDEX,manifest); print(f'Prepared 15 runs. No paid API calls. {INDEX}',flush=True)

def summarize():
    m=read(INDEX); rows=[]
    for r in m['runs']:
        folder=ROOT/r['arm']; p=folder/'result.json'; d=read(p) if p.is_file() else {}
        ev=d.get('evaluations',[]); features=d.get('features',[])
        passed=sum(e.get('passed') is True for e in ev)
        accepted=d.get('verified_delivery',{}).get('final_capture_matches_verification',False)
        usage=[]; log=folder/'generation/api-usage.jsonl'
        if log.exists(): usage=[json.loads(l) for l in log.read_text(encoding='utf-8').splitlines() if l.strip()]
        successes=[u for u in usage if u.get('status')=='success']
        def tokens(u):
            v=u.get('usage') or {}; return v.get('total_tokens', (v.get('input_tokens') or v.get('prompt_tokens') or 0)+(v.get('output_tokens') or v.get('completion_tokens') or 0)) or 0
        rows.append({'arm':r['arm'],'finished':bool(r.get('finished_utc')),'result_exists':p.is_file(),
                     'runner_exit_code':r.get('exit_code'),'feature_pass':passed,'double_feature_pass':len(ev)==len(features)==2 and passed==2,
                     'accepted':accepted,'evaluations':ev,'framework':d.get('framework',{}),'requests':len(successes),
                     'tokens':sum(tokens(u) for u in successes),'elapsed_seconds':d.get('elapsed_seconds'),
                     'stage_errors':d.get('stage_errors',{}),'capture_errors':d.get('capture_errors',{})})
    totals={}
    for g in GROUPS:
        rs=[r for r in rows if r['arm'].endswith('/'+g)]
        totals[g]={'results':sum(r['result_exists'] for r in rs),'double_feature_pass':sum(r['double_feature_pass'] for r in rs),
                   'feature_pass':sum(r['feature_pass'] for r in rs),'accepted':sum(r['accepted'] for r in rs),
                   'official_and_accepted':sum(r['accepted'] and r['double_feature_pass'] for r in rs),
                   'requests':sum(r['requests'] for r in rs),'tokens':sum(r['tokens'] for r in rs),
                   'seconds':sum(r['elapsed_seconds'] or 0 for r in rs)}
    save(ROOT/'summary.json',{'campaign_complete':all(r['finished'] and r['result_exists'] and r['runner_exit_code']==0 for r in rows),'totals':totals,'arms':rows})
    print(json.dumps(totals,indent=2),flush=True)

def execute():
    import fcntl
    with (ROOT/'campaign.lock').open('a') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: raise SystemExit('Campaign already running.')
        m=read(INDEX)
        for r in m['runs']:
            if r.get('finished_utc'):
                if r.get('exit_code')!=0 or not r.get('result_exists'): raise SystemExit(f'Prior runner failed: {r["arm"]}; inspect log. No automatic retries.')
                continue
            if r.get('started_utc'): raise SystemExit(f'Interrupted arm: {r["arm"]}; inspect before resuming. No automatic retry.')
            original_hashes()
            if cmd('git','rev-parse','HEAD') != m['repository_head'] or cmd('git','-C',m['workspace'],'rev-parse','HEAD') != m['base_commit']:
                raise SystemExit('Repository or pinned workspace HEAD changed.')
            if cmd('docker','image','inspect',m['image_id'],'--format','{{.Id}}') != m['image_id']:
                raise SystemExit('Pinned image changed.')
            for path, expected in m['sha256'].items():
                if sha(path)!=expected: raise SystemExit(f'Frozen source changed: {path}')
            folder=ROOT/r['arm']; console=folder.with_suffix('.console.log')
            if folder.exists() or console.exists(): raise SystemExit(f'Existing output: {folder}')
            r['started_utc']=now(); save(INDEX,m)
            print(f'{r["arm"]}: starting',flush=True)
            with console.open('xb') as f:
                done=subprocess.run(r['argv'],cwd=REPO,env=ENV,stdout=f,stderr=subprocess.STDOUT)
            r.update(finished_utc=now(),exit_code=done.returncode,result_exists=(folder/'result.json').is_file()); save(INDEX,m)
            summarize()
            if done.returncode or not r['result_exists']: raise SystemExit(f'Runner failed: {r["arm"]}. See {console}')
        m['finished_utc']=now(); save(INDEX,m); summarize()

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); modes=p.add_mutually_exclusive_group(required=True)
    modes.add_argument('--prepare',action='store_true'); modes.add_argument('--execute',action='store_true'); modes.add_argument('--summary',action='store_true'); a=p.parse_args()
    if a.prepare: prepare()
    elif a.execute: execute()
    else: summarize()
