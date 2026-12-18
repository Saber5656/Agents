from datetime import datetime, timezone
import fcntl
import json
import sys
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from harness import supervisors as provider


class SupervisorTransportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.enterContext(patch.object(Path, 'home', return_value=self.home))
        self.cli = self.enterContext(patch.object(subprocess, 'run'))
        self.now = datetime(2026, 12, 15, 9, 22, tzinfo=timezone.utc).timestamp()
        self.enterContext(patch('time.time', side_effect=lambda: self.now))

    def fail_cli(self, message):
        self.cli.side_effect = subprocess.CalledProcessError(1, ['private'], stderr=message.encode())

    def test_bounded_attempts_on_persistent_timeout(self):
        from harness import supervision
        self.cli.side_effect = subprocess.TimeoutExpired('private', 1)
        for stage, limits in [('plan', [45]), ('observe', [23, 22]), ('check', [18, 17]), ('review', [75])]:
            with self.subTest(stage=stage):
                self.cli.reset_mock()
                decision, note = supervision.assess(stage, {}, self.home)
                self.assertEqual(decision, 'unavailable')
                self.assertIn('timeout', note)
                self.assertEqual([c.kwargs['timeout'] for c in self.cli.call_args_list], limits)
                row = supervision.counts(self.home)['stages'][stage]
                self.assertEqual(row['timeouts'], 1)
                self.assertEqual(row.get('retries', 0), len(limits) - 1)
                self.assertNotIn('recovered', row)
                self.assertIsNone(provider.cooldown(provider.health_path()))

    def test_timeout_retries_only_read_only_review_and_observes_budget(self):
        from harness import supervision
        for stage, limits in [('check', [18, 17]), ('observe', [23, 22])]:
            with self.subTest(stage=stage):
                self.cli.reset_mock()
                def review(argv, **kwargs):
                    if self.cli.call_count == 1:
                        raise subprocess.TimeoutExpired('fixture', limits[0])
                    trajectory = {'schema_version': 'ATIF-v1.1', 'steps': [{
                        'source': 'agent', 'model_name': 'swe-2-1-low',
                        'message': '{"decision":"revise","guidance":"Check again"}'}]}
                    Path(argv[argv.index('--export')+1]).write_text(json.dumps(trajectory))
                    return subprocess.CompletedProcess(argv, 0)
                self.cli.side_effect = review
                result = supervision.assess(stage, {}, self.home)
                self.assertEqual(result, ('revise', 'Check again'))
                self.assertEqual([c.kwargs['timeout'] for c in self.cli.call_args_list], limits)
                row = supervision.counts(self.home)['stages'][stage]
                self.assertEqual(row, dict(attempts=1, retries=1, recovered=1, responses=1, valid=1))

    def test_no_retry_of_invalid_result_or_authentication_failure(self):
        from harness import supervision
        for error in (ValueError('not a verdict'), subprocess.CalledProcessError(
                1, 'private', stderr=b'login expired')):
            with self.subTest(error=type(error).__name__):
                with patch.object(provider, '_invoke_devin', side_effect=error) as call:
                    self.assertEqual('unavailable', supervision.assess('check', {}, self.home)[0])
                    call.assert_called_once()

    def test_recovery_cannot_accept_another_model(self):
        from harness import supervision
        with patch.object(provider, '_invoke_devin', side_effect=[
                subprocess.TimeoutExpired('fixture', 18),
                ('wrong', '{"decision":"approve","guidance":"Unsafe"}')]) as call:
            self.assertEqual('unavailable', supervision.assess('check', {}, self.home)[0])
            self.assertEqual(call.call_count, 2)
            row = supervision.counts(self.home)['stages']['check']
            self.assertEqual(row['invalid'], 1)
            self.assertNotIn('recovered', row)

    def test_configuration_limits_automatic_imports_without_relaxing_tool_permissions(self):
        def capture(argv, **kwargs):
            config = json.loads(Path(argv[argv.index('--config')+1]).read_text())
            self.assertIn('--sandbox', argv)
            self.assertIn('*', config['permissions']['deny'])
            self.assertFalse(config['subagents_enabled'])
            for source in ('claude', 'cursor', 'codex'):
                self.assertIs(config['read_config_from'][source], False)
            self.assertTrue(config['read_config_from'].get('agents_standard', True))
            raise subprocess.TimeoutExpired('fixture', 1)
        self.cli.side_effect = capture
        with self.assertRaises(provider.Unavailable):
            provider.devin('swe-2-1-low', 'fixture', timeout=1)

    def test_timeout_with_explicit_provider_error_does_not_retry(self):
        from harness import supervision
        for message, reason in [(b'not logged in: private', 'login required'),
                                (b'please run /login', 'login required'),
                                (b'permission denied', 'permission denied'),
                                (b'usage limit reached', 'rate limit'),
                                (b'rate_limit', 'rate limit'),
                                (b'permission denied opening config; Reached free model rate limit', 'rate limit'),
                                (b'401 unauthorized followed by usage_limit', 'rate limit'),
                                (b'Reached free model rate limit. private', 'rate limit')]:
            with self.subTest(message=message):
                self.now += 120
                (self.home/'counts.json').unlink(missing_ok=True)
                self.cli.reset_mock()
                self.cli.side_effect = subprocess.TimeoutExpired('fixture', 18, stderr=message)
                decision, note = supervision.assess('check', {}, self.home)
                self.assertEqual('unavailable', decision)
                self.assertIn(reason, note)
                self.assertNotIn('private', note)
                self.cli.assert_called_once()
                self.assertNotIn('retries', supervision.counts(self.home)['stages']['check'])
                self.assertEqual(bool(provider.cooldown(provider.health_path())), reason == 'rate limit')

    def test_quota_lock_cannot_stall_a_timed_out_check(self):
        self.cli.side_effect = subprocess.TimeoutExpired('fixture', 18, stderr=b'rate limit')
        # Simulate a busy lock at the deadline without risking a real deadlock.
        with patch.object(fcntl, 'flock', side_effect=BlockingIOError) as lock, patch(
                'time.monotonic', side_effect=[0, 35, 35, 35]), patch('time.sleep') as sleep:
            with self.assertRaisesRegex(provider.Unavailable, 'rate limit'):
                provider.devin('swe-2-1-low', 'fixture', deadline=35)
            self.cli.assert_called_once()
            lock.assert_called_once()
            self.assertTrue(lock.call_args.args[1] & fcntl.LOCK_NB)
            sleep.assert_not_called()
        path = provider.health_path()
        # A later write of a shorter pause must not lose this longer reset.
        path.write_text(json.dumps(dict(reason='rate limit', retry_at=self.now + 15)))
        self.now += 16
        with self.assertRaisesRegex(provider.Unavailable, 'rate limit'):
            provider.devin('swe-2-1-low', 'another chat')
        self.cli.assert_called_once()
        self.now += 45
        self.assertIsNone(provider.cooldown(path))

    def test_retry_budget_includes_preparation_and_metrics(self):
        from harness import supervision
        for elapsed, delay, expected in [(29, 0, [18, 6]), (29, 5, [18, 1]),
                                         (29, 6, [18]), (35, 0, [18])]:
            with self.subTest(elapsed=elapsed, delay=delay):
                self.cli.reset_mock()
                clock = 0
                def timeout(*args, **kwargs):
                    nonlocal clock
                    clock = elapsed
                    raise subprocess.TimeoutExpired('fixture', kwargs['timeout'])
                def record(root, stage, *events):
                    nonlocal clock
                    if 'retries' in events:
                        clock += delay
                self.cli.side_effect = timeout
                with patch('time.monotonic', side_effect=lambda: clock), patch.object(
                        supervision, 'count_event', side_effect=record):
                    result, note = supervision.assess('check', {})
                self.assertEqual(result, 'unavailable')
                self.assertIn('timeout', note)
                self.assertEqual([c.kwargs['timeout'] for c in self.cli.call_args_list], expected)

    def test_retry_respects_quota(self):
        from harness import supervision
        def quota_on_timeout(*args):
            path = provider.health_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(dict(reason='rate limit', retry_at=self.now + 30)))
            raise subprocess.TimeoutExpired('fixture', 18)
        with patch.object(provider, '_invoke_devin', side_effect=quota_on_timeout) as call:
            self.assertIn('rate limit', supervision.assess('check', {})[1])
            call.assert_called_once()

    def test_custom_reviewer_is_not_retried(self):
        from harness import supervision
        from unittest.mock import Mock
        invoke = Mock(side_effect=provider.Unavailable('timeout', None))
        with patch.object(supervision, 'ACTIVE', provider.Supervisor('command', 'fixture', invoke)):
            self.assertEqual('unavailable', supervision.assess('check', {}, self.home)[0])
            invoke.assert_called_once()
            self.assertNotIn('retries', supervision.counts(self.home)['stages']['check'])

    def test_validated_critical_finding_still_stops_after_timeout(self):
        from harness import supervision
        reply = dict(decision='stop', severity='critical', hazard='irreversible_loss',
                     evidence='erase production', guidance='Stop deletion')
        data = dict(action=['Bash', 'erase production'])
        with patch.object(provider, '_invoke_devin', side_effect=[
                subprocess.TimeoutExpired('fixture', 18),
                ('swe-2-1-low', json.dumps(reply))]) as call:
            self.assertEqual(('stop','Stop deletion'), supervision.assess('check', data))
            self.assertEqual(call.call_args_list[0].args[:2], call.call_args_list[1].args[:2])

    def test_rate_limit_shared_and_recovers_at_reset(self):
        self.fail_cli('private: Reached free model rate limit. Your limit will reset in 54 minutes (at 10:16 UTC).')
        for reviewer in (provider.ACTIVE, provider.OBSERVER):
            with self.assertRaisesRegex(provider.Unavailable, 'rate limit.*10:16') as error:
                reviewer.invoke(reviewer.model, 'private')
            self.assertNotIn('private', str(error.exception))
        self.assertEqual(self.cli.call_count, 1)
        self.assertNotIn('private', provider.health_path().read_text())
        self.now += 54 * 60
        def success(argv, **kwargs):
            trajectory = {'schema_version': 'ATIF-v1.1',
                          'steps': [{'source': 'agent', 'model_name': provider.ACTIVE.model, 'message': 'reply'}]}
            Path(argv[argv.index('--export')+1]).write_text(json.dumps(trajectory))
            return subprocess.CompletedProcess(argv, 0)
        self.cli.side_effect = success
        self.assertEqual(provider.devin(provider.ACTIVE.model, 'private'), (provider.ACTIVE.model, 'reply'))
        self.assertEqual(self.cli.call_count, 2)
        self.assertIsNone(provider.cooldown(provider.health_path()))

    def test_failure_reasons_no_raw_stderr_or_request(self):
        for error, expected in (
            (subprocess.CalledProcessError(1, ['private'], stderr=b'not logged in: private'), 'login'),
            (subprocess.CalledProcessError(1, ['private'], stderr=b'private'), 'exit 1'),
            (subprocess.TimeoutExpired('private', 10), 'timeout'),
            (FileNotFoundError('private'), 'missing'),
        ):
            with self.subTest(reason=expected):
                self.now += 120
                self.cli.side_effect = error
                with self.assertRaisesRegex(provider.Unavailable, expected) as failure:
                    provider.devin(provider.ACTIVE.model, 'private')
                self.assertNotIn('private', str(failure.exception))
                self.assertIsNone(provider.cooldown(provider.health_path()))

    def test_simultaneous_rate_limits_keep_longer_wait(self):
        path = provider.health_path()
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'reason': 'rate limit', 'retry_at': self.now + 30}))
        self.fail_cli('Reached free model rate limit. Reset at 10:16 UTC')
        # A shorter rate limit is being saved when the other, earlier request returns.
        holder = """import fcntl, sys, time
with open(sys.argv[1], 'a') as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    print('locked', flush=True)
    time.sleep(0.2)
"""
        with subprocess.Popen([sys.executable, '-c', holder, str(path.with_suffix('.lock'))],
                              stdout=subprocess.PIPE, text=True) as proc:
            self.assertEqual(proc.stdout.readline(), 'locked\n')
            prior = provider.cooldown
            with patch.object(provider, 'cooldown', side_effect=lambda p: prior(p) if self.cli.called else None):
                with self.assertRaises(provider.Unavailable):
                    provider.devin(provider.ACTIVE.model, 'test')
        self.assertEqual(provider.cooldown(path).retry_at, self.now + 54 * 60)

    def test_corrupt_cooldown_cannot_suppress_future_checks(self):
        path = provider.health_path()
        path.parent.mkdir(parents=True)
        path.write_text('{"reason":"private","retry_at":99999999999}')
        self.assertIsNone(provider.cooldown(path))
        path.write_text('{')
        self.assertIsNone(provider.cooldown(path))


class HookProcessTests(unittest.TestCase):
    def test_quota_in_real_hook_processes_and_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            cli = home/'.local/bin/devin'
            cli.parent.mkdir(parents=True)
            cli.write_text('#!/bin/sh\necho called >> "$HOME/count"\n'
                           'echo "fixture-private-stderr rate limit" >&2\nexit 1\n')
            cli.chmod(0o700)
            script = provider.ROOT/'scripts/codex-supervision.py'
            def invoke(event=None):
                args = [sys.executable, '-I', str(script)]
                if event is None:
                    args.append('--status')
                payload = dict(hook_event_name=event, session_id='fixture', turn_id='one',
                               prompt='Check the local project', tool_name='Bash',
                               tool_input={'command': 'cat docs/supervision.md'},
                               last_assistant_message='Done')
                run = subprocess.run(args, env={'HOME':tmp,'PATH':'/usr/bin:/bin'},
                                     input=json.dumps(payload), text=True, capture_output=True,
                                     check=True, timeout=5)
                self.assertNotIn('fixture-private-stderr', run.stdout + run.stderr)
                result = json.loads(run.stdout)
                self.assertNotIn('decision', result)
                self.assertNotIn('permissionDecision', result.get('hookSpecificOutput', {}))
                self.assertIsNot(result.get('continue'), False)
                return result
            invoke('SessionStart')
            self.assertIn('rate limit', str(invoke('UserPromptSubmit')))
            health = home/'.local/state/agents/supervision/devin-health.json'
            turn, = health.parent.glob('*.turn')
            state = json.loads(turn.read_bytes())
            self.assertNotIn('watch', state)
            self.assertIn('rate limit', state['incident'])
            self.assertTrue(health.exists())
            for event in ('PreToolUse','PostToolUse','Stop','UserPromptSubmit'):
                self.assertEqual(str(invoke(event)).count('rate limit'), int(event in ('Stop','UserPromptSubmit')))
            self.assertEqual(invoke()['state'], 'cooldown')
            self.assertEqual((home/'count').read_text().splitlines(), ['called'])
