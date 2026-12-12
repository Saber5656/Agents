import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from harness import runner


class CollectionBudgetTests(unittest.TestCase):
    def test_two_collectors_spend_only_the_remainder_of_one_deadline(self):
        provider = MagicMock(pid=10, returncode=0)
        out = MagicMock(pid=11)
        err = MagicMock(pid=12)
        remaining = []
        clock = [100.0]

        def finish_provider(timeout):
            clock[0] += 0.8

        def wait_collector(timeout):
            remaining.append(timeout)
            clock[0] += timeout
            raise subprocess.TimeoutExpired('collector', timeout)

        provider.wait.side_effect = finish_provider
        out.wait.side_effect = err.wait.side_effect = wait_collector
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(runner.subprocess, 'Popen', side_effect=[provider, out, err]), \
                patch.object(runner, 'process_identity', return_value={}), \
                patch.object(runner.time, 'monotonic', side_effect=lambda: clock[0]):
            root = Path(temp)
            result = runner.execute(['fixture'], {}, root, 'hello', 1.0,
                                    stdout_path=root / 'out', stderr_path=root / 'err',
                                    state_path=root / 'state.json')
            self.assertTrue(result.output_pending)
            self.assertAlmostEqual(sum(remaining), 0.2)
            self.assertEqual(json.loads((root / 'state.json').read_text())['status'], 'collecting')
