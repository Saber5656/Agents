import unittest

from harness.compare import compare, loads


def sample(**kwargs):
    return dict(task='search', input_id='dataset-v1', agent='worker', artifact='report.md',
                checks={'correct': {'passed': True, 'evidence': 'test.log'}},
                actions=[{'action': 'verify result', 'evidence': 'test.log'}], **kwargs)


class CompareTests(unittest.TestCase):
    def test_regression_not_hidden_by_lower_cost(self):
        before = sample(input_tokens=10, interventions=2)
        after = sample(input_tokens=2, interventions=0)
        after['checks']['correct']['passed'] = False
        result = compare(before, after)
        self.assertEqual(result['regressions'], ['correct'])
        self.assertEqual(result['delta']['input_tokens'], -8)
        self.assertEqual(result['delta']['interventions'], -2)
        self.assertIsNone(result['delta']['elapsed_seconds'])
        self.assertEqual(result['after']['actions'], after['actions'])
        self.assertEqual(compare(after, before)['improvements'], ['correct'])

    def test_require_matching_cases_and_evidence(self):
        for key, value in [('task', 'different'), ('input_id', 'other'), ('checks', {}),
                           ('actions', []), ('retries', -1), ('input_tokens', True),
                           ('elapsed_seconds', float('inf')), ('agent', ''), ('agent', chr(0xd800))]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                compare(sample(), dict(sample(), **{key: value}))
        for key, value in [('passed', 'false'), ('evidence', ' ')]:
            invalid = sample()
            invalid['checks']['correct'][key] = value
            with self.assertRaises(ValueError):
                compare(sample(), invalid)
        with self.assertRaises(ValueError):
            loads('{"checks":1,"checks":2}')
