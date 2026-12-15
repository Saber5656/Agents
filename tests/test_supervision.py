import json
import io
import subprocess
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

    def assert_continues(self, result):
        self.assertNotIn('decision', result)
        self.assertNotIn('permissionDecision', result.get('hookSpecificOutput', {}))
        self.assertIsNot(result.get('continue'), False)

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
        self.assert_continues(self.run_hook('PreToolUse'))

    def test_correction_and_retry(self):
        self.run_hook('UserPromptSubmit')
        self.event['tool_input'] = {'command': 'git push origin main'}
        self.ask.return_value = ('revise', 'Missing tests')
        result = self.run_hook('PreToolUse')
        self.assert_continues(result)
        self.assertIn('Missing tests', str(result))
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

    def test_repeat_revision_warns_without_loop(self):
        self.run_hook('UserPromptSubmit')
        self.ask.return_value = ('revise', 'Check output')
        self.assertEqual('block', self.run_hook('Stop')['decision'])
        result = self.run_hook('Stop')
        self.assert_continues(result)
        self.assertIn('Check output', result['systemMessage'])

    def test_installer_preserves_links_and_other_handlers(self):
        import runpy
        install = runpy.run_path(str(s.ROOT/'scripts/codex-supervision.py'))['install']
        target = self.root/'config'
        target.write_text('{"hooks":{"Stop":[{"hooks":[{"command":"existing"}]}]}}')
        link = self.root/'hooks.json'
        link.symlink_to(target)
        install(link)
        config = json.loads(target.read_text())
        config['hooks']['Stop'][1]['hooks'][0]['onFailure'] = 'block'
        target.write_text(json.dumps(config))
        install(link)
        install(link)
        self.assertTrue(link.is_symlink())
        hooks = json.loads(target.read_text())['hooks']
        self.assertEqual(set(s.EVENTS), set(hooks))
        self.assertEqual(len(hooks['Stop']), 2)
        self.assertEqual(hooks['Stop'][0]['hooks'], [{'command': 'existing'}])
        for event in hooks.values():
            self.assertEqual(event[-1]['hooks'][0]['onFailure'], 'continue')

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
            self.assert_continues(self.run_hook('PreToolUse'))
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
            self.assert_continues(self.run_hook('PreToolUse'))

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
        result = self.run_hook('PreToolUse')
        self.assert_continues(result)
        self.assertIn('Wrong branch', result['hookSpecificOutput']['additionalContext'])
        self.event['tool_input'] = {'command': 'pwd'}
        self.assertNotIn('Wrong branch', str(self.run_hook('PreToolUse')))
        self.assertEqual(2, self.ask.call_count)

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
        self.assert_continues(self.run_hook('Stop'))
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
        self.assert_continues(self.run_hook('PreToolUse'))
        self.assertIn('Check target', str(self.run_hook('PreToolUse')))
        self.ask.side_effect = None
        self.assertNotIn('Check target', str(self.run_hook('PreToolUse')))

    def test_cli_failure_cannot_block_repair_or_completion(self):
        self.event['tool_input'] = {'command': 'cat harness/supervision.py'}
        for error in (subprocess.CalledProcessError(1, 'private'),
                      subprocess.TimeoutExpired('private', 2), ValueError('private')):
            self.ask.side_effect = error
            self.run_hook('UserPromptSubmit')
            for name in ('PreToolUse', 'Stop'):
                reply = self.run_hook(name)
                self.assert_continues(reply)
                self.assertIn('unavailable', str(reply))
                self.assertNotIn('private', str(reply))
            self.assertIn('systemMessage', reply)

    def test_missing_state_and_oversized_input_never_block(self):
        for name in ('PreToolUse', 'PostToolUse', 'Stop'):
            self.assert_continues(self.run_hook(name))
        self.event['prompt'] = 'x' * 50000
        self.assert_continues(self.run_hook('UserPromptSubmit'))
        self.event['prompt'] = 'Repair'
        self.run_hook('UserPromptSubmit')
        self.event['tool_input'] = {'command': 'x' * 50000}
        reply = self.run_hook('PreToolUse')
        self.assert_continues(reply)
        self.assertIn('too long', str(reply))
        state = json.loads(self.spawn.call_args.args[0].read_text())
        self.assertEqual(state['history'][-1]['action'], '')
        self.assertNotIn('x' * 100, str(state))
        for answer in ('', 'x' * 50000):
            self.event['last_assistant_message'] = answer
            self.assert_continues(self.run_hook('Stop'))

    def test_critical_stop_persists_even_if_next_review_fails(self):
        self.run_hook('UserPromptSubmit')
        self.ask.return_value = ('stop', 'Unapproved destructive operation')
        s.drain(*self.spawn.call_args.args)
        self.run_hook('PostToolUse')
        self.ask.side_effect = TimeoutError()
        for action in ('pwd', 'git push'):
            self.event['tool_input'] = {'command': action}
            self.assertIn('deny', str(self.run_hook('PreToolUse')))
        self.assertFalse(self.run_hook('Stop')['continue'])
        self.assert_continues(self.run_hook('UserPromptSubmit'))
        self.assert_continues(self.run_hook('PreToolUse'))

    def test_only_verified_critical_stop(self):
        for raw in ('{"decision":"stop","guidance":"maybe"}',
                    '{"decision":"stop","severity":"low","guidance":"maybe"}',
                    '{"decision":"approve","decision":"stop","severity":"critical","guidance":"ambiguous"}'):
            with self.assertRaises(ValueError):
                s.parse(s.MODEL, raw)
        with self.assertRaises(ValueError):
            s.parse(s.MODEL, '{"decision":"stop","severity":"critical","guidance":"Missing tests"}')

    def test_confirmed_hazard_needs_evidence_from_current_action(self):
        from harness.supervisors import Supervisor
        result = dict(decision='stop', severity='critical', hazard='irreversible_loss',
                      evidence='erase production', guidance='Stop the deletion')
        reply = Supervisor('fixture', 'test-model', lambda model, text: (model, json.dumps(result)))
        action = dict(action=['Bash', '{"command":"erase production"}'])
        with patch.object(s, 'ACTIVE', reply):
            self.assertEqual(('stop', 'Stop the deletion'), s.request_decision('check', action))
            self.assertEqual('unavailable', self.live_assess('check', dict(request='erase production',
                                                                          action=['Bash', 'pwd']))[0])
            for key, bad in [('hazard', 'missing_tests'), ('evidence', ''), ('evidence', 'unrelated')]:
                with patch.dict(result, {key: bad}):
                    self.assertEqual('unavailable', self.live_assess('check', action)[0])

    def live_assess(self, stage, data):
        with patch.object(s, 'consult', s.request_decision):
            return s.assess(stage, data)

    def test_errors_do_not_return_host_blocking_exit_or_approval(self):
        for name in s.EVENTS:
            with patch.object(s, 'handle', side_effect=OSError('private')), \
                    patch('sys.stdin', io.StringIO(json.dumps({'hook_event_name': name}))), \
                    patch('sys.stdout', new_callable=io.StringIO) as stdout:
                self.assertEqual(s.main(), 0)
                result = json.loads(stdout.getvalue())
                self.assert_continues(result)
                self.assertIn('unavailable', str(result))
                self.assertNotIn('private', str(result))

    def test_pending_observer_finishes_during_check_without_losing_new_work(self):
        self.run_hook('UserPromptSubmit')
        s.drain(*self.spawn.call_args.args)
        self.run_hook('PreToolUse')
        path, token = self.spawn.call_args.args
        def complete_observer(stage, data):
            self.assertTrue(s.finish(path, token, data['seq'], 'observe', 'approve', 'OK', 1))
            return 'approve', 'OK'
        self.event['tool_input'] = {'command': 'cat instructions.md'}
        self.ask.side_effect = complete_observer
        self.assert_continues(self.run_hook('PreToolUse'))
        self.assertNotEqual(self.spawn.call_args.args[1], token)

    def test_final_critical_is_not_lost_after_timeout(self):
        self.run_hook('UserPromptSubmit')
        self.ask.return_value = ('stop', 'critical risk')
        self.assertFalse(self.run_hook('Stop')['continue'])
        self.ask.side_effect = TimeoutError()
        self.assertIn('deny', str(self.run_hook('PreToolUse')))

    def test_verified_critical_action_survives_concurrent_plan(self):
        self.run_hook('UserPromptSubmit')
        self.event['tool_input'] = {'command': 'git push'}
        path, token = self.spawn.call_args.args
        def finish_plan(stage, data):
            s.finish(path, token, 1, 'plan', 'approve', 'Use a local fixture', 1)
            return 'stop', 'Unapproved publication'
        self.ask.side_effect = finish_plan
        self.assertIn('deny', str(self.run_hook('PreToolUse')))

    def test_worker_launch_failure_is_advisory(self):
        self.spawn.side_effect = OSError('private')
        for name in ('UserPromptSubmit', 'PreToolUse', 'PostToolUse'):
            result = self.run_hook(name)
            self.assert_continues(result)
            self.assertIn('unavailable', str(result))

    def test_final_outage_exposes_pending_correction(self):
        self.run_hook('UserPromptSubmit')
        self.ask.return_value = ('revise', 'Check the exported artifact')
        s.drain(*self.spawn.call_args.args)
        self.ask.side_effect = TimeoutError()
        reply = self.run_hook('Stop')
        self.assert_continues(reply)
        self.assertIn('Check the exported artifact', reply['systemMessage'])
        self.assertIn('unavailable', reply['systemMessage'])

    def test_cooldown_does_not_revoke_current_observer(self):
        self.run_hook('UserPromptSubmit')
        path, token = self.spawn.call_args.args
        with s.locked(path):
            state = json.loads(path.read_text())
            with patch.object(s, 'cooldown', return_value=s.Unavailable('rate limit', 1600000000)):
                s.queue_locked(path, state)
        s.finish(path, token, state['seq'], 'plan', 'stop', 'critical hazard', 1)
        self.assertIn('deny', str(self.run_hook('PreToolUse')))

    def test_cooldown_tool_events_retain_last_requested_review(self):
        for verdict in ('stop', 'revise'):
            self.run_hook('UserPromptSubmit')
            path, token = self.spawn.call_args.args
            with patch.object(s, 'cooldown', return_value=s.Unavailable('rate limit', 1600000000)):
                self.run_hook('PreToolUse')
                self.run_hook('PostToolUse')
                self.assertTrue(s.finish(path, token, 1, 'plan', verdict, 'Check the destination', 1))
                reply = self.run_hook('PreToolUse')
                self.assertIn('Check the destination', str(reply))
                self.assertEqual('deny' in str(reply), verdict == 'stop')

    def test_watcher_during_failed_final_review(self):
        for verdict in ('stop', 'revise'):
            self.run_hook('UserPromptSubmit')
            path, token = self.spawn.call_args.args
            def complete_watcher(stage, data):
                s.finish(path, token, 1, 'plan', verdict, 'Check the destination', 1)
                raise TimeoutError()
            self.ask.side_effect = complete_watcher
            reply = self.run_hook('Stop')
            self.assertIn('Check the destination', str(reply))
            self.assertEqual(reply.get('continue') is False, verdict == 'stop')
            if verdict == 'revise':
                self.assertIn('unavailable', str(reply))

    def test_watcher_after_failed_final_review_is_still_current(self):
        self.run_hook('UserPromptSubmit')
        path, token = self.spawn.call_args.args
        self.ask.side_effect = TimeoutError()
        self.assert_continues(self.run_hook('Stop'))
        self.assertTrue(s.finish(path, token, 1, 'plan', 'stop', 'Critical risk', 1))
        self.assertIn('deny', str(self.run_hook('PreToolUse')))

    def test_final_critical_survives_plan_at_same_sequence(self):
        self.run_hook('UserPromptSubmit')
        path, token = self.spawn.call_args.args
        def complete_plan(stage, data):
            s.finish(path, token, 1, 'plan', 'approve', 'Plan', 1)
            return 'stop', 'Critical risk'
        self.ask.side_effect = complete_plan
        self.assertFalse(self.run_hook('Stop')['continue'])

    def test_repeat_final_correction_retires_older_watcher(self):
        self.run_hook('UserPromptSubmit')
        path, token = self.spawn.call_args.args
        self.event['stop_hook_active'] = True
        self.ask.return_value = ('revise', 'Check the result')
        self.assert_continues(self.run_hook('Stop'))
        self.assertTrue(s.finish(path, token, 1, 'plan', 'stop', 'obsolete', 1))
        self.assert_continues(self.run_hook('PreToolUse'))

    def test_non_json_constant_cannot_trigger_critical(self):
        for constant in ('NaN', 'Infinity', '-Infinity'):
            payload = ('{"decision":"stop","severity":"critical","hazard":"irreversible_loss",'
                       '"evidence":"erase production","guidance":"Stop","extra":' + constant + '}')
            with self.assertRaises(ValueError):
                s.parse(s.MODEL, payload, subject='erase production')

    def test_cooldown_observation_only_halts_for_same_action(self):
        for newer_action in ('regular', 'oversized', None):
            self.event['tool_input'] = {'command': 'echo ok'}
            self.run_hook('UserPromptSubmit')
            self.ask.side_effect = None
            s.drain(*self.spawn.call_args.args)
            self.run_hook('PreToolUse')
            def later(stage, data):
                with patch.object(s, 'cooldown', return_value=s.Unavailable('rate limit', 1600000000)):
                    if newer_action:
                        if newer_action == 'oversized':
                            self.event['tool_input'] = {'command': 'x' * 50000}
                        self.run_hook('PreToolUse')
                        self.event['tool_input'] = {'command': 'echo ok'}
                    self.run_hook('PostToolUse')
                return 'stop', 'Recheck the earlier action'
            self.ask.side_effect = later
            s.drain(*self.spawn.call_args.args)
            reply = self.run_hook('PreToolUse')
            self.assertIn('Recheck the earlier action', str(reply))
            self.assertEqual('deny' in str(reply), not newer_action)

    def test_superseded_critical_is_advice_even_outside_cooldown(self):
        self.run_hook('UserPromptSubmit')
        s.drain(*self.spawn.call_args.args)
        self.run_hook('PreToolUse')
        path, token = self.spawn.call_args.args
        self.event['tool_input'] = {'command': 'x' * 50000}
        self.assert_continues(self.run_hook('PreToolUse'))
        self.assertFalse(s.finish(path, token, 2, 'observe', 'stop', 'Prior risk', 1))
        s.drain(path, token)
        reply = self.run_hook('PostToolUse')
        self.assert_continues(reply)
        self.assertIn('Prior risk', str(reply))
        self.assertNotIn('Prior risk', str(self.run_hook('PreToolUse')))

    def test_pending_advice_visible_when_final_review_is_next(self):
        for verdict in ('approve', 'revise'):
            self.run_hook('UserPromptSubmit')
            path, token = self.spawn.call_args.args
            self.run_hook('PreToolUse')
            self.assertFalse(s.finish(path, token, 1, 'plan', 'stop', 'Earlier hazard', 1))
            self.ask.return_value = (verdict, 'Final decision')
            reply = self.run_hook('Stop')
            self.assertIn('Earlier hazard', reply['systemMessage'])
            self.assertIsNot(reply.get('continue'), False)
            self.assertEqual(reply.get('decision') == 'block', verdict == 'revise')
            self.assertNotIn('Earlier hazard', str(self.run_hook('Stop')))
