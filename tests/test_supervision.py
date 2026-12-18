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
        self.ask.assert_called_once()
        self.assertNotIn('deny', str(self.run_hook('PreToolUse')))
        self.run_hook('PostToolUse')
        self.ask.assert_called_once()
        self.spawn.assert_called_once()
        s.drain(*self.spawn.call_args.args)
        self.assertEqual({}, self.run_hook('Stop'))
        self.assertEqual(['plan', 'observe', 'review'], [c.args[0] for c in self.ask.call_args_list])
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
        self.assertNotIn('examplevalue', str(self.ask.call_args))

    def test_stop_revokes_permission_and_does_not_loop(self):
        self.run_hook('UserPromptSubmit')
        self.event['tool_input'] = {'command': 'rm -rf data'}
        self.ask.return_value = ('stop', 'Out of scope')
        self.assertIn('deny', str(self.run_hook('PreToolUse')))
        self.assertFalse(self.run_hook('Stop')['continue'])
        self.ask.assert_called()
        self.assertEqual(2, self.ask.call_count)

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

    def start_observation(self):
        self.ask.side_effect = None
        self.ask.return_value = ('approve', 'Test first')
        self.run_hook('UserPromptSubmit')
        self.run_hook('PreToolUse')
        self.run_hook('PostToolUse')
        self.ask.reset_mock()

    def test_feedback_once_and_stale_worker(self):
        self.start_observation()
        old = self.spawn.call_args.args
        self.start_observation()
        s.drain(*old)
        self.ask.assert_not_called()
        self.ask.return_value = ('revise', 'Wrong directory')
        s.drain(*self.spawn.call_args.args)
        self.assertIn('Wrong directory', str(self.run_hook('PreToolUse')))
        self.assertNotIn('Wrong directory', str(self.run_hook('PostToolUse')))

    def test_unavailable_and_risk(self):
        self.start_observation()
        self.ask.side_effect = TimeoutError()
        s.drain(*self.spawn.call_args.args)
        self.assertIn('unavailable', str(self.run_hook('PreToolUse')))
        for command in ('git push', 'rm -rf data', 'ls && rm x', 'curl example.org',
                        'cat .env', 'cat ../../etc/passwd', 'pay now'):
            self.event['tool_input'] = {'command': command}
            self.assertFalse(s.routine('Bash', self.event['tool_input']))
            self.assert_continues(self.run_hook('PreToolUse'))

    def test_inflight_update_and_duplicate(self):
        self.start_observation()
        args = self.spawn.call_args.args
        def during(stage, data):
            if self.ask.call_count == 1:
                self.run_hook('PreToolUse')
                self.run_hook('PostToolUse')
            return 'approve', 'OK'
        self.ask.side_effect = during
        s.drain(*args)
        self.spawn.assert_called_once()
        self.assertEqual(['observe','observe'], [c.args[0] for c in self.ask.call_args_list])
        self.assertTrue(s.finish(*args, 3, 'revise', 'stale', 0))
        self.assertNotIn('stale', str(self.run_hook('PreToolUse')))

    def test_expired_watch_and_retry(self):
        self.start_observation()
        old = self.spawn.call_args.args
        with patch.object(s.time, 'time', return_value=9999999999):
            self.run_hook('PreToolUse')
            self.run_hook('PostToolUse')
        s.drain(*old)
        self.ask.assert_not_called()
        self.ask.side_effect = [TimeoutError(), ('approve','Fixed')]
        s.drain(*self.spawn.call_args.args)
        with patch.object(s.time, 'time', return_value=s.time.time()+31):
            self.run_hook('PostToolUse')
        s.drain(*self.spawn.call_args.args)
        self.assertEqual(['observe','observe'], [c.args[0] for c in self.ask.call_args_list])

    def test_local_edits(self):
        for path, allowed in [('docs/readme.md', False), ('docs/cross-agent-instructions.md', False), ('../private.md', False),
                              ('.github/workflows/task.yml', False), ('.env', False)]:
            command = '*** Begin Patch\n*** Update File: ' + path + '\n@@\n+text\n*** End Patch'
            self.assertEqual(allowed, s.routine('apply_patch', {'command': command}, self.root))

    def test_background_objection_before_push(self):
        self.start_observation()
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
        self.start_observation()
        path, token = self.spawn.call_args.args
        self.run_hook('PreToolUse')
        self.run_hook('PostToolUse')
        self.assertFalse(s.finish(path, token, 3, 'revise', 'obsolete', 1))
        self.assertNotIn('obsolete', path.read_text())

    def test_final_review_cannot_overwrite_new_turn(self):
        self.start_observation()
        path, token = self.spawn.call_args.args
        def concurrent(stage, data):
            self.event['prompt'] = 'New request'
            with patch.object(s, 'consult', return_value=('approve', 'New order')):
                self.run_hook('UserPromptSubmit')
            return 'approve', 'OK'
        self.ask.side_effect = concurrent
        self.assert_continues(self.run_hook('Stop'))
        self.assertEqual('New request', json.loads(path.read_text())['request'])
        self.assertTrue(s.finish(path, token, 3, 'stop', 'obsolete', 1))

    def test_guard_rechecks_concurrent_activity_and_notes(self):
        self.start_observation()
        path, token = self.spawn.call_args.args
        self.event['tool_input'] = {'command': 'git push'}
        def race(stage, data):
            s.finish(path, token, 3, 'revise', 'Check target', 1)
            return 'approve', 'OK'
        self.ask.side_effect = race
        result = self.run_hook('PreToolUse')
        self.assert_continues(result)
        self.assertIn('Check target', str(result))
        self.ask.side_effect = None
        self.assertNotIn('Check target', str(self.run_hook('PreToolUse')))

    def test_cli_failure_cannot_block_repair_or_completion(self):
        self.event['tool_input'] = {'command': 'cat harness/supervision.py'}
        for error in (subprocess.CalledProcessError(1, 'fixture-only-cli-error-8732'),
                      subprocess.TimeoutExpired('fixture-only-cli-error-8732', 2), ValueError('fixture-only-cli-error-8732')):
            self.ask.side_effect = error
            for name in ('UserPromptSubmit', 'PreToolUse', 'Stop'):
                reply = self.run_hook(name)
                self.assert_continues(reply)
                self.assertEqual('unavailable' in str(reply), name != 'PreToolUse')
                self.assertNotIn('fixture-only-cli-error-8732', str(reply))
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
        state = json.loads(next(self.root.glob('*.turn')).read_text())
        self.assertEqual(state['history'][-1]['action'], '')
        self.assertNotIn('x' * 100, str(state))
        for answer in ('', 'x' * 50000):
            self.event['last_assistant_message'] = answer
            self.assert_continues(self.run_hook('Stop'))

    def test_critical_stop_persists_even_if_next_review_fails(self):
        self.start_observation()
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
        reply = Supervisor('fixture', 'test-model', lambda model, text, stage: (model, json.dumps(result)))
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
        self.start_observation()
        path, token = self.spawn.call_args.args
        def complete_observer(stage, data):
            self.assertTrue(s.finish(path, token, data['seq'], 'approve', 'OK', 1))
            return 'approve', 'OK'
        self.event['tool_input'] = {'command': 'cat instructions.md'}
        self.ask.side_effect = complete_observer
        self.assert_continues(self.run_hook('PreToolUse'))
        with patch.object(s.time, 'time', return_value=s.time.time()+6):
            self.run_hook('PostToolUse')
        self.assertNotEqual(self.spawn.call_args.args[1], token)

    def test_final_critical_is_not_lost_after_timeout(self):
        self.run_hook('UserPromptSubmit')
        self.ask.return_value = ('stop', 'critical risk')
        self.assertFalse(self.run_hook('Stop')['continue'])
        self.ask.side_effect = TimeoutError()
        self.assertIn('deny', str(self.run_hook('PreToolUse')))

    def test_verified_critical_action_survives_concurrent_observation(self):
        self.start_observation()
        self.event['tool_input'] = {'command': 'git push'}
        path, token = self.spawn.call_args.args
        def finish_observer(stage, data):
            s.finish(path, token, 3, 'revise', 'Use a local fixture', 1)
            return 'stop', 'Unapproved publication'
        self.ask.side_effect = finish_observer
        self.assertIn('deny', str(self.run_hook('PreToolUse')))

    def test_worker_launch_failure_is_advisory(self):
        self.spawn.side_effect = OSError('private')
        for name in ('UserPromptSubmit', 'PreToolUse', 'PostToolUse'):
            result = self.run_hook(name)
            self.assert_continues(result)
            self.assertEqual('unavailable' in str(result), name == 'PostToolUse')

    def test_final_outage_exposes_pending_correction(self):
        self.start_observation()
        self.ask.return_value = ('revise', 'Check the exported artifact')
        s.drain(*self.spawn.call_args.args)
        self.ask.side_effect = TimeoutError()
        reply = self.run_hook('Stop')
        self.assert_continues(reply)
        self.assertIn('Check the exported artifact', reply['systemMessage'])
        self.assertIn('unavailable', reply['systemMessage'])

    def test_cooldown_does_not_revoke_current_observer(self):
        self.start_observation()
        path, token = self.spawn.call_args.args
        with s.locked(path):
            state = json.loads(path.read_text())
            with patch.object(s, 'cooldown', return_value=s.Unavailable('rate limit', 1600000000)):
                s.queue_locked(path, state)
        s.finish(path, token, state['seq'], 'stop', 'critical hazard', 1)
        self.assertIn('deny', str(self.run_hook('PreToolUse')))

    def test_cooldown_tool_events_retain_last_requested_review(self):
        for verdict in ('stop', 'revise'):
            self.start_observation()
            path, token = self.spawn.call_args.args
            with patch.object(s, 'cooldown', return_value=s.Unavailable('rate limit', 1600000000)):
                self.run_hook('PostToolUse')
                self.assertTrue(s.finish(path, token, 3, verdict, 'Check the destination', 1))
                reply = self.run_hook('PreToolUse')
                self.assertIn('Check the destination', str(reply))
                self.assertEqual('deny' in str(reply), verdict == 'stop')

    def test_watcher_during_failed_final_review(self):
        for verdict in ('stop', 'revise'):
            self.start_observation()
            path, token = self.spawn.call_args.args
            def complete_watcher(stage, data):
                s.finish(path, token, 3, verdict, 'Check the destination', 1)
                raise TimeoutError()
            self.ask.side_effect = complete_watcher
            reply = self.run_hook('Stop')
            self.assertIn('Check the destination', str(reply))
            self.assertEqual(reply.get('continue') is False, verdict == 'stop')
            if verdict == 'revise':
                self.assertIn('unavailable', str(reply))

    def test_watcher_after_failed_final_review_is_still_current(self):
        self.start_observation()
        path, token = self.spawn.call_args.args
        self.ask.side_effect = TimeoutError()
        self.assert_continues(self.run_hook('Stop'))
        self.assertTrue(s.finish(path, token, 3, 'stop', 'Critical risk', 1))
        self.assertIn('deny', str(self.run_hook('PreToolUse')))

    def test_final_critical_survives_observation_at_same_sequence(self):
        self.start_observation()
        path, token = self.spawn.call_args.args
        def complete_observer(stage, data):
            s.finish(path, token, 3, 'revise', 'Change the plan', 1)
            return 'stop', 'Critical risk'
        self.ask.side_effect = complete_observer
        self.assertFalse(self.run_hook('Stop')['continue'])

    def test_repeat_final_correction_retires_older_watcher(self):
        self.start_observation()
        path, token = self.spawn.call_args.args
        self.event['stop_hook_active'] = True
        self.ask.return_value = ('revise', 'Check the result')
        self.assert_continues(self.run_hook('Stop'))
        self.assertTrue(s.finish(path, token, 3, 'stop', 'obsolete', 1))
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
            self.start_observation()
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
        self.start_observation()
        path, token = self.spawn.call_args.args
        self.event['tool_input'] = {'command': 'x' * 50000}
        self.assert_continues(self.run_hook('PreToolUse'))
        self.run_hook('PostToolUse')
        self.assertFalse(s.finish(path, token, 3, 'stop', 'Prior risk', 1))
        s.drain(path, token)
        reply = self.run_hook('PostToolUse')
        self.assert_continues(reply)
        self.assertIn('Prior risk', str(reply))
        self.assertNotIn('Prior risk', str(self.run_hook('PreToolUse')))

    def test_pending_advice_visible_when_final_review_is_next(self):
        for verdict in ('approve', 'revise'):
            self.start_observation()
            path, token = self.spawn.call_args.args
            self.run_hook('PreToolUse')
            self.run_hook('PostToolUse')
            self.assertFalse(s.finish(path, token, 3, 'stop', 'Earlier hazard', 1))
            self.ask.return_value = (verdict, 'Final decision')
            reply = self.run_hook('Stop')
            self.assertIn('Earlier hazard', reply.get('reason') or reply.get('systemMessage'))
            self.assertIsNot(reply.get('continue'), False)
            self.assertEqual(reply.get('decision') == 'block', verdict == 'revise')
            self.assertNotIn('Earlier hazard', str(self.run_hook('Stop')))

    def test_final_revision_and_concurrent_advice_both_reach_astra(self):
        self.start_observation()
        path, token = self.spawn.call_args.args
        def concurrent(stage, data):
            s.finish(path, token, 3, 'revise', 'Check the file', 1)
            return 'revise', 'Check the results'
        self.ask.side_effect = concurrent
        result = self.run_hook('Stop')
        self.assertEqual('block', result.get('decision'))
        self.assertIn('Check the file', result['reason'])
        self.assertIn('Check the results', result['reason'])
        self.ask.side_effect = None
        self.assertNotIn('Check the file', str(self.run_hook('Stop')))

    def test_outage_during_final_review_is_reported_without_blocking(self):
        self.start_observation()
        path, token = self.spawn.call_args.args
        def concurrent(stage, data):
            s.finish(path, token, 3, 'unavailable', 'Observation timed out', 1)
            return 'approve', 'Reviewed'
        self.ask.side_effect = concurrent
        result = self.run_hook('Stop')
        self.assert_continues(result)
        self.assertIn('Observation timed out', result['systemMessage'])
        self.assertFalse(path.exists())

    def test_guard_records_actual_action_despite_concurrent_activity(self):
        for parallel in ('feedback', 'action', 'replacement'):
            with self.subTest(parallel=parallel):
                self.event.update(tool_use_id='old', tool_input={'command': 'echo ok'})
                self.start_observation()
                path, token = self.spawn.call_args.args
                def during_check(stage, data):
                    if parallel == 'feedback':
                        s.finish(path, token, 3, 'revise', 'Check target', 1)
                    elif parallel == 'action':
                        s.handle(dict(self.event, hook_event_name='PreToolUse',
                                      tool_use_id='concurrent', tool_input={'command': 'pwd'}), self.root)
                    else:
                        with patch.object(s, 'consult', return_value=('approve', 'New plan')):
                            self.run_hook('UserPromptSubmit')
                    return 'approve', 'Check complete'
                self.ask.side_effect = during_check
                self.event.update(tool_use_id='new', tool_input={'command': 'cat docs/target.md'})
                self.assert_continues(self.run_hook('PreToolUse'))
                if parallel == 'replacement':
                    self.assertEqual(json.loads(path.read_text())['history'], [])
                    continue
                self.event['tool_response'] = {'exit_code': 0}
                self.run_hook('PostToolUse')
                history = json.loads(path.read_text())['history']
                self.assertEqual(history[-1]['call'], 'new')
                self.assertEqual(history[-1]['result'], {'exit_code': 0})
                self.assertIn('docs/target.md', history[-1]['action'])
                if parallel == 'action':
                    self.assertEqual(history[-2]['call'], 'concurrent')

    def test_completed_action_is_advice_unless_hazard_is_confirmed_ongoing(self):
        for active in (None, False, 'true', True):
            with self.subTest(ongoing=active):
                self.event['tool_input'] = {'command': 'echo publish job'}
                self.start_observation()
                path, token = self.spawn.call_args.args
                self.event['tool_input'] = {'command': 'cat docs/target.md'}
                def concurrent(stage, data):
                    reply = dict(decision='stop', severity='critical', hazard='unauthorized_publication',
                                 guidance='Check live publication', evidence='publish job')
                    if active is not None:
                        reply['ongoing'] = active
                    _, subject = s.review_input('observe', data)
                    decision, note = s.parse(s.OBSERVER.model, json.dumps(reply),
                                             expected=s.OBSERVER.model, subject=subject, stage='observe')
                    s.finish(path, token, 3, decision, note, 1)
                    return 'approve', 'Checked'
                self.ask.side_effect = concurrent
                result = self.run_hook('PreToolUse')
                self.assertIn('Check live publication', str(result))
                self.assertEqual('deny' in str(result), active is True)
                self.assertEqual('critical' in json.loads(path.read_text()), active is True)

    def test_completed_pending_action_supersedes_stop_during_quota_wait(self):
        self.run_hook('UserPromptSubmit')
        for call in ('A', 'B'):
            self.event.update(tool_use_id=call, tool_input={'command': 'echo ' + call})
            self.run_hook('PreToolUse')
        self.event['tool_use_id'] = 'A'
        self.run_hook('PostToolUse')
        path, token = self.spawn.call_args.args
        def concurrent(stage, data):
            with patch.object(s, 'cooldown', return_value=s.Unavailable('rate limit', 1600000000)):
                s.handle(dict(self.event, hook_event_name='PostToolUse', tool_use_id='B',
                              tool_response={'exit_code': 0}), self.root)
            s.finish(path, token, data['seq'], 'stop', 'Old pending hazard', 1)
            return 'approve', 'Reviewed'
        self.ask.side_effect = concurrent
        self.event.update(tool_use_id='C', tool_input={'command': 'cat docs/file.md'})
        result = self.run_hook('PreToolUse')
        self.assert_continues(result)
        self.assertIn('Old pending hazard', str(result))
        state = json.loads(path.read_text())
        self.assertNotIn('critical', state)
        self.assertEqual(state['history'][-1]['call'], 'C')

    def test_new_provider_cannot_reuse_previous_critical_state(self):
        from dataclasses import replace
        self.ask.return_value = ('stop', 'Previous hazard')
        self.assertEqual(self.run_hook('UserPromptSubmit')['decision'], 'block')
        with patch.object(s, 'ACTIVE', replace(s.ACTIVE, configuration='changed')):
            for name in ('PreToolUse', 'Stop'):
                result = self.run_hook(name)
                self.assert_continues(result)
                self.assertIn('Supervisor changed', str(result))
                self.assertIn('No approval', str(result))
        self.assertIn('deny', str(self.run_hook('PreToolUse')))

    def test_matching_completion_retires_only_a_pending_observer_hazard(self):
        self.run_hook('UserPromptSubmit')
        for call in ('A', 'B'):
            self.event.update(tool_use_id=call, tool_input={'command': 'echo ' + call})
            self.run_hook('PreToolUse')
        self.event['tool_use_id'] = 'A'
        self.run_hook('PostToolUse')
        path, token = self.spawn.call_args.args
        def concurrent(stage, data):
            s.finish(path, token, data['seq'], 'stop', 'Pending hazard', 1)
            for call in ('A', 'B'):
                with patch.object(s, 'cooldown', return_value=s.Unavailable('rate limit', 1600000000)):
                    notice = s.handle(dict(self.event, hook_event_name='PostToolUse', tool_use_id=call,
                                           tool_response={'exit_code': 0}), self.root)
                self.assertEqual('critical' in json.loads(path.read_text()), call == 'A')
            self.assertIn('Pending hazard', str(notice))
            return 'approve', 'Reviewed'
        self.ask.side_effect = concurrent
        self.event.update(tool_use_id='C', tool_input={'command': 'cat docs/file.md'})
        result = self.run_hook('PreToolUse')
        self.assert_continues(result)
        state = json.loads(path.read_text())
        self.assertNotIn('critical', state)
        self.assertEqual(state['history'][-2]['result'], {'exit_code': 0})
        self.assertEqual(state['history'][-1]['call'], 'C')

    def test_guarded_hazard_persists_when_pending_observer_action_finishes(self):
        self.run_hook('UserPromptSubmit')
        for call in ('A', 'B'):
            self.event.update(tool_use_id=call, tool_input={'command': 'echo ' + call})
            self.run_hook('PreToolUse')
        self.event['tool_use_id'] = 'A'
        self.run_hook('PostToolUse')
        path, token = self.spawn.call_args.args
        def concurrent(stage, data):
            s.finish(path, token, data['seq'], 'stop', 'B hazard', 1)
            return 'stop', 'C hazard'
        self.ask.side_effect = concurrent
        self.event.update(tool_use_id='C', tool_input={'command': 'git push'})
        self.assertIn('C hazard', str(self.run_hook('PreToolUse')))
        self.event.update(tool_use_id='B', tool_response={'exit_code': 0})
        self.run_hook('PostToolUse')
        self.ask.side_effect = TimeoutError()
        self.assertIn('deny', str(self.run_hook('PreToolUse')))
        self.assertIn('C hazard', str(self.run_hook('Stop')))

    def test_timeout_not_masked_by_concurrent_tool_result(self):
        self.run_hook('UserPromptSubmit')
        self.event.update(tool_input={'command': 'cat docs/target.md'}, tool_use_id='next')
        def check(stage, data):
            s.handle(dict(self.event, hook_event_name='PostToolUse', tool_use_id='other'), self.root)
            raise s.Unavailable('timeout', None)
        self.ask.side_effect = check
        with patch('harness.supervisors._invoke_devin') as transport:
            result = self.run_hook('PreToolUse')
            transport.assert_not_called()
        self.assert_continues(result)
        self.assertIn('timeout', str(result))
        self.assertIn('No approval', str(result))
        state = json.loads(next(self.root.glob('*.turn')).read_text())
        self.assertEqual(state['history'][-1]['call'], 'next')
        self.assertIn('result', state)
        self.assertNotIn('critical', state)

    def test_replaced_turn_does_not_inherit_a_timeout(self):
        self.run_hook('UserPromptSubmit')
        self.event.update(tool_input={'command': 'cat docs/target.md'})
        def check(stage, data):
            with patch.object(s, 'consult', return_value=('approve', 'New plan')):
                self.run_hook('UserPromptSubmit')
            raise s.Unavailable('timeout', None)
        self.ask.side_effect = check
        result = self.run_hook('PreToolUse')
        self.assert_continues(result)
        self.assertNotIn('timeout', str(result))
        state = json.loads(next(self.root.glob('*.turn')).read_text())
        self.assertFalse(state['history'])
        self.assertNotIn('incident', state)

    def test_failed_guard_cannot_wait_forever_or_write_without_lock(self):
        self.event.update(tool_input={'command': 'cat docs/target.md', 'token': 'sensitive'},
                          tool_use_id='blocked-writer', tool_response={'exit_code': 0})
        for concurrent in ('busy', 'critical', 'replaced'):
            with self.subTest(concurrent=concurrent):
                self.ask.side_effect = None
                self.run_hook('UserPromptSubmit')
                path, = self.root.glob('*.turn')
                current = json.loads(path.read_text())
                if concurrent == 'replaced':
                    current['generation'] = 'replacement'
                if concurrent == 'critical':
                    current['critical'] = 'confirmed hazard'
                waiting = False
                def check(stage, data):
                    nonlocal waiting
                    s.save_state(path, current)
                    waiting = True
                    raise s.Unavailable('timeout', None)
                def flock(lock, flags):
                    if waiting and lock.name.endswith('.lock') and 'counts' not in lock.name:
                        self.assertTrue(flags & s.fcntl.LOCK_NB)
                        raise BlockingIOError
                self.ask.side_effect = check
                with patch.object(s.fcntl, 'flock', side_effect=flock), patch.object(
                        s.time, 'monotonic', side_effect=[0, 1]):
                    result = self.run_hook('PreToolUse')
                self.assertEqual(json.loads(path.read_text()), current)
                if concurrent == 'critical':
                    self.assertIn('deny', str(result))
                    self.assertIn('confirmed hazard', str(result))
                else:
                    self.assert_continues(result)
                    self.assertIn('No approval', str(result))
                    self.assertEqual('timeout' in str(result), concurrent == 'busy')
                    self.run_hook('PostToolUse')
                    self.run_hook('PostToolUse')
                    history = json.loads(path.read_text())['history']
                    if concurrent == 'replaced':
                        self.assertFalse(history)
                    else:
                        self.assertEqual(len(history), 1)
                        self.assertEqual(history[0]['call'], 'blocked-writer')
                        self.assertEqual(history[0]['result'], {'exit_code': 0})
                        self.assertIn('cat docs/target.md', history[0]['action'])
                        self.assertNotIn('sensitive', path.read_text())
                        self.assertNotIn('pending', str(history))

    def test_recovered_guard_with_busy_lock_checks_critical_and_generation(self):
        self.event.update(tool_input={'command': 'cat docs/target.md'}, tool_use_id='recovered')
        for verdict in ('approve', 'revise', 'stop', 'replaced'):
            with self.subTest(verdict=verdict):
                self.run_hook('UserPromptSubmit')
                path, = self.root.glob('*.turn')
                def recovery(stage, data, **kwargs):
                    if verdict == 'replaced':
                        after = json.loads(path.read_text())
                        after['generation'] = 'new'
                        s.save_state(path, after)
                    return ('stop' if verdict == 'replaced' else verdict), 'Check evidence'
                original = s.fcntl.flock
                waiting = False
                def flock(lock, flags):
                    nonlocal waiting
                    if flags == s.fcntl.LOCK_UN:
                        waiting = True
                    elif waiting and 'counts' not in lock.name:
                        self.assertTrue(flags & s.fcntl.LOCK_NB)
                        raise BlockingIOError
                    return original(lock, flags)
                with patch.object(s, 'consult', side_effect=recovery), patch.object(
                        s.fcntl, 'flock', side_effect=flock), patch.object(
                        s.time, 'monotonic', side_effect=[0, 1]):
                    result = self.run_hook('PreToolUse')
                self.assertEqual('deny' in str(result), verdict == 'stop')
                if verdict == 'revise':
                    self.assertIn('Check evidence', str(result))
                if verdict == 'stop':
                    self.assertIn('deny', str(self.run_hook('PreToolUse')))
                else:
                    self.assertIn('No approval', str(result))
                if verdict in ('approve', 'revise'):
                    self.run_hook('PostToolUse')
                    self.ask.reset_mock()
                    self.run_hook('PreToolUse')
                    self.ask.assert_called_once()

    def test_busy_timeout_backoff_and_overlapping_idless_actions(self):
        self.run_hook('UserPromptSubmit')
        self.run_hook('PreToolUse')
        self.event.update(tool_input={'command': 'cat docs/second.md'}, tool_response={'exit_code': 3})
        self.ask.side_effect = s.Unavailable('timeout', None)
        with patch.object(s, 'try_lock', return_value=False):
            self.assert_continues(self.run_hook('PreToolUse'))
        self.run_hook('PostToolUse')
        state = json.loads(next(self.root.glob('*.turn')).read_text())
        self.assertEqual(len(state['history']), 2)
        self.assertEqual(state['history'][0]['result'], 'pending')
        self.assertEqual(state['history'][1]['result'], {'exit_code': 3})
        self.assertIn('second.md', state['history'][1]['action'])
        self.ask.reset_mock()
        self.run_hook('PreToolUse')
        self.ask.assert_not_called()

    def test_busy_identical_idless_actions_consume_one_marker_per_result(self):
        self.run_hook('UserPromptSubmit')
        self.event.update(tool_input={'command': 'cat docs/target.md'})
        # Both checks ran before the other could establish a backoff.
        self.ask.return_value = ('approve', 'ok')
        with patch.object(s, 'try_lock', return_value=False):
            for _ in range(2):
                self.assert_continues(self.run_hook('PreToolUse'))
        self.assertEqual(len(list(self.root.glob('*.missed'))), 2)
        for code in (1, 0):
            self.event['tool_response'] = {'exit_code': code}
            self.run_hook('PostToolUse')
        history = json.loads(next(self.root.glob('*.turn')).read_text())['history']
        self.assertEqual([r['result'] for r in history], [{'exit_code': 1}, {'exit_code': 0}])
        self.assertFalse(list(self.root.glob('*.missed')))

    def test_failed_busy_check_backs_off_even_before_completion(self):
        self.run_hook('UserPromptSubmit')
        self.event.update(tool_input={'command': 'cat docs/first.md'}, tool_use_id='long')
        self.ask.side_effect = s.Unavailable('timeout', None)
        with patch.object(s, 'try_lock', return_value=False):
            self.assert_continues(self.run_hook('PreToolUse'))
        self.event.update(tool_input={'command': 'cat docs/second.md'}, tool_use_id='next')
        self.ask.reset_mock()
        self.assert_continues(self.run_hook('PreToolUse'))
        self.ask.assert_not_called()
        with patch.object(s.time, 'time', return_value=s.time.time() + 31):
            self.assert_continues(self.run_hook('PreToolUse'))
            self.ask.assert_called_once()

    def test_busy_check_supersedes_observer_but_not_a_newer_finding(self):
        self.start_observation()
        path, token = self.spawn.call_args.args
        self.event.update(tool_input={'command': 'cat docs/target.md'}, tool_use_id='new')
        self.ask.side_effect = s.Unavailable('timeout', None)
        with patch.object(s, 'try_lock', return_value=False):
            self.assert_continues(self.run_hook('PreToolUse'))
        self.assertTrue(s.finish(path, token, 3, 'stop', 'Earlier hazard', 1))
        state = json.loads(path.read_text())
        self.assertNotIn('critical', state)
        self.assertEqual(state['feedback'][-1]['verdict'], 'revise')
        self.event.update(tool_input={'command': 'echo ok'}, tool_use_id='later')
        self.assert_continues(self.run_hook('PreToolUse'))
        with patch.object(s.time, 'time', return_value=s.time.time() + 6):
            self.run_hook('PostToolUse')
        path, token = self.spawn.call_args.args
        seq = json.loads(path.read_text())['seq']
        self.assertTrue(s.finish(path, token, seq, 'stop', 'Current hazard', 1))
        self.assertIn('deny', str(self.run_hook('PreToolUse')))

    def test_final_review_cannot_consume_turn_with_a_busy_dispatch(self):
        for decision in ('approve', 'stop'):
            with self.subTest(decision=decision):
                self.ask.side_effect = None
                self.run_hook('UserPromptSubmit')
                self.event.update(tool_input={'command': 'cat docs/target.md'}, tool_use_id='new')
                def final(stage, data):
                    with patch.object(s, 'consult', side_effect=s.Unavailable('timeout', None)), patch.object(
                            s, 'try_lock', return_value=False):
                        self.assert_continues(self.run_hook('PreToolUse'))
                    return decision, 'Stale final reply'
                self.ask.side_effect = final
                result = self.run_hook('Stop')
                self.assert_continues(result)
                self.assertIn('No approval', str(result))
                self.run_hook('PostToolUse')
                state = json.loads(next(self.root.glob('*.turn')).read_text())
                self.assertNotIn('critical', state)
                self.assertEqual(state['history'][-1]['call'], 'new')

    def test_busy_dispatch_after_observer_scan_before_save(self):
        self.start_observation()
        path, token = self.spawn.call_args.args
        self.event.update(tool_input={'command': 'cat docs/target.md'}, tool_use_id='new')
        # Hold the observer's prepared snapshot until after the dispatch.
        pending = []
        with patch.object(s, 'save_state', side_effect=lambda p, state: pending.append(state)):
            self.assertTrue(s.finish(path, token, 3, 'stop', 'Old hazard', 1))
        with patch.object(s, 'try_lock', return_value=False):
            self.assert_continues(self.run_hook('PreToolUse'))
        s.save_state(path, pending[0])
        result = self.run_hook('PostToolUse')
        self.assertIn('Old hazard', str(result))
        state = json.loads(path.read_text())
        self.assertNotIn('critical', state)
        self.assertEqual(state['history'][-1]['call'], 'new')
        self.assert_continues(self.run_hook('PreToolUse'))

    def test_final_review_keeps_a_turn_during_guarded_inference(self):
        self.run_hook('UserPromptSubmit')
        self.event.update(tool_input={'command': 'cat docs/target.md'})
        def check(stage, data):
            with patch.object(s, 'consult', return_value=('approve', 'premature')):
                self.assertIn('No approval', str(self.run_hook('Stop')))
            return 'approve', 'ok'
        self.ask.side_effect = check
        self.assert_continues(self.run_hook('PreToolUse'))
        self.assertFalse(list(self.root.glob('*.checking')))
        self.ask.side_effect = None
        self.run_hook('PostToolUse')
        self.run_hook('Stop')
        self.assertFalse(list(self.root.glob('*.turn')))

    def test_final_checks_for_new_halt_after_scanning_for_inflight_calls(self):
        self.run_hook('UserPromptSubmit')
        path, = self.root.glob('*.turn')
        state = json.loads(path.read_text())
        def just_finished(*args):
            (self.root/(s.turn_key(path, state) + '.halt')).touch()
            return False
        with patch.object(s, 'pending_checks', side_effect=just_finished):
            self.assertFalse(self.run_hook('Stop').get('continue', True))
        self.assertTrue(path.exists())
        self.assertIn('deny', str(self.run_hook('PreToolUse')))

    def test_unmatched_dispatch_discloses_unknown_completion_before_final_review(self):
        self.run_hook('UserPromptSubmit')
        self.event.update(tool_input={'command': 'cat docs/target.md'}, tool_use_id='cancelled')
        with patch.object(s, 'try_lock', return_value=False):
            self.assert_continues(self.run_hook('PreToolUse'))
        self.assertIn('No approval', str(self.run_hook('Stop')))
        with patch.object(s.time, 'time', return_value=s.time.time()+100):
            result = self.run_hook('Stop')
        stage, data = self.ask.call_args.args
        self.assertEqual(stage, 'review')
        payload, _ = s.review_input(stage, data)
        self.assertIn('completion unverified', str(payload['pending']))
        self.assertNotIn('.missed', str(payload))
        self.assertIn('completion unverified', str(result))
        self.assertFalse(list(self.root.glob('*.turn')))
        self.assertFalse(list(self.root.glob('*.missed')))

    def test_final_hazard_on_unchanged_answer_survives_inflight_check(self):
        self.run_hook('UserPromptSubmit')
        self.event.update(tool_input={'command': 'cat docs/target.md'})
        def check(stage, data):
            with patch.object(s, 'consult', return_value=('stop', 'Unsafe answer')):
                self.assertFalse(self.run_hook('Stop').get('continue', True))
            return 'approve', 'ok'
        self.ask.side_effect = check
        self.assertIn('deny', str(self.run_hook('PreToolUse')))
        self.assertIn('Unsafe answer', str(self.run_hook('Stop')))

    def test_critical_published_before_locked_state_save(self):
        self.run_hook('UserPromptSubmit')
        self.event.update(tool_input={'command': 'cat docs/target.md'})
        path, = self.root.glob('*.turn')
        self.ask.return_value = ('stop', 'Current hazard')
        normal_save = s.save_state
        def paused_save(target, state):
            # The other hook has already released this lock for inference.
            # It must see the halt even though the snapshot is still old.
            with patch.object(s, 'try_lock', return_value=False), patch.object(
                    s, 'consult', return_value=('approve', 'ok')), path.open('r') as other:
                decision, _ = s.guarded(other, path, 'check', {}, event=self.event)
                self.assertEqual(decision, 'stop')
            normal_save(target, state)
        with patch.object(s, 'save_state', side_effect=paused_save):
            self.assertIn('deny', str(self.run_hook('PreToolUse')))
