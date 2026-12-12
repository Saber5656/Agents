import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from harness.usage import build_usage_report, emit_usage


class VerificationUsageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.vault = Path(temp.name)
        self.runs = self.vault / '01-Projects' / 'agent-runs'
        self.record = self.runs / 'service-job' / 'verification-run'
        self.record.mkdir(parents=True)

    def outcome(self, index=0, provider='claude', **fields):
        data = {'provider': provider, 'provider_status': 'completed', 'requested_model': 'model',
                'usage': {'input_tokens': 11}, **fields}
        path = self.record / f'{index}-{provider}-outcome.json'
        path.write_text(json.dumps(data))
        return path

    def test_counts_worker_and_each_verifier_attempt_once_even_with_mirrors(self):
        self.outcome(provider_status='usage_limit', usage_info={'completeness': 'partial'},
                     started_at='2026-10-01T12:00:00Z')
        self.outcome(1, 'codex', usage={'input_tokens': 22, 'cache_write_input_tokens': 3},
                     started_at='2026-10-01T12:02:00Z', prompt_bytes=300, elapsed_seconds=1.5)
        for mirror in ('usage.json', 'bound-verdict.json', 'service-result.json'):
            (self.record / mirror).write_text('{"usage":{"input_tokens":999}}')
        (self.runs / 'result.json').write_text(json.dumps({'attempts': [
            {'provider': 'codex', 'requested_model': 'model', 'usage': {'input_tokens': 7}, 'prompt_bytes': 150}]}))
        report = build_usage_report(self.vault)
        self.assertEqual(report['attempts_selected'], 3)
        self.assertEqual(report['runs_scanned'], 2)
        groups = {g['provider']: g for g in report['usage_by_provider_model']}
        self.assertEqual(groups['claude']['usage_partial_attempts'], 1)
        self.assertEqual(groups['claude']['status_counts'], {'quota': 1})
        self.assertEqual(groups['codex']['token_totals'], {'input_tokens': 29, 'cache_write_input_tokens': 3})
        self.assertEqual(groups['codex']['prompt_bytes'], 450)
        self.assertEqual(groups['codex']['elapsed_seconds'], 1.5)
        self.assertEqual(groups['codex']['elapsed_observed_attempts'], 1)
        self.assertIsNone(groups['claude']['prompt_bytes'])
        self.assertIn('prompt_bytes=450', emit_usage(report))
        sub = build_usage_report(self.vault, since='2026-10-01T12:01:00Z', run_dir=self.record)
        self.assertEqual(sub['attempts_selected'], 1)
        self.assertEqual(sub['usage_by_provider_model'][0]['provider'], 'codex')

    def test_runner_copy_and_numbered_outcome_do_not_double_count(self):
        self.outcome()
        (self.record / 'result.json').write_text(json.dumps({'attempts': [
            {'attempt_id': 'test:0', 'attempt_number': 0, 'provider': 'claude',
             'status': 'completed', 'usage': {'input_tokens': 11}}]}))
        report = build_usage_report(self.vault)
        self.assertEqual(report['attempts_selected'], 1)
        self.assertEqual(report['usage_by_provider_model'][0]['token_totals']['input_tokens'], 11)

    def test_malformed_dataless_and_linked_records_are_skipped(self):
        path = self.outcome()
        self.outcome(1).write_text('{"provider":"codex","provider_status":"completed"}')
        self.outcome(2).write_text('null')
        (self.record / '3-codex-outcome.json').symlink_to(path)
        (self.record / 'result.json').symlink_to(path)
        unrelated = self.runs / 'verification-other'
        unrelated.mkdir()
        (unrelated / path.name).write_text(path.read_text())
        with patch('harness.usage._is_dataless', side_effect=lambda p: p == path):
            report = build_usage_report(self.vault)
        self.assertEqual(report['attempts_selected'], 0)
        self.assertEqual(len(report['runs_skipped']), 5)

    def test_old_record_without_timestamp_is_unscoped_and_uses_real_stdout_only(self):
        self.outcome(usage=None)
        self.assertEqual(build_usage_report(self.vault, since='2026-10-01T00:00:00Z')['attempts_selected'], 0)
        stream = self.record / '0-claude-stdout.jsonl'
        raw = self.vault / 'outside.jsonl'
        raw.write_text('{"type":"result","subtype":"success","usage":{"input_tokens":8}}')
        stream.symlink_to(raw)
        group = build_usage_report(self.vault)['usage_by_provider_model'][0]
        self.assertEqual(group['usage_missing_attempts'], 1)
        stream.unlink()
        stream.write_text(raw.read_text())
        group = build_usage_report(self.vault)['usage_by_provider_model'][0]
        self.assertEqual(group['usage_complete_attempts'], 1)
        self.assertEqual(group['token_totals']['input_tokens'], 8)

    def test_distinguish_requested_models_when_actual_identity_is_unknown(self):
        self.outcome(0, 'codex', requested_model='small')
        self.outcome(1, 'codex', requested_model='lead')
        report = build_usage_report(self.vault)
        groups = report['usage_by_provider_model']
        self.assertEqual(len(groups), 2)
        self.assertTrue(all(g['actual_model'] is None for g in groups))
        self.assertEqual({g['requested_models'][0] for g in groups}, {'small', 'lead'})

    def test_coordinator_symlinks_and_copies_cannot_expand_usage_scan(self):
        folder = self.vault / 'service-review' / ('a' * 64) / 'attempt-abc'
        folder.mkdir(parents=True)
        outside = self.vault / 'outside.json'
        outside.write_text('{"attempts":[{"provider":"codex","usage":{"input_tokens":999}}]}')
        (folder / 'usage.json').symlink_to(outside)
        (folder / 'coordinator-result.json').write_text(outside.read_text())
        report = build_usage_report(self.vault)
        self.assertEqual(report['attempts_selected'], 0)
        self.assertIn('symlink_skipped', [row['reason'] for row in report['runs_skipped']])
