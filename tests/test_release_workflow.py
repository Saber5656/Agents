"""Exercise the versioned GitHub branch rules and the actual CI source guard."""
import json
import os
from pathlib import Path
import subprocess

import yaml

ROOT = Path(__file__).resolve().parents[1]
REPO = 'Saber5656/Agents'


def test_workflow_runs_only_for_release_and_rejects_impostor_heads():
    root = Path(__file__).resolve().parents[1]
    workflow = yaml.load((root / '.github/workflows/validate.yml').read_text(), Loader=yaml.BaseLoader)
    assert workflow['on'] == {'pull_request': {'branches': ['release']}}
    assert workflow['permissions'] == {'contents': 'read'}
    jobs = workflow['jobs']
    for name in ('tests', 'dashboard'):
        assert jobs[name]['needs'] == 'release-source'
    guard = jobs['release-source']['steps'][0]
    assert guard['env']['HEAD_REPO'] == '${{ github.event.pull_request.head.repo.full_name }}'
    for repo, branch, valid in [(REPO, 'main', True), (REPO, 'task', False), ('fork/Agents', 'main', False)]:
        env = dict(os.environ, GITHUB_REPOSITORY=REPO, GITHUB_HEAD_REF=branch, HEAD_REPO=repo)
        result = subprocess.run(['bash', '-ec', guard['run']], env=env)
        assert (result.returncode == 0) is valid


def test_both_rulesets_preserve_history_and_only_release_needs_the_ci_jobs():
    jobs = yaml.load((ROOT / '.github/workflows/validate.yml').read_text(), Loader=yaml.BaseLoader)['jobs']
    for branch in ('main', 'release'):
        payload = json.loads((ROOT / f'.github/rulesets/{branch}.json').read_text())
        assert payload['target'] == 'branch' and payload['enforcement'] == 'active'
        assert payload['bypass_actors'] == []
        assert payload['conditions'] == {'ref_name': {'include': [f'refs/heads/{branch}'], 'exclude': []}}
        rules = {r['type']: r.get('parameters', {}) for r in payload['rules']}
        base = {'deletion', 'non_fast_forward'}
        if branch == 'main':
            assert set(rules) == base
            continue
        assert set(rules) == base | {'pull_request', 'required_status_checks'}
        assert rules['pull_request']['allowed_merge_methods'] == ['merge']
        assert rules['pull_request']['required_review_thread_resolution'] is True
        checks = rules['required_status_checks']
        assert checks['strict_required_status_checks_policy'] is False
        assert {(c['context'], c['integration_id']) for c in checks['required_status_checks']} == {
            (name, 15368) for name in jobs}
