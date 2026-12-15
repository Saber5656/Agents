from datetime import datetime, timezone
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

    def test_only_final_review_uses_the_longer_timeout(self):
        from harness import supervision
        self.cli.side_effect = subprocess.TimeoutExpired('private', 1)
        for stage, limit in [('plan', 25), ('observe', 25), ('check', 25), ('review', 75)]:
            with self.subTest(stage=stage):
                self.now += 120
                decision, note = supervision.assess(stage, {})
                self.assertEqual(decision, 'unavailable')
                self.assertIn('timeout', note)
                self.assertEqual(self.cli.call_args.kwargs['timeout'], limit)
                self.assertEqual(provider.cooldown(provider.health_path()).reason, 'timeout')
        self.assertEqual(self.cli.call_count, 4)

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

    def test_simultaneous_quota_and_short_timeout_keep_longer_wait(self):
        path = provider.health_path()
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'reason': 'timeout', 'retry_at': self.now + 30}))
        self.fail_cli('Reached free model rate limit. Reset at 10:16 UTC')
        # A timeout is being saved when the other, earlier request returns.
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
        self.assertEqual(provider.cooldown(path).reason, 'rate limit')

    def test_corrupt_cooldown_cannot_suppress_future_checks(self):
        path = provider.health_path()
        path.parent.mkdir(parents=True)
        path.write_text('{"reason":"private","retry_at":99999999999}')
        self.assertIsNone(provider.cooldown(path))
        path.write_text('{')
        self.assertIsNone(provider.cooldown(path))


class HookProcessTests(unittest.TestCase):
    def test_quota_in_real_hook_processes_and_status(self):
        from time import monotonic, sleep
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
            invoke('UserPromptSubmit')
            health = home/'.local/state/agents/supervision/devin-health.json'
            # The worker writes the cooldown before posting the same warning.
            # Exercise both sources of the notice deterministically.
            turn, = health.parent.glob('*.turn')
            end = monotonic() + 5
            while 'watch' in json.loads(turn.read_bytes()) and monotonic() < end:
                sleep(0.05)
            state = json.loads(turn.read_bytes())
            self.assertNotIn('watch', state)
            self.assertIn('rate limit', state['feedback'][0]['note'])
            self.assertTrue(health.exists())
            for event in ('PreToolUse','PostToolUse','Stop','UserPromptSubmit'):
                self.assertEqual(str(invoke(event)).count('rate limit'), 1)
            self.assertEqual(invoke()['state'], 'cooldown')
            self.assertEqual((home/'count').read_text().splitlines(), ['called'])
