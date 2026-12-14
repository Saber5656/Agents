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
        self.addCleanup(mock.stop)

    def run_hook(self, name):
        return s.handle(dict(self.event, hook_event_name=name), self.root)

    def test_plan_control_and_final(self):
        self.assertIn('Test first', str(self.run_hook('UserPromptSubmit')))
        self.assertNotIn('deny', str(self.run_hook('PreToolUse')))
        self.run_hook('PostToolUse')
        self.assertEqual({}, self.run_hook('Stop'))
        self.assertEqual(['plan', 'check', 'review'], [c.args[0] for c in self.ask.call_args_list])
        self.assertIn('echo ok', str(self.ask.call_args))
        self.event['turn_id'] = 'other'
        self.assertIn('deny', str(self.run_hook('PreToolUse')))

    def test_reject_and_retry(self):
        self.run_hook('UserPromptSubmit')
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
        self.assertNotIn('examplevalue', str(self.ask.call_args))

    def test_stop_revokes_permission_and_does_not_loop(self):
        self.run_hook('UserPromptSubmit')
        self.ask.return_value = ('stop', 'Out of scope')
        self.assertIn('deny', str(self.run_hook('PreToolUse')))
        self.assertFalse(self.run_hook('Stop')['continue'])
        self.ask.assert_called()
        self.assertEqual(2, self.ask.call_count)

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
