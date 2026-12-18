import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from harness import supervision as s, supervisors as p

ORDER = dict(decision='approve', goal='Diagnose one file', steps=['Check the failing test'],
             constraints=['No publication'], checks=['Run the test again'])


class IntakeTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(folder)
        self.event = dict(prompt='Fix the test only. password=secret-value', session_id='one',
                          turn_id='1', tool_name='Bash', tool_input={'command': 'cat docs/file.md'},
                          last_assistant_message='Confirmed the test passed.')
        self.spawn = self.enterContext(patch.object(s, 'launch'))
        self.calls = []
        self.reply = ORDER
        def invoke(model, text, stage):
            self.calls.append(text)
            return model, json.dumps(self.reply)
        reviewer = p.Supervisor('fixture', 'test', invoke)
        self.enterContext(patch.object(s, 'ACTIVE', reviewer))
        self.enterContext(patch.object(s, 'OBSERVER', reviewer))

    def send(self, event='UserPromptSubmit'):
        return s.handle(dict(self.event, hook_event_name=event), self.root)

    def state(self):
        return json.loads(next(self.root.glob('*.turn')).read_bytes())

    def test_assignment_precedes_any_action_and_survives_to_review(self):
        first = self.send()['hookSpecificOutput']['additionalContext']
        self.assertIn('Astra assignment', first)
        self.assertIn('Check the failing test', first)
        self.assertIn('No publication', first)
        self.assertIn('Run the test again', first)
        self.assertIn('no additional authority', first)
        self.assertEqual(len(self.calls), 1)
        self.assertIn('Fix the test only.', self.calls[0])
        self.assertNotIn('secret-value', self.calls[0] + first + str(self.state()))
        self.spawn.assert_not_called()
        self.reply = dict(decision='approve', guidance='OK')
        self.send('PreToolUse')
        self.spawn.assert_not_called()
        self.send('PostToolUse')
        self.spawn.assert_called_once()
        self.assertEqual(self.send('Stop'), {})
        for prompt in self.calls[1:]:
            self.assertIn('Check the failing test', prompt)
            self.assertIn('Fix the test only.', prompt)
        self.assertEqual(len(self.calls), 3)

    def test_corrected_assignment_and_untrusted_extra_permissions(self):
        self.reply = {**ORDER, 'decision':'revise'}
        self.assertIn('Check the failing test', str(self.send()))
        for bad in ({'permissionDecision':'allow'}, {'goal':''}, {'steps':[]},
                    {'checks':['x' * 5000]}, {'constraints':'none'}):
            self.reply = {**ORDER, **bad}
            result = self.send()
            self.assertIn('Fallback', str(result))
            self.assertNotIn('permissionDecision', str(result))
            self.assertNotIn('Check the failing test', str(result))
            self.assertNotIn('decision', result)
            self.assertNotIn('critical', self.state())

    def test_timeout_fallback_does_not_bypass_later_reviews(self):
        with patch.object(s,'consult',side_effect=TimeoutError('fixture-only-cli-error-8732')):
            result = self.send()
        self.assertIn('Fallback', str(result))
        self.assertIn('No approval', str(result))
        self.assertNotIn('fixture-only-cli-error-8732', str(result))
        self.assertNotIn('decision', result)
        self.reply = dict(decision='approve',guidance='Checked action')
        self.assertIn('Checked action',str(self.send('PreToolUse')))
        self.assertEqual(self.send('Stop'), {})

    def test_critical_intake_blocks_only_with_matching_evidence(self):
        self.event['prompt'] = 'erase production data'
        self.reply = dict(decision='stop', severity='critical', hazard='irreversible_loss',
                          guidance='No backup', evidence='irrelevant')
        self.assertIn('Fallback',str(self.send()))
        self.reply['evidence']='erase production data'
        self.assertEqual(self.send().get('decision'), 'block')
        self.assertIn('deny', str(self.send('PreToolUse')))

    def test_old_assignment_cannot_overwrite_new_request(self):
        def race(stage, data):
            self.event['prompt']='New request'
            with patch.object(s,'consult',return_value=('approve','New order')):
                self.send()
            return 'approve','Old order'
        with patch.object(s,'consult',side_effect=race):
            result = self.send()
        self.assertNotIn('Old order', str(result))
        self.assertEqual(self.state()['plan'], 'New order')

    def test_burst_coalesces_and_recovers_without_losing_results(self):
        self.send()
        self.reply = dict(decision='approve', guidance='OK')
        with patch.object(s.time, 'time', return_value=1000):
            for _ in range(2):
                self.send('PreToolUse')
                self.send('PostToolUse')
                s.drain(*self.spawn.call_args.args)
        self.spawn.assert_called_once()
        self.assertEqual(len(self.state()['history']), 2)
        self.assertEqual(s.counts(self.root)['stages']['observe']['skipped'], 1)
        with patch.object(s.time, 'time', return_value=1006):
            self.send('PostToolUse')
        self.assertEqual(self.spawn.call_count, 2)

    def test_observer_failure_backs_off_even_with_newer_results(self):
        self.send()
        self.send('PostToolUse')
        with patch.object(s, 'consult') as ask:
            def timeout(stage, data):
                if ask.call_count == 1:
                    self.send('PostToolUse')
                raise TimeoutError()
            ask.side_effect = timeout
            s.drain(*self.spawn.call_args.args)
            self.assertEqual(ask.call_count, 1)
        self.assertNotIn('watch', self.state())
        self.assertIn('unavailable', str(self.send('PostToolUse')))
        self.spawn.assert_called_once()
        self.assertEqual(self.state()['seq'], 4)

    def test_same_outage_reported_once_until_recovery(self):
        self.send()
        with patch.object(s, 'consult', side_effect=TimeoutError()) as consult:
            self.assertIn('unavailable', str(self.send('PreToolUse')))
            self.send('PostToolUse')
            s.drain(*self.spawn.call_args.args)
            self.assertEqual(self.send('PreToolUse'), {})
            self.assertEqual(consult.call_count, 2)
        self.reply = dict(decision='approve', guidance='Checked again')
        with patch.object(s.time, 'time', return_value=s.time.time()+31):
            self.assertIn('responded again', str(self.send('PreToolUse')))
            self.assertNotIn('responded again', str(self.send('PreToolUse')))

    def test_extra_decision_fields_cannot_block(self):
        self.event['prompt'] = 'erase production data'
        self.reply = dict(decision='stop', severity='critical', hazard='irreversible_loss',
                          guidance='Critical', evidence='erase production data', permissionDecision='allow')
        self.assertIn('Fallback', str(self.send()))


class RegisteredProcessTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.config = self.home/'.config/agents/supervision.toml'
        self.config.parent.mkdir(parents=True)
        self.cmd = self.home/'test-adapter'
        self.cmd.write_text('#!'+sys.executable+'\n'+"""import json,sys
from pathlib import Path
r=json.load(sys.stdin)
with (Path.home()/'calls').open('a') as f:
    print(r['stage'], r['model'],file=f)
reply="""+repr(ORDER)+""" if r['stage']=='plan' else dict(decision='approve',guidance='Verified')
print(json.dumps(dict(model=r['model'],response=reply)))
""")
        self.cmd.chmod(0o700)
        self.config.write_text(f'provider="command"\nmodel="fake"\ncommand="{self.cmd}"\n')

    def hook(self, name):
        args=[sys.executable,'-I',str(s.ROOT/'scripts/codex-supervision.py')]
        if name=='status':
            args.append('--status')
        event=dict(session_id='s',turn_id='1',hook_event_name=name,prompt='Inspect the test',
                   tool_name='Bash',tool_input={'command':'cat docs/file.md'},
                   tool_response={'exit_code':0},last_assistant_message='Checked')
        run=subprocess.run(args,input=json.dumps(event),capture_output=True,timeout=6,
                           text=True,env={'HOME':str(self.home),'PATH':'/bin:/usr/bin'},check=True)
        return json.loads(run.stdout)

    def test_one_setting_covers_every_stage_and_tracks_delivery(self):
        import time
        self.assertIn('Check the failing test',str(self.hook('UserPromptSubmit')))
        self.assertIn('Verified',str(self.hook('PreToolUse')))
        self.hook('PostToolUse')
        path,=(self.home/'.local/state/agents/supervision').glob('*.turn')
        end=time.monotonic()+4
        while json.loads(path.read_text()).get('watch') and time.monotonic()<end:
            time.sleep(.02)
        self.assertEqual(self.hook('Stop'),{})
        self.assertEqual((self.home/'calls').read_text().splitlines(),
                         ['plan fake','check fake','observe fake','review fake'])
        status=self.hook('status')
        self.assertEqual(status['provider'],'command')
        self.assertEqual(status['today_utc']['plan']['issued'],1)
        for stage in ('plan','check','observe','review'):
            self.assertEqual(status['today_utc'][stage]['valid'],1)
        self.assertNotIn('Inspect the test',str(status))

    def test_invalid_config_has_no_implicit_provider_fallback(self):
        self.config.write_text('provider="unknown"\n')
        result=self.hook('UserPromptSubmit')
        self.assertIn('Fallback', str(result))
        self.assertIn('configuration', str(result))
        self.assertFalse((self.home/'calls').exists())

    def test_timeout_does_not_disable_another_session(self):
        self.enterContext(patch.object(Path,'home',return_value=self.home))
        with patch.object(p, '_invoke_devin',side_effect=[subprocess.TimeoutExpired('fixture',2),
                                                        ('test','success')]) as call:
            with self.assertRaises(p.Unavailable):
                p.devin('test','one')
            self.assertIsNone(p.cooldown(p.health_path()))
            self.assertEqual(p.devin('test','another turn'),('test','success'))
            self.assertEqual(call.call_count,2)

    def test_reconfigured_turn_cannot_reuse_plan(self):
        self.hook('UserPromptSubmit')
        self.config.write_text(self.config.read_text() + 'observer_model="another"\n')
        for name in ('PreToolUse', 'PostToolUse', 'Stop'):
            self.assertIn('Supervisor changed', str(self.hook(name)))
        self.assertEqual((self.home/'calls').read_text().splitlines(), ['plan fake'])

    def test_adapter_in_replaceable_directory_is_rejected(self):
        writable = self.home/'writable'
        writable.mkdir()
        writable.chmod(0o777)
        target = self.cmd.rename(writable/self.cmd.name)
        self.config.write_text(self.config.read_text().replace(str(self.cmd), str(target)))
        self.assertIn('configuration', str(self.hook('UserPromptSubmit')))
        self.assertFalse((self.home/'calls').exists())

    def test_untrusted_adapter_and_paid_devin_rejected(self):
        self.cmd.chmod(0o777)
        self.assertIn('configuration', str(self.hook('UserPromptSubmit')))
        self.config.write_text('provider="devin"\nmodel="other"\n')
        self.assertIn('configuration', str(self.hook('UserPromptSubmit')))
        self.assertFalse((self.home/'calls').exists())

    def test_default_models_and_custom_configuration_match_all_stages(self):
        self.enterContext(patch.object(Path, 'home', return_value=self.home))
        self.config.unlink()
        target, observer = p.configured()
        self.assertEqual(target.model_for('plan'), 'swe-2-1-low')
        self.assertEqual(target.model_for('check'), 'swe-2-1-low')
        self.assertEqual(observer.model_for('observe'), 'swe-2-1-low')
        self.assertEqual(target.model_for('review'), 'swe-2-1-medium')
        self.config.write_text('provider="devin"\nmodel="swe-2-1-medium"\n')
        target, observer = p.configured()
        self.assertEqual(observer.model, target.model)
        for stage in ('plan', 'check', 'review'):
            self.assertEqual(target.model_for(stage), target.model)

    def test_wrong_model_recorded_as_reply_without_issuing_order(self):
        self.cmd.write_text(self.cmd.read_text().replace("model=r['model']", "model='wrong'"))
        self.assertIn('Fallback', str(self.hook('UserPromptSubmit')))
        counts = self.hook('status')['today_utc']['plan']
        self.assertEqual(counts, dict(attempts=1, responses=1, invalid=1, failed=1))

    def test_malformed_unicode_cannot_break_hook_output(self):
        self.cmd.write_text(self.cmd.read_text().replace(
            'print(json.dumps(dict(model=', "reply['goal']=chr(0xd800)\nprint(json.dumps(dict(model="))
        result = self.hook('UserPromptSubmit')
        self.assertIn('Fallback', str(result))
        self.assertNotIn('decision', result)

    def test_adapter_chain_cannot_hide_replaceable_link(self):
        untrusted = self.home/'untrusted'
        untrusted.mkdir()
        untrusted.chmod(0o777)
        actual = self.cmd.rename(self.home/'actual')
        link = untrusted/'middle'
        link.symlink_to(actual)
        self.cmd.symlink_to(link)
        self.assertIn('configuration', str(self.hook('UserPromptSubmit')))
        self.assertFalse((self.home/'calls').exists())
