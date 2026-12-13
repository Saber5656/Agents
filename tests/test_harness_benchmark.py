import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from harness import runner


class BenchmarkTests(unittest.TestCase):
    def benchmark(self, *args):
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict(os.environ, {}, clear=True), \
                patch.object(runner, 'terminal_environment', side_effect=AssertionError('login shell')), \
                patch.object(runner, 'execute', side_effect=AssertionError('provider call')), \
                contextlib.redirect_stdout(output):
            code = runner.main(['--env-file', str(Path(directory) / 'absent'), 'benchmark',
                                '--json', *args])
            self.assertEqual(list(Path(directory).iterdir()), [])
        return code, json.loads(output.getvalue())

    def test_benchmark_is_offline_and_reports_actual_work(self):
        code, report = self.benchmark('--repeat', '2')
        self.assertEqual(code, 0, report['failures'])
        self.assertEqual(report['cases'], 25)
        self.assertEqual(report['checks'], report['cases'] * 2)
        self.assertEqual(report['passed'], report['checks'])
        self.assertTrue(0 < report['handoff_bytes_max'] <= 4096)
        self.assertGreater(report['median_ms'], 0)

    def test_regression_is_named_and_fails_the_command(self):
        with patch.object(runner, 'review_verdict', return_value='completed'):
            code, report = self.benchmark('--repeat', '1')
        self.assertEqual(code, 1)
        self.assertLess(report['passed'], report['checks'])
        self.assertIn('review/malformed', report['failures'])
        self.assertNotIn('review/approval', report['failures'])

    def test_no_vacuous_pass(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as e:
            runner.main(['benchmark', '--repeat', '0'])
        self.assertEqual(e.exception.code, 2)


class LiveBenchmarkTests(unittest.TestCase):
    def simulate(self, answer, provider='codex', events=()):
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict(os.environ, {'AGENTS_VAULT_ROOT': directory}, clear=True), \
                patch('harness.delegation.preflight', return_value=None), \
                patch.object(runner, 'execute') as execute, \
                contextlib.redirect_stdout(io.StringIO()) as output:
            def simulate_output(argv, env, cwd, prompt, timeout, **paths):
                self.assertEqual(argv[0], provider)
                self.assertEqual(argv[argv.index('-m') + 1], 'gpt-6-luna')
                self.assertEqual(argv[argv.index('-s') + 1], 'read-only')
                self.assertNotIn('B@8', prompt)
                self.assertNotIn('105/1', prompt)
                result = runner.ProcessResult(0, '\n'.join([
                    *(json.dumps(event) for event in events),
                    json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message',
                                                                  'text': json.dumps(answer)}}),
                    json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 77}})
                ]))
                paths['stdout_path'].write_text(result.stdout)
                return result
            execute.side_effect = simulate_output
            code = runner.main(['--environment', 'current', '--env-file', str(Path(directory) / 'absent'),
                                'benchmark', '--live', provider, '--repeat', '2', '--json'])
            self.assertEqual(execute.call_count, 1)
            report = json.loads(output.getvalue())['live']
            directory = Path(report['run_dir'])
            self.assertTrue((directory / 'result.json').is_file())
            index = json.loads((directory / 'context-index.json').read_text())
            self.assertIn('benchmark.json', [item['path'] for item in index['records']])
            return code, report

    def test_exercise_is_scored_by_answers_without_a_model_judge(self):
        answer = {k: {'summary': v, 'evidence': ['checked'], 'limitations': []} for k, v in
                  {'retry': 'B@8', 'paths': 'src/a.py,src/tool/x.py', 'usage': '105/1'}.items()}
        code, live = self.simulate(answer)
        self.assertEqual(code, 0)
        self.assertEqual(live['passed'], 3)
        self.assertEqual(live['usage']['input_tokens'], 77)
        self.assertIsNone(live['actual_model'])
        answer['usage']['summary'] = '999/0'
        code, live = self.simulate(answer)
        self.assertEqual(code, 1)
        self.assertEqual(live['passed'], 2)
        self.assertEqual(live['failed'], ['usage'])

    def test_offline_regression_skips_inference(self):
        with patch.object(runner, 'review_verdict', return_value='completed'):
            code, report = BenchmarkTests().benchmark('--live', 'codex')
        self.assertEqual(code, 1)
        self.assertNotIn('live', report)

    def test_live_check_disqualifies_answers_using_outside_tools(self):
        answer = {k: {'summary': v, 'evidence': ['checked'], 'limitations': []} for k, v in
                  {'retry': 'B@8', 'paths': 'src/a.py,src/tool/x.py', 'usage': '105/1'}.items()}
        code, live = self.simulate(answer, events=[
            {'type': 'item.started', 'item': {'type': 'command_execution', 'id': 'tool'}}
        ])
        self.assertEqual(code, 1)
        self.assertEqual(live['passed'], 0)
        self.assertEqual(live['tools_observed'], ['command_execution'])

    def test_claude_output_format_is_not_a_research_tool(self):
        from harness.benchmark import _tools_observed
        content = [{'type': 'tool_use', 'name': 'Read'}, {'type': 'tool_use', 'name': 'StructuredOutput'}]
        event = {'type': 'assistant', 'message': {'content': content}}
        self.assertEqual(_tools_observed([event]), ['Read'])
