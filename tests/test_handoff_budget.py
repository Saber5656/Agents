import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from harness import runner


class HandoffTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.job = runner.Job(root, root, 'Preserve the whole request. 日本語' * 600, mode='run')
        self.checkpoint = {'head': 'a' * 40, 'status': ' M first.py\n' + '?? 文書\n' * 5000,
                           'diff': '+ untrusted and very large diff\n' * 5000}
        snapshots = patch.object(runner, 'snapshot', return_value=self.checkpoint)
        snapshots.start()
        self.addCleanup(snapshots.stop)
        self.prompts = []

    def provider(self, argv, env, cwd, prompt, timeout):
        self.prompts.append(prompt)
        if argv[0] == 'claude':
            return runner.ProcessResult(1, '{"type":"assistant","error":"rate_limit"}')
        return runner.ProcessResult(0, '{"type":"item.completed","item":{"type":"agent_message","text":"done"}}\n'
                                       '{"type":"turn.completed"}')

    def test_limit_additional_context_preserve_request_and_record(self):
        result = runner.run_job(self.job, {}, self.provider)
        first, second = self.prompts
        self.assertTrue(second.startswith(first))
        self.assertIn(self.job.prompt, second)
        self.assertIn('first.py', second)
        self.assertIn('a' * 40, second)
        self.assertNotIn('untrusted and very large diff', second)
        self.assertLessEqual(len(second.encode()) - len(first.encode()), 4096)
        self.assertEqual([x['prompt_bytes'] for x in result['attempts']],
                         [len(p.encode()) for p in self.prompts])
        self.assertTrue(result['handoff_inline_truncated'])
        checkpoint = Path(result['run_dir']) / 'handoff.json'
        self.assertEqual(json.loads(checkpoint.read_text()), self.checkpoint)

    def test_recover_quota_handoff_without_restarting_claude(self):
        self.job.fallback = False
        first = runner.run_job(self.job, {}, self.provider)
        self.assertEqual(first['status'], 'usage_limit')
        self.job.fallback = True
        result = runner.resume_job(self.job, Path(first['run_dir']), {}, self.provider)
        self.assertEqual([a['provider'] for a in result['attempts']], ['claude', 'codex'])
        self.assertIn('first.py', self.prompts[1])
        self.assertIn('引き継ぎ', self.prompts[1])

    def test_untrusted_status_and_secrets_are_not_sent_as_instructions(self):
        self.checkpoint['status'] = ' M private-fixture-secret\n?? foo\n' + '\x01' * 3000
        runner.run_job(self.job, {'EXAMPLE_TOKEN': 'private-fixture-secret'}, self.provider)
        first, second = self.prompts
        self.assertNotIn('private-fixture-secret', second)
        self.assertLessEqual(len(second.encode()) - len(first.encode()), 4096)
