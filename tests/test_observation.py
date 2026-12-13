from datetime import datetime, timedelta, timezone
import sqlite3
import tempfile
import unittest
from pathlib import Path

from harness.dashboard import Dashboard
from harness.status import build_status, emit_status
from harness.tasks import TaskStore


class ObservationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = self.root / '.local' / 'tasks.sqlite3'

    def task(self, state):
        with TaskStore(self.db, agents_root=self.root, vault_root=self.root) as store:
            store.create_task(purpose='trial', execution_status=state)

    def test_old_running(self):
        self.task('running')
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE tasks SET updated_at='2020-01-01T00:00:00Z'")
        report = build_status(agents_root=self.root)
        self.assertEqual(report['counts'], {'activity_unconfirmed': 1})
        self.assertIn('2020-01-01', emit_status(report))
        self.assertNotIn('wait for the worker', emit_status(report))
        row = Dashboard(agents_root=self.root, vault_root=self.root, ui_dir=self.root).refresh()['tasks'][0]
        self.assertEqual(row['status_label'], 'Activity unconfirmed')
        self.assertIn('inspect', row['next_action'])
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(conn.execute('SELECT execution_status FROM tasks').fetchone()[0], 'running')

    def test_activity_sources(self):
        from harness.status import _activity
        now = datetime.now(timezone.utc)
        old = (now - timedelta(days=2)).isoformat()
        for stamp in ['invalid', (now + timedelta(days=1)).isoformat(), old]:
            self.assertFalse(_activity(stamp, [], now)['recent'])
        job = dict(state='running', updated_at=old, updates=[dict(created_at=now.isoformat())])
        self.assertTrue(_activity(old, [job], now)['recent'])
        self.assertFalse(_activity(now.isoformat(), [dict(job, state='failed')], now)['recent'])

    def test_missing_proof(self):
        self.task('completed')
        report = build_status(agents_root=self.root)
        self.assertEqual(report['tasks'][0]['verification_gaps'], ['acceptance', 'completion', 'publication'])
        self.assertIn('publication', emit_status(report))
        self.assertFalse(report['delivery_verified'])
