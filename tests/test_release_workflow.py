"""Exercise the versioned GitHub branch rules and the actual CI source guard."""
import json
import os
from pathlib import Path
import re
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
        actions = [step for step in jobs[name]['steps'] if 'uses' in step]
        assert all(re.fullmatch(r'actions/[^@]+@[a-f0-9]{40}', step['uses']) for step in actions)
        checkout, = (step for step in actions if step['uses'].startswith('actions/checkout@'))
        assert checkout.get('with', {}).get('persist-credentials') == 'false'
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
        assert len(rules) == len(payload['rules'])
        base = {'deletion', 'non_fast_forward'}
        if branch == 'main':
            assert set(rules) == base
            continue
        assert set(rules) == base | {'pull_request', 'required_status_checks'}
        # Keep server defaults explicit for the hardening tool's exact readback.
        expected_pr = {
            'allowed_merge_methods': ['merge'],
            'dismiss_stale_reviews_on_push': True,
            'require_code_owner_review': False,
            'require_extra_approval_for_unattributed_changes': True,
            'require_last_push_approval': False,
            'required_approving_review_count': 0,
            'required_review_thread_resolution': True,
            'required_reviewers': [],
        }
        expected_checks = {
            'strict_required_status_checks_policy': False,
            'do_not_enforce_on_create': False,
            'required_status_checks': [{'context': name, 'integration_id': 15368}
                                       for name in ('release-source', 'tests', 'dashboard')],
        }
        assert {item['context'] for item in expected_checks['required_status_checks']} == set(jobs)
        for name, expected in [('pull_request', expected_pr), ('required_status_checks', expected_checks)]:
            # Compare JSON types as well as values (Python considers True equal to 1).
            assert json.dumps(rules[name], sort_keys=True) == json.dumps(expected, sort_keys=True)


def test_owner_exception_only_applies_to_update_via_pr():
    policy = json.loads((ROOT / '.github/rulesets/release-owner.json').read_text())
    assert policy['target'] == 'branch' and policy['enforcement'] == 'active'
    assert policy['conditions'] == {'ref_name': {'include': ['refs/heads/release'], 'exclude': []}}
    assert policy['rules'] == [{'type': 'update'}]
    assert policy['bypass_actors'] == [
        {'actor_type': 'User', 'actor_id': 177426695, 'bypass_mode': 'pull_request'}
    ]
