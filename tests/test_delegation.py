"""Subscription CLI integration with local, deterministic provider doubles."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from harness import runner


FAKE = '''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
name = Path(sys.argv[0]).name
args = sys.argv[1:]
probe = args[0] in ('login', 'auth')
prompt = '' if probe else sys.stdin.read()
with Path(os.environ['LOG']).open('a') as log:
    log.write(json.dumps([name, args, prompt]) + '\\n')
if probe:
    if name == 'claude':
        print(json.dumps({'loggedIn': 'NO_CLAUDE' not in os.environ, 'authMethod': 'claude.ai',
                          'apiProvider': 'firstParty', 'subscriptionType': 'max'}))
    else:
        print(os.environ.get('LOGIN', 'Logged in using ChatGPT'))
elif name == 'claude' and 'QUOTA' in os.environ:
    print(json.dumps({'type': 'assistant', 'error': 'rate_limit'}))
    sys.exit(1)
elif name == 'claude':
    print(json.dumps({'type': 'result', 'subtype': 'success', 'result': 'Done',
                      'structured_output': json.loads(os.environ['ANSWER']), 'usage': {'input_tokens': 8}}))
else:
    print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'phase': 'final_answer',
                                                        'text': os.environ['ANSWER']}}))
    print(json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 11}}))
'''


class DelegationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.vault = root / 'vault'
        self.workspace = root / 'work'
        self.vault.mkdir()
        self.workspace.mkdir()
        self.prompt = root / 'brief.md'
        self.prompt.write_text('Check the ordering of records. 日本語')
        self.run_dir = self.vault / '01-Projects' / 'agent-runs' / 'sample'
        self.log = root / 'log'
        self.env = {'HOME': str(root), 'PATH': str(root) + os.pathsep + os.environ['PATH'],
                    'LOG': str(self.log), 'AGENTS_VAULT_ROOT': str(self.vault),
                    'ANSWER': json.dumps({'summary': 'Verified', 'evidence': ['a.py:2'], 'limitations': []})}
        for name in ('claude', 'codex'):
            path = root / name
            path.write_text(FAKE)
            path.chmod(0o700)

    def invoke(self, *extra, kind='research', accept='Record the first ID.'):
        out, err = io.StringIO(), io.StringIO()
        argv = ['--environment', 'current', '--env-file', str(self.workspace / 'absent'),
                'delegate', '--kind', kind, '--accept', accept, '--prompt-file', str(self.prompt),
                '--workspace', str(self.workspace), '--run-dir', str(self.run_dir), '--json', *extra]
        with patch.dict(os.environ, self.env, clear=True), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = runner.main(argv)
        return code, json.loads(out.getvalue() or err.getvalue())

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def test_default_route_matches_plan_command_sandbox_and_receipt(self):
        cases = [('research', 'gpt-6-luna', 'read-only'),
                 ('write', 'gpt-6-luna', 'workspace-write'),
                 ('implement', 'gpt-6.2-sol', 'workspace-write'),
                 ('review', 'gpt-6.2-sol', 'read-only')]
        for kind, model, sandbox in cases:
            with self.subTest(kind=kind):
                self.run_dir = self.run_dir.with_name(kind)
                if kind == 'review':
                    self.env['ANSWER'] = '{"verdict":"approve","findings":[],"limitations":[]}'
                before = len(self.calls())
                code, plan = self.invoke('--plan', kind=kind)
                self.assertEqual((code, len(self.calls())), (0, before))
                self.assertEqual(plan['primary'], f'codex/{model}/low')
                self.assertIsNone(plan['quota_fallback'])
                self.assertEqual(plan['read_only'], sandbox == 'read-only')
                code, result = self.invoke(kind=kind)
                self.assertEqual(code, 0, result)
                probe, call = self.calls()[before:]
                self.assertEqual(probe[1], ['login', 'status'])
                self.assertEqual(call[0], 'codex')
                argv = call[1]
                self.assertEqual(argv[argv.index('-m') + 1], model)
                self.assertEqual(argv[argv.index('-s') + 1], sandbox)
                self.assertIn('model_reasoning_effort="low"', argv)
                self.assertEqual(result['attempts'][0]['requested_model'], model)
                self.assertIsNone(result['attempts'][0]['actual_model'])
                self.assertEqual(result['delegation']['primary'], plan['primary'])
                self.assertEqual(self.invoke('--resume', kind=kind)[0], 0)
                self.assertEqual(len(self.calls()), before + 2)

    def test_legacy_codex_route_can_be_pinned_but_cannot_reuse_another_model(self):
        args = ('--provider', 'codex', '--reason', 'Existing assignment')
        legacy = (*args, '--codex-model', 'gpt-5.6-luna')
        self.assertEqual(self.invoke(*legacy)[0], 0)
        self.assertEqual(self.invoke(*args, '--resume')[0], 0)
        self.assertEqual(self.invoke(*args, '--resume', '--codex-model', 'gpt-6.2-sol')[0], 2)
        self.assertEqual(self.invoke(*legacy, '--resume')[0], 0)
        self.assertEqual(len(self.calls()), 2)

    def test_resume_infers_the_original_claude_route_when_provider_omitted(self):
        self.assertEqual(self.invoke('--provider', 'claude')[0], 0)
        self.assertEqual(self.invoke('--resume', '--plan')[1]['primary'], 'claude/sonnet/low')
        self.assertEqual(self.invoke('--resume')[0], 0)
        self.assertEqual(self.invoke('--resume', '--provider', 'codex', '--reason', 'change')[0], 2)
        self.assertEqual(len(self.calls()), 2)

    def test_plan_is_offline_and_reports_primary_and_fallback_without_persisting(self):
        with patch.object(runner, 'terminal_environment', side_effect=AssertionError('shell')):
            code, plan = self.invoke('--provider', 'claude', '--plan')
        self.assertEqual(code, 0)
        self.assertEqual(plan['primary'], 'claude/sonnet/low')
        self.assertEqual(plan['quota_fallback'], 'codex/gpt-5.6-luna/low')
        self.assertLess(plan['prompt_bytes'], 3072)
        self.assertTrue(plan['read_only'])
        self.assertFalse(self.run_dir.exists())
        self.assertEqual(self.calls(), [])

    def test_read_only_research_uses_the_focused_brief_and_requires_evidence(self):
        code, result = self.invoke('--provider', 'claude')
        self.assertEqual(code, 0, result)
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['delegation']['kind'], 'research')
        self.assertEqual(result['delegation']['acceptance'], 'requires_lead_verification')
        self.assertEqual(result['usage']['totals'], {'input_tokens': 8})
        probe, call = self.calls()
        self.assertEqual(probe[1][0], 'auth')
        argv, prompt = call[1:]
        self.assertEqual(argv[argv.index('--tools') + 1], 'Read,Grep,Glob')
        self.assertEqual(argv[argv.index('--model') + 1], 'sonnet')
        self.assertIn('evidence', json.loads(argv[argv.index('--json-schema') + 1])['required'])
        self.assertIn(self.prompt.read_text(), prompt)
        self.assertIn('Record the first ID.', prompt)
        self.assertLess(len(prompt.encode()), 3072)
        self.assertEqual(len(prompt.encode()), result['attempts'][0]['prompt_bytes'])
        self.assertFalse(result['model_verified'])

    def test_implementation_and_writing_have_scoped_instructions_and_workspace_tools(self):
        for kind in ('implement', 'write'):
            with self.subTest(kind=kind):
                self.run_dir = self.run_dir.with_name(kind)
                code, result = self.invoke('--provider', 'claude', kind=kind)
                self.assertEqual(code, 0, result)
                _, argv, prompt = self.calls()[-1]
                self.assertIn('Edit', argv[argv.index('--tools') + 1])
                self.assertIn('Do not', prompt)
                self.assertIn('evidence', prompt)
                if kind == 'implement':
                    self.assertIn('failing test', prompt)
                self.assertEqual(result['delegation']['kind'], kind)

    def test_review_is_a_separate_readonly_turn_and_uses_review_exit_code(self):
        self.env['ANSWER'] = json.dumps({'verdict': 'request_changes', 'limitations': [],
                                         'findings': [{'severity': 'high', 'file': 'x.py:1',
                                                       'issue': 'wrong order', 'evidence': ['test']} ]})
        code, result = self.invoke('--provider', 'codex', '--reason', 'ChatGPT-only host', kind='review')
        self.assertEqual(code, 3, result)
        self.assertEqual(result['status'], 'review_findings')
        self.assertEqual(result['delegation']['reason'], 'ChatGPT-only host')
        _, argv, _ = self.calls()[-1]
        self.assertEqual(argv[argv.index('-s') + 1], 'read-only')
        self.assertEqual(argv[argv.index('-m') + 1], 'gpt-6.2-sol')
        self.assertIn('multi_agent', argv)
        self.assertNotIn('--add-dir', argv)
        self.assertIn('web_search="disabled"', argv)

    def test_malformed_evidence_is_never_completed_or_automatically_retried(self):
        self.env['ANSWER'] = '{"summary":"done","evidence":[],"limitations":[]}'
        code, result = self.invoke()
        self.assertEqual(code, 2)
        self.assertEqual(result['status'], 'worker_incomplete')
        self.assertEqual(self.invoke('--resume')[0], 2)
        self.assertEqual(len(self.calls()), 2)

    def test_same_directory_cannot_reuse_a_different_request_or_upgrade_authority(self):
        self.assertEqual(self.invoke()[0], 0)
        original = (self.run_dir / 'result.json').read_bytes()
        for kwargs in ({'accept': 'Different evidence.'}, {'kind': 'implement'}, {'kind': 'review'}):
            with self.subTest(kwargs=kwargs):
                code, result = self.invoke('--resume', **kwargs)
                self.assertEqual(code, 2)
                self.assertEqual(result['status'], 'incomplete')
                self.assertEqual((self.run_dir / 'result.json').read_bytes(), original)
        self.assertEqual(len(self.calls()), 2)

    def test_resume_does_not_enable_an_initially_disabled_quota_handoff(self):
        self.env['QUOTA'] = '1'
        code, first = self.invoke('--provider', 'claude', '--no-fallback')
        self.assertEqual((code, first['status']), (2, 'usage_limit'))
        code, result = self.invoke('--provider', 'claude', '--resume')
        self.assertEqual((code, result.get('error')), (2, 'request_mismatch'))
        self.assertEqual(len(self.calls()), 2)

    def test_completed_record_indexes_the_final_receipt(self):
        self.assertEqual(self.invoke()[0], 0)
        index = json.loads((self.run_dir / 'context-index.json').read_text())
        self.assertTrue(index['complete'])
        listed = {entry['path'] for entry in index['records']}
        self.assertTrue({'README.md', 'request.md', 'response.md', 'result.json'} <= listed)

    def test_reuse_keeps_the_final_receipt_and_does_not_duplicate_model_observations(self):
        self.assertEqual(self.invoke()[0], 0)
        result = self.run_dir / 'result.json'
        before = result.read_bytes()
        code, resumed = self.invoke('--resume')
        self.assertEqual(code, 0)
        self.assertEqual(len(resumed['model_observations']), 1)
        self.assertEqual(result.read_bytes(), before)
        self.assertEqual(len(self.calls()), 2)

    def test_final_review_cannot_be_promoted_by_replaying_a_later_log(self):
        self.env['ANSWER'] = '{"verdict":"incomplete","findings":[],"limitations":["missing evidence"]}'
        self.assertEqual(self.invoke('--provider', 'claude', kind='review')[0], 2)
        (self.run_dir / '0-claude-stdout.jsonl').write_text(json.dumps({
            'type': 'result', 'subtype': 'success',
            'structured_output': {'verdict': 'approve', 'findings': [], 'limitations': []}}))
        code, resumed = self.invoke('--provider', 'claude', '--resume', kind='review')
        self.assertEqual((code, resumed['status']), (2, 'review_incomplete'))
        self.assertEqual(len(self.calls()), 2)

    def test_quota_is_the_only_automatic_switch_and_both_logins_are_checked(self):
        self.env['QUOTA'] = '1'
        code, result = self.invoke('--provider', 'claude')
        self.assertEqual(code, 0, result)
        self.assertEqual([call[0] for call in self.calls()], ['claude', 'claude', 'codex', 'codex'])
        self.assertEqual([a['status'] for a in result['attempts']], ['usage_limit', 'completed'])
        argv = self.calls()[-1][1]
        self.assertEqual(argv[argv.index('-s') + 1], 'read-only')
        self.assertNotIn('--add-dir', argv)
        self.assertEqual(result['usage']['attempts_missing'], 1)

    def test_failed_auth_never_spends_inference_and_never_switches(self):
        self.env['NO_CLAUDE'] = '1'
        code, result = self.invoke('--provider', 'claude')
        self.assertEqual(code, 2)
        self.assertEqual(result['status'], 'auth_error')
        self.assertEqual([call[0] for call in self.calls()], ['claude'])
        self.assertNotIn('(after.json)', (self.run_dir / 'README.md').read_text())

    def test_reject_ambiguous_subscription_and_paid_routes(self):
        self.env['LOGIN'] = 'Not logged in using ChatGPT'
        args = ('--provider', 'codex', '--reason', 'subscription test')
        self.assertEqual(self.invoke(*args)[0], 2)
        self.assertEqual(len(self.calls()), 1)
        self.env['OPENAI_API_KEY'] = 'private-test-placeholder'
        self.run_dir = self.run_dir.with_name('blocked')
        code, result = self.invoke(*args)
        self.assertEqual(code, 2)
        self.assertNotIn('private-test-placeholder', json.dumps(result))
        self.assertEqual(len(self.calls()), 1)

    def test_blank_or_oversized_brief_and_unjustified_codex_never_run(self):
        self.assertEqual(self.invoke('--provider', 'codex')[0], 2)
        self.assertEqual(self.invoke(accept=' ')[0], 2)
        self.prompt.write_text('長' * 6000)
        self.assertEqual(self.invoke()[0], 2)
        self.prompt.write_text(' ')
        self.assertEqual(self.invoke()[0], 2)
        self.assertEqual(self.calls(), [])

    def test_one_read_only_turn_for_several_questions_with_individual_evidence(self):
        work = {'intake': 'What was requested?', 'tests': 'Which checks ran?'}
        self.prompt.write_text(json.dumps(work))
        answer = json.loads(self.env['ANSWER'])
        self.env['ANSWER'] = json.dumps({name: answer for name in work})
        code, result = self.invoke('--provider', 'claude', '--batch')
        self.assertEqual(code, 0, result)
        self.assertEqual(result['delegation']['items'], list(work))
        self.assertEqual(len(self.calls()), 2)
        _, argv, prompt = self.calls()[-1]
        schema = json.loads(argv[argv.index('--json-schema') + 1])
        self.assertEqual(set(schema['required']), set(work))
        self.assertIn('Which checks ran?', prompt)
        self.assertEqual(result['usage']['totals'], {'input_tokens': 8})

    def test_batch_rejects_partial_answers_and_duplicate_or_foreign_items(self):
        self.prompt.write_text('{"one":"first question","two":"second question"}')
        answer = json.loads(self.env['ANSWER'])
        for n, response in enumerate(({'one': answer}, {'one': answer, 'other': answer},
                                      {'one': answer, 'two': dict(answer, evidence=[])},
                                      {'one': answer, 'two': dict(answer, limitations=['unknown'])})):
            with self.subTest(response=response):
                self.run_dir = self.run_dir.with_name(f'incomplete-{n}')
                self.env['ANSWER'] = json.dumps(response)
                code, result = self.invoke('--batch')
                self.assertEqual(code, 2)
                self.assertEqual(result['status'], 'worker_incomplete')

    def test_batch_does_not_combine_reviews_or_change_workspace_permissions(self):
        self.prompt.write_text('{"one":"first question","two":"second question"}')
        for kind in ('review', 'implement', 'write'):
            self.assertEqual(self.invoke('--batch', kind=kind)[0], 2)
        for broken in ('[]', '{}', '{"one":"a","one":"b"}', '{"one":"a","two":"   "}',
                       '{"one":"a","two":42}', '{"../bad":"a","two":"b"}'):
            self.prompt.write_text(broken)
            self.assertEqual(self.invoke('--batch')[0], 2)
        self.assertEqual(self.calls(), [])

    def test_never_retry_or_promote_on_blocked_fallback(self):
        self.env.update(QUOTA='1', LOGIN='Logged in using an API key, ChatGPT not active')
        code, result = self.invoke('--provider', 'claude')
        self.assertEqual(code, 2)
        self.assertEqual(result['preflight']['provider'], 'codex')
        self.assertEqual(result['status'], 'auth_error')
        self.assertEqual([call[0] for call in self.calls()], ['claude', 'claude', 'codex'])
        self.assertEqual(len(result['attempts']), 1)
        self.assertEqual(self.invoke('--provider', 'claude')[0], 2)
        self.assertEqual(len(self.calls()), 3)

    def test_no_inference_on_unrecognized_mode_or_charge_source(self):
        with self.assertRaises(ValueError):
            runner.build_command('codex', 'reseach', 'gpt-5.6-luna', 'low')
        self.env['AZURE_OPENAI_ENDPOINT'] = 'local-route-test'
        self.assertEqual(self.invoke()[0], 2)
        self.assertEqual(self.calls(), [])

    def test_resume_requires_a_real_prior_assignment(self):
        self.assertEqual(self.invoke('--resume')[0], 2)
        self.assertEqual(self.calls(), [])
        self.assertFalse(self.run_dir.exists())

    def test_known_secret_in_request_is_not_dispatched(self):
        self.env['SERVICE_TOKEN'] = 'example-not-a-real-secret'
        self.prompt.write_text('Use ' + self.env['SERVICE_TOKEN'])
        code, result = self.invoke()
        self.assertEqual(code, 2)
        self.assertNotIn(self.env['SERVICE_TOKEN'], json.dumps(result))
        self.assertEqual(self.calls(), [])

    def test_changed_workspace_requires_fresh_review_evidence(self):
        self.env['ANSWER'] = '{"verdict":"approve","findings":[],"limitations":[]}'
        with patch.object(runner, '_job_snapshot', return_value={'head': 'aa', 'status': '', 'diff': ''}):
            self.assertEqual(self.invoke(kind='review')[0], 0)
        with patch.object(runner, '_job_snapshot', return_value={'head': 'bb', 'status': '', 'diff': ''}):
            code, result = self.invoke('--resume', kind='review')
        self.assertEqual(code, 2)
        self.assertEqual(result['error'], 'review_evidence_changed')
        self.assertEqual(len(self.calls()), 2)

    def test_explicit_review_files_bind_content_even_outside_git(self):
        self.env['ANSWER'] = '{"verdict":"approve","findings":[],"limitations":[]}'
        artifact = self.workspace / 'artifact.md'
        artifact.write_text('original content')
        args = ('--evidence-file', artifact.name)
        self.assertEqual(self.invoke(*args, kind='review')[0], 0)
        self.assertIn('artifact.md', self.calls()[-1][2])
        self.assertEqual(self.invoke(*args, '--resume', kind='review')[0], 0)
        self.assertEqual(len(self.calls()), 2)
        artifact.write_text('changed content')
        code, result = self.invoke(*args, '--resume', kind='review')
        self.assertEqual(code, 2)
        self.assertEqual(result['error'], 'review_evidence_changed')
        self.assertEqual(len(self.calls()), 2)

    def test_evidence_path_cannot_leave_workspace(self):
        (self.workspace / 'outside').symlink_to(self.prompt)
        for item in ('outside', '../brief.md', str(self.prompt), '.'):
            self.assertEqual(self.invoke('--evidence-file', item, kind='review')[0], 2)
        self.assertEqual(self.calls(), [])

    def test_changed_files_during_review_cannot_receive_approval(self):
        self.env['ANSWER'] = '{"verdict":"approve","findings":[],"limitations":[]}'
        snapshots = [{'head': 'aa'}, {'head': 'bb'}]
        with patch.object(runner, '_job_snapshot', side_effect=snapshots):
            code, result = self.invoke(kind='review')
        self.assertEqual(code, 2)
        self.assertEqual(result['status'], 'review_incomplete')
        self.assertEqual(result['error'], 'review_evidence_changed')
        self.assertNotIn('approve', result.get('text', ''))
        self.assertNotIn('approve', (self.run_dir / 'response.md').read_text())

    def test_review_detects_changes_even_when_redaction_masks_them(self):
        self.env['ANSWER'] = '{"verdict":"approve","findings":[],"limitations":[]}'
        self.env.update(OLD_SECRET='earlier-private-text', NEW_SECRET='later-private-text')
        snapshots = [{'diff': self.env['OLD_SECRET']}, {'diff': self.env['NEW_SECRET']}]
        with patch.object(runner, '_job_snapshot', side_effect=snapshots):
            code, result = self.invoke(kind='review')
        self.assertEqual((code, result.get('error')), (2, 'review_evidence_changed'))
        for file in self.run_dir.iterdir():
            self.assertNotIn('private-text', file.read_text())
