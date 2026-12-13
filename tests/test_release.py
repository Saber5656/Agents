"""Exercise the two long-lived branch roles and release acceptance boundary."""
import json
from unittest.mock import Mock, patch

import pytest

from harness import delivery, publication

REPO = 'Saber5656/Agents'
REMOTE = f'git@github.com:{REPO}.git'
SHA = 'a' * 40
BASE = 'b' * 40


def test_release_can_follow_an_earlier_promotion_without_reusing_an_old_or_fork_pr():
    client = delivery.GitHub(REPO)
    pr = dict(number=7, headRefName='main', baseRefName='release', headRefOid=SHA,
              title='Release', body='Changes', state='OPEN', isCrossRepository=False)
    others = [dict(pr, number=5, state='MERGED'), dict(pr, number=6, isCrossRepository=True)]
    with patch('harness.delivery.command', side_effect=[json.dumps(others), 'created',
                                                      json.dumps([*others, pr])]) as send:
        assert client.create_or_reuse_pr('main', 'release', 'Release', 'Changes', head_oid=SHA) == pr
        create = send.call_args_list[1].args[0]
        assert create[:3] == ['gh', 'pr', 'create'] and '--draft' in create
    with patch.object(client, 'list_prs', return_value=[pr]), patch('harness.delivery.command') as send:
        assert client.create_or_reuse_pr('main', 'release', 'Release', 'Changes', head_oid=SHA) == pr
        send.assert_not_called()


@pytest.mark.parametrize('head,base', [('main','other'), ('task','release'), ('release','main')])
def test_agents_release_refs_are_not_task_refs(head, base):
    with patch('harness.delivery.command') as send, pytest.raises(delivery.DeliveryError):
        delivery.GitHub(REPO).create_or_reuse_pr(head, base, 'Release', 'Changes', head_oid=SHA)
    send.assert_not_called()


def test_rulesets_only_do_not_require_a_classic_branch_protection_record():
    client = delivery.GitHub(REPO)
    rules = [{'type': 'required_status_checks', 'parameters': {
        'required_status_checks': [{'context': 'tests', 'integration_id': 15368}]}}]
    with patch.object(client, 'api', side_effect=[rules, {'protected': True},
            delivery.DeliveryError('gh: Branch not protected (HTTP 404)')]):
        assert client.required_checks('release') == [{'context': 'tests', 'app_id': 15368}]
    for detail in ('Not Found (HTTP 404)', 'Permission denied (HTTP 403)', 'timeout'):
        with patch.object(client, 'api', side_effect=[rules, {'protected': True},
                delivery.DeliveryError(detail)]), pytest.raises(delivery.DeliveryError):
            client.required_checks('release')


def test_required_checks_still_apply_without_an_actions_workflow():
    api = Mock()
    api.api.return_value = {'total_count': 0}
    api.check_runs.return_value = []
    api.required_checks.return_value = [{'context': 'external', 'app_id': 42}]
    with patch('harness.delivery.GitHub', return_value=api):
        assert publication._github_ci_status(REPO, REMOTE, SHA) == 'pending'


def test_release_workflow_does_not_make_main_wait_for_nonexistent_push_ci():
    api = Mock()
    api.api.return_value = {'total_count': 1, 'workflows': [{'path': '.github/workflows/validate.yml'}]}
    api.check_runs.return_value = []
    api.required_checks.return_value = []
    with patch('harness.delivery.GitHub', return_value=api):
        assert publication._github_ci_status(REPO, REMOTE, SHA) == 'not_configured'
        api.required_checks.assert_called_once_with('main')
        api.required_checks.side_effect = delivery.DeliveryError('rules unavailable')
        assert publication._github_ci_status(REPO, REMOTE, SHA) == 'pending'


def test_static_check_uses_the_selected_commit_without_executing_it(tmp_path):
    def git(*args):
        return delivery.git(tmp_path, *args)
    git('init', '-b', 'main')
    git('config', 'user.name', 'Fixture')
    git('config', 'user.email', 'fixture@example.invalid')
    git('commit', '--allow-empty', '-m', 'init')
    base = git('rev-parse', 'HEAD')
    for name, invalid, valid in [('bad name.py', 'if True\n', 'raise SystemExit(1)\n'),
                                 ('data.json', '{]', '{}\n'), ('notes.md', 'bad  \n', 'ok\n')]:
        path = tmp_path / name
        path.write_text(invalid)
        git('add', '--', name)
        git('commit', '-m', 'broken')
        path.write_text(valid)
        with pytest.raises(delivery.DeliveryError):
            delivery.static_checks(tmp_path, base, git('rev-parse', 'HEAD'))
        git('commit', '-am', 'correct')
        path.write_text(invalid)
        delivery.static_checks(tmp_path, base, git('rev-parse', 'HEAD'))
        path.write_text(valid)


@pytest.mark.parametrize('branch,cross,checks', [('task',False,True), ('main',True,True), ('main',False,False)])
def test_promotion_requires_same_repo_main_and_complete_ci(branch, cross, checks):
    client = delivery.GitHub(REPO)
    state = dict(number=7, state='OPEN', baseRefName='release', baseRefOid=BASE,
                 headRefName=branch, isCrossRepository=cross, headRefOid=SHA,
                 mergeable='MERGEABLE', isDraft=False, statusCheckRollup=[])
    required = [{'context': name, 'app_id': 15368} for name in ('release-source','dashboard','tests')] if checks else []
    runs = [dict(name=req['context'], app={'id': 15368}, head_sha=SHA, conclusion='success') for req in required]
    with patch.object(client, 'pr', return_value=state), patch.object(client, 'threads', return_value=[]), \
         patch.object(client, 'required_checks', return_value=required), \
         patch.object(client, 'check_runs', return_value=runs), patch('harness.delivery.command') as send:
        with pytest.raises(delivery.DeliveryError):
            client.merge(7, SHA, BASE, 'release')
        send.assert_not_called()


@pytest.mark.parametrize("overrides", [
    {"headRefName": "task"}, {"isCrossRepository": True}, {"mergeCommit": None},
])
def test_merged_release_readback_requires_same_origin_and_a_merge_commit(overrides):
    client = delivery.GitHub(REPO)
    pr = dict(state="MERGED", baseRefName="release", headRefName="main",
              isCrossRepository=False, headRefOid=SHA, mergeCommit={"oid": "e" * 40})
    with patch.object(client, "pr", return_value=pr | overrides), \
         patch("harness.delivery.command") as send, pytest.raises(delivery.DeliveryError):
        client.merge(7, SHA, BASE, "release")
    send.assert_not_called()


@pytest.mark.parametrize("parents", [[BASE, SHA], [SHA], [SHA, BASE], ["d" * 40, SHA]])
def test_release_readback_binds_merge_commit_to_reviewed_parents(parents):
    client = delivery.GitHub(REPO)
    merge = "e" * 40
    pr = dict(state="MERGED", baseRefName="release", headRefName="main",
              isCrossRepository=False, headRefOid=SHA, mergeCommit={"oid": merge})
    result = {"sha": merge, "parents": [{"sha": p} for p in parents]}
    with patch.object(client, "pr", return_value=pr), patch.object(client, "api", return_value=result) as get:
        if parents == [BASE, SHA]:
            assert client.merge(7, SHA, BASE, "release") == pr
            get.assert_called_once_with("git/commits/" + merge)
        else:
            with pytest.raises(delivery.DeliveryError, match="parents"):
                client.merge(7, SHA, BASE, "release")


def test_pr_language_override_keeps_public_content_screening():
    client = delivery.GitHub(REPO)
    pr = dict(number=8, headRefName='main', baseRefName='release', headRefOid=SHA,
              title='更新', body='今回の変更内容です', state='OPEN', isCrossRepository=False)
    with patch.object(client, 'list_prs', return_value=[pr]) as read:
        args = ('main', 'release', pr['title'], pr['body'])
        with pytest.raises(delivery.DeliveryError, match='English'):
            client.create_or_reuse_pr(*args, head_oid=SHA)
        assert client.create_or_reuse_pr(*args, head_oid=SHA, english=False) == pr
        with pytest.raises(delivery.DeliveryError, match='Secret'):
            client.create_or_reuse_pr(*args, head_oid=SHA, english=False,
                                      env={'DEMO_TOKEN': pr['body']})
        read.assert_called_once()


@pytest.mark.parametrize("repo", [REPO, "Saber5656/Example"])
def test_open_release_waits_for_owner_even_if_ready(repo):
    client = delivery.GitHub(repo)
    client.api = Mock(return_value=dict(private=False, fork=False))
    pr = dict(state="OPEN", baseRefName="release", headRefName="main",
              isCrossRepository=False, headRefOid=SHA)
    with patch.object(client, "pr", return_value=pr), patch("harness.delivery.command") as send:
        with pytest.raises(delivery.DeliveryError, match="manual"):
            client.merge(7, SHA, BASE, "release")
        send.assert_not_called()


@pytest.mark.parametrize("private,fork", [(True, False), (False, True), (False, False)])
def test_public_policy_scope(private, fork):
    client = delivery.GitHub("Saber5656/Example")
    with patch.object(client, "api", return_value=dict(private=private, fork=fork)):
        assert client.owner_release_policy() == (not private and not fork)
    with patch.object(client, "api", return_value={}):
        with pytest.raises(delivery.DeliveryError):
            client.owner_release_policy()
