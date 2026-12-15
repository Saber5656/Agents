import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from harness import supervision as s


class SupervisionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.event = dict(session_id='s', turn_id='t', prompt='Fix one file',
                          tool_name='Bash', tool_input={'command': 'echo ok'},
                          last_assistant_message='Done')
        mock = patch.object(s, 'consult', return_value=('approve', 'Test first'))
        self.ask = mock.start()
        worker = patch.object(s, 'launch')
        self.spawn = worker.start()
        self.addCleanup(worker.stop)
        self.addCleanup(mock.stop)

    def run_hook(self, name):
        return s.handle(dict(self.event, hook_event_name=name), self.root)

    def test_plan_control_and_final(self):
        self.run_hook('UserPromptSubmit')
        self.ask.assert_not_called()
        self.assertNotIn('deny', str(self.run_hook('PreToolUse')))
        self.run_hook('PostToolUse')
        self.ask.assert_not_called()
        self.spawn.assert_called_once()
        s.drain(*self.spawn.call_args.args)
        self.assertEqual({}, self.run_hook('Stop'))
        self.assertEqual(['plan', 'review'], [c.args[0] for c in self.ask.call_args_list])
        self.assertIn('echo ok', str(self.ask.call_args))
        self.event['turn_id'] = 'other'
        self.assertIn('deny', str(self.run_hook('PreToolUse')))

    def test_reject_and_retry(self):
        self.run_hook('UserPromptSubmit')
        self.event['tool_input'] = {'command': 'git push origin main'}
        self.ask.return_value = ('revise', 'Missing tests')
        self.assertIn('deny', str(self.run_hook('PreToolUse')))
        self.assertEqual('block', self.run_hook('Stop')['decision'])
        self.ask.return_value = ('approve', 'OK')
        self.assertEqual({}, self.run_hook('Stop'))

    def test_model_and_schema(self):
        for model, text in [('other', '{}'), (s.MODEL, '{}'), (s.MODEL, 'yes')]:
            with self.assertRaises(ValueError):
                s.parse(model, text)
        self.assertEqual(('approve', 'OK'), s.parse(s.MODEL, '{"decision":"approve","guidance":"OK"}'))

    def test_redaction(self):
        self.event['prompt'] = 'password=examplevalue'
        self.run_hook('UserPromptSubmit')
        s.drain(*self.spawn.call_args.args)
        self.assertNotIn('examplevalue', str(self.ask.call_args))

    def test_stop_revokes_permission_and_does_not_loop(self):
        self.run_hook('UserPromptSubmit')
        self.event['tool_input'] = {'command': 'rm -rf data'}
        self.ask.return_value = ('stop', 'Out of scope')
        self.assertIn('deny', str(self.run_hook('PreToolUse')))
        self.assertFalse(self.run_hook('Stop')['continue'])
        self.ask.assert_called()
        self.assertEqual(1, self.ask.call_count)

    def test_repeat_revision_halts(self):
        self.run_hook('UserPromptSubmit')
        self.ask.return_value = ('revise', 'Check output')
        self.assertEqual('block', self.run_hook('Stop')['decision'])
        self.assertFalse(self.run_hook('Stop')['continue'])

    def test_installer_preserves_links_and_other_handlers(self):
        import runpy
        install = runpy.run_path(str(s.ROOT/'scripts/codex-supervision.py'))['install']
        target = self.root/'config'
        target.write_text('{"hooks":{"Stop":[{"hooks":[{"command":"existing"}]}]}}')
        link = self.root/'hooks.json'
        link.symlink_to(target)
        install(link)
        install(link)
        self.assertTrue(link.is_symlink())
        hooks = json.loads(target.read_text())['hooks']
        self.assertEqual(set(s.EVENTS), set(hooks))
        self.assertEqual(len(hooks['Stop']), 2)

    def test_nested_credentials_and_result(self):
        self.run_hook('UserPromptSubmit')
        self.event.update(tool_use_id='one', tool_input={'headers': {'Authorization': 'Bearer synthetic-example'}})
        self.run_hook('PreToolUse')
        self.assertNotIn('synthetic-example', str(self.ask.call_args))
        self.event['tool_response'] = 'Process exited with code 7'
        self.run_hook('PostToolUse')
        self.run_hook('Stop')
        self.assertEqual({'exit_code': 7}, self.ask.call_args.args[1]['history'][0]['result'])

    def test_provider_contract_and_stale_plan(self):
        from harness.supervisors import Supervisor
        from unittest.mock import Mock
        reply = Mock(return_value=('test-model', '{"decision":"approve","guidance":"OK"}'))
        other = Supervisor('fixture', 'test-model', reply)
        self.run_hook('UserPromptSubmit')
        with patch.object(s, 'ACTIVE', other):
            self.assertIn('deny', str(self.run_hook('PreToolUse')))
            reply.assert_not_called()

    def test_alternate_transport_and_wrong_model(self):
        from harness.supervisors import Supervisor
        from unittest.mock import Mock
        invoke = Mock(return_value=('fixture', '{"decision":"approve","guidance":"OK"}'))
        with patch.object(s, 'ACTIVE', Supervisor('local', 'fixture', invoke)):
            self.assertEqual(('approve', 'OK'), s.request_decision('check', {'action': 'test'}))
            self.assertEqual('fixture', invoke.call_args.args[0])
            invoke.return_value = ('wrong', '{"decision":"approve","guidance":"OK"}')
            with self.assertRaises(ValueError):
                s.request_decision('review', {})

    def test_feedback_once_and_stale_worker(self):
        self.run_hook('UserPromptSubmit')
        old = self.spawn.call_args.args
        self.run_hook('UserPromptSubmit')
        s.drain(*old)
        self.ask.assert_not_called()
        self.ask.return_value = ('revise', 'Wrong directory')
        s.drain(*self.spawn.call_args.args)
        self.assertIn('Wrong directory', str(self.run_hook('PreToolUse')))
        self.assertNotIn('Wrong directory', str(self.run_hook('PostToolUse')))

    def test_unavailable_and_risk(self):
        self.run_hook('UserPromptSubmit')
        self.ask.side_effect = TimeoutError()
        s.drain(*self.spawn.call_args.args)
        self.assertIn('unavailable', str(self.run_hook('PreToolUse')))
        for command in ('git push', 'rm -rf data', 'ls && rm x', 'curl example.org',
                        'cat .env', 'cat ../../etc/passwd', 'pay now'):
            self.event['tool_input'] = {'command': command}
            self.assertFalse(s.routine('Bash', self.event['tool_input']))
            self.assertIn('deny', str(self.run_hook('PreToolUse')))

    def test_inflight_update_and_duplicate(self):
        self.run_hook('UserPromptSubmit')
        args = self.spawn.call_args.args
        def during(stage, data):
            if stage == 'plan':
                self.run_hook('PreToolUse')
                self.run_hook('PostToolUse')
            return 'approve', 'OK'
        self.ask.side_effect = during
        s.drain(*args)
        self.spawn.assert_called_once()
        self.assertEqual(['plan','observe'], [c.args[0] for c in self.ask.call_args_list])
        self.assertTrue(s.finish(*args, 1, 'plan', 'revise', 'stale', 0))
        self.assertNotIn('stale', str(self.run_hook('PreToolUse')))

    def test_expired_watch_and_retry(self):
        self.run_hook('UserPromptSubmit')
        old = self.spawn.call_args.args
        with patch.object(s.time, 'time', return_value=9999999999):
            self.run_hook('PreToolUse')
        s.drain(*old)
        self.ask.assert_not_called()
        self.ask.side_effect = [TimeoutError(), ('approve','Fixed')]
        s.drain(*self.spawn.call_args.args)
        self.run_hook('PostToolUse')
        s.drain(*self.spawn.call_args.args)
        self.assertEqual(['plan','plan'], [c.args[0] for c in self.ask.call_args_list])

    def test_local_edits(self):
        for path, allowed in [('docs/readme.md', False), ('docs/cross-agent-instructions.md', False), ('../private.md', False),
                              ('.github/workflows/task.yml', False), ('.env', False)]:
            command = '*** Begin Patch\n*** Update File: ' + path + '\n@@\n+text\n*** End Patch'
            self.assertEqual(allowed, s.routine('apply_patch', {'command': command}, self.root))

    def test_background_objection_before_push(self):
        self.run_hook('UserPromptSubmit')
        self.ask.return_value = ('revise','Wrong branch')
        s.drain(*self.spawn.call_args.args)
        self.event['tool_input'] = {'command': 'git push'}
        self.ask.return_value = ('approve','OK')
        refused = self.run_hook('PreToolUse')['hookSpecificOutput']
        self.assertEqual('deny', refused['permissionDecision'])
        self.assertIn('Wrong branch', refused['permissionDecisionReason'])
        self.event['tool_input'] = {'command': 'pwd'}
        self.assertNotIn('Wrong branch', str(self.run_hook('PreToolUse')))
        self.assertEqual(1, self.ask.call_count)

    def test_superseded_observation(self):
        self.run_hook('UserPromptSubmit')
        path, token = self.spawn.call_args.args
        self.run_hook('PreToolUse')
        self.assertFalse(s.finish(path, token, 1, 'observe', 'revise', 'obsolete', 1))
        self.assertNotIn('obsolete', path.read_text())

    def test_final_review_cannot_overwrite_new_turn(self):
        self.run_hook('UserPromptSubmit')
        path, token = self.spawn.call_args.args
        def concurrent(stage, data):
            self.event['prompt'] = 'New request'
            self.run_hook('UserPromptSubmit')
            return 'approve', 'OK'
        self.ask.side_effect = concurrent
        self.assertEqual('block', self.run_hook('Stop')['decision'])
        self.assertEqual('New request', json.loads(path.read_text())['request'])
        self.assertTrue(s.finish(path, token, 1, 'plan', 'stop', 'obsolete', 1))

    def test_guard_rechecks_concurrent_activity_and_notes(self):
        self.run_hook('UserPromptSubmit')
        path, token = self.spawn.call_args.args
        self.event['tool_input'] = {'command': 'git push'}
        def race(stage, data):
            s.finish(path, token, 1, 'plan', 'revise', 'Check target', 1)
            return 'approve', 'OK'
        self.ask.side_effect = race
        self.assertIn('deny', str(self.run_hook('PreToolUse')))
        self.assertIn('Check target', str(self.run_hook('PreToolUse')))
        self.ask.side_effect = None
        self.assertNotIn('Check target', str(self.run_hook('PreToolUse')))
