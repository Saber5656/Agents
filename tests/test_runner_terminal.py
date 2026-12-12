import json
import unittest

from harness import runner


APPROVAL = '{"verdict":"approve","findings":[],"limitations":[]}'


def classify(*events, code=0):
    return runner.classify('codex', '\n'.join(json.dumps(e) for e in events), '', code)


def message(text, **fields):
    return {'type': 'item.completed', 'item': {'type': 'agent_message', 'text': text, **fields}}


class TerminalTests(unittest.TestCase):
    def test_private_progress_cannot_decide_a_review(self):
        progress = message(APPROVAL, phase='commentary')
        final = message('No evidence available', phase='final_answer')
        done = {'type': 'turn.completed', 'usage': {'input_tokens': 50}}
        for events in ((progress, done), (done, final), (final, done, {'type': 'turn.started'}),
                       (final, dict(done, status='failed')), (final, done, final),
                       (final, done, {'type': 'turn.started'}, done),
                       (final, message(APPROVAL, phase='final_answer'), done),
                       (message('   '), done), (message(APPROVAL, phase='unknown'), done)):
            with self.subTest(events=events):
                result = classify(*events)
                self.assertEqual(result.status, 'failed')
                self.assertEqual(result.usage, done['usage'])
        self.assertEqual(classify(progress, final, done).text, 'No evidence available')
        self.assertEqual(classify(final, done, code=1).usage, done['usage'])

    def test_legacy_single_answer_and_tool_errors(self):
        tool_error = {'type': 'item.completed', 'item': {'type': 'error', 'text': 'not a verdict'}}
        answer = classify(tool_error, message(APPROVAL), {'type': 'turn.completed', 'status': 'completed'})
        self.assertEqual(answer.status, 'completed')
        self.assertEqual(answer.text, APPROVAL)

    def test_bad_event_shapes_are_not_answers(self):
        for item in (None, [], 123, {'type': 'agent_message', 'text': ['wrong']}):
            with self.subTest(item=item):
                self.assertEqual(classify({'type': 'item.completed', 'item': item},
                                          {'type': 'turn.completed'}).status, 'failed')

    def test_review_rejects_ambiguous_or_invalid_fields(self):
        for text in ('{"verdict":"request_changes",' + APPROVAL[1:],
                     '{"findings":[{}],' + APPROVAL[1:], APPROVAL.replace('"approve"', '[]'),
                     '{"verdict":"request_changes","findings":[{"severity":[]}],"limitations":[]}'):
            with self.subTest(text=text):
                self.assertEqual(runner.review_verdict(text), 'review_incomplete')

    def test_success_body_on_nonzero_exit_is_not_quota_evidence(self):
        output = json.dumps({'type': 'result', 'subtype': 'success', 'result': 'Test rate limit'})
        self.assertEqual(runner.classify('claude', output, '', 1).status, 'failed')
        self.assertEqual(runner.classify('claude', output, 'authentication error', 1).status, 'auth_error')
        malformed = json.dumps({'type': 'rate_limit_event', 'rate_limit_info': None})
        self.assertEqual(runner.classify('claude', malformed, '', 1).status, 'failed')

    def test_success_aliases_and_legacy_last_message_are_compatible_with_service_consumers(self):
        for status in ('completed', 'success', 'succeeded'):
            with self.subTest(status=status):
                result = classify(message('Checking files'), message(APPROVAL),
                                  {'type': 'turn.completed', 'status': status})
                self.assertEqual(result.status, 'completed')
                self.assertEqual(result.text, APPROVAL)
        explicit = message(APPROVAL, phase='final_answer')
        self.assertEqual(classify(explicit, message('extra'), {'type': 'turn.completed'}).status, 'failed')

    def test_quota_requires_provider_error_evidence(self):
        note = 'Debug output mentions the rate limit parser'
        for output, error in (('', note),
                              (json.dumps({'type': 'result', 'result': note}), ''),
                              (json.dumps({'type': 'result', 'subtype': 'success', 'result': 'ok'}), note)):
            with self.subTest(output=output, error=error):
                self.assertEqual(runner.classify('claude', output, error, 1).status, 'failed')

    def test_invalid_structured_field_cannot_fall_back_to_text_approval(self):
        output = json.dumps({'type': 'result', 'subtype': 'success', 'result': APPROVAL,
                             'structured_output': []})
        self.assertEqual(runner.classify('claude', output, '', 0).status, 'failed')
