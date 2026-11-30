"""Regression for the contaminated-source baseline observed in task43."""
import subprocess

from projects.qwen_cooperbench_lab.scripts.run_focused_campaign import checkout


def test_checkout_pins_original_commit_when_source_head_contains_answer(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    def git(*args):
        return subprocess.check_output(['git', '-C', str(source), *args], text=True).strip()
    git('init', '-q')
    git('config', 'user.name', 'Regression')
    git('config', 'user.email', 'regression@example.invalid')
    (source / 'app.py').write_text('VALUE = 1\n')
    git('add', '.')
    git('commit', '-qm', 'Original task')
    base = git('rev-parse', 'HEAD')
    (source / 'app.py').write_text('VALUE = 2\n')
    git('commit', '-qam', 'Contaminating answer')
    answer = git('rev-parse', 'HEAD')
    target = tmp_path / 'target'
    checkout(source, target, base)
    assert (target / 'app.py').read_text() == 'VALUE = 1\n'
    assert subprocess.check_output(['git', '-C', str(target), 'rev-parse', 'HEAD'], text=True).strip() == base
    assert subprocess.run(['git', '-C', str(target), 'cat-file', '-e', answer], capture_output=True).returncode != 0
