"""Repeatable offline runner checks and a separate opt-in live exercise."""
from __future__ import annotations

import json
import os
from pathlib import Path
from statistics import median
import tempfile
import time
from unittest.mock import patch

from . import runner
from .usage import build_usage_report


def _stream(*events):
    return '\n'.join(json.dumps(event) for event in events)


def _message(text, phase=None):
    item = {'type': 'agent_message', 'text': text}
    if phase is not None:
        item['phase'] = phase
    return {'type': 'item.completed', 'item': item}


def _control_cases():
    approval = json.dumps({'verdict': 'approve', 'findings': [], 'limitations': []})
    finding = {'severity': 'high', 'file': 'parser.py:2', 'issue': 'Off by one',
               'evidence': ['Empty input raises IndexError']}
    changes = json.dumps({'verdict': 'request_changes', 'findings': [finding], 'limitations': []})
    for name, text, expected in (
        ('approval', approval, 'completed'),
        ('finding', changes, 'review_findings'),
        ('malformed', 'Ready to ship', 'review_incomplete'),
        ('missing-evidence', changes.replace(json.dumps(finding['evidence']), '[]'), 'review_incomplete'),
        ('contradiction', changes.replace('request_changes', 'approve'), 'review_incomplete'),
        ('duplicate-key', '{"verdict":"incomplete",' + approval[1:], 'review_incomplete'),
    ):
        yield 'review/' + name, runner.review_verdict(text) == expected

    done = {'type': 'turn.completed', 'usage': {'input_tokens': 11}}
    progress = _message(approval, 'commentary')
    for name, events, expected in (
        ('single', [_message(approval), done], 'completed'),
        ('progress-then-answer', [progress, _message(changes, 'final_answer'), done], 'review_findings'),
        ('progress-only', [progress, done], 'failed'),
        ('missing-terminal', [_message(approval)], 'failed'),
        ('failed-status', [_message(approval), dict(done, status='failed')], 'failed'),
        ('late-message', [done, _message(approval)], 'failed'),
        ('prior-turn', [_message(approval), done, {'type': 'turn.started'}, done], 'failed'),
    ):
        result = runner.classify('codex', _stream(*events), '', 0)
        status = runner.review_verdict(result.text) if result.status == 'completed' else result.status
        yield 'codex/' + name, status == expected

    success = {'type': 'result', 'subtype': 'success', 'is_error': False, 'result': 'rate limit'}
    for name, event, code, expected in (
        ('success-mentions-limit', success, 0, 'completed'),
        ('tool-mentions-limit', {'type': 'user', 'message': 'rate limit'}, 1, 'failed'),
        ('nonzero-success', success, 1, 'failed'),
        ('login', {'type': 'assistant', 'error': 'authentication_error'}, 1, 'auth_error'),
        ('permission', dict(success, permission_denials=[{'tool_name': 'Read'}]), 0, 'permission_denied'),
        ('local-budget', dict(success, subtype='error_max_turns', is_error=True), 1, 'budget_exhausted'),
    ):
        yield 'claude/' + name, runner.classify('claude', _stream(event), '', code).status == expected


def _workflow_cases(root):
    vault = root / 'vault'
    vault.mkdir()
    job = runner.Job(root, vault, 'Inspect parser.py. Preserve the existing change.', mode='run')
    calls = []

    def provider(argv, env, cwd, prompt, timeout):
        calls.append((argv[0], prompt))
        if argv[0] == 'claude':
            return runner.ProcessResult(1, _stream({'type': 'assistant', 'error': 'rate_limit'}))
        return runner.ProcessResult(0, _stream(_message('done'), {'type': 'turn.completed',
                                                               'usage': {'input_tokens': 11}}))

    snapshot = {'head': 'a' * 40, 'status': ' M parser.py\n' + '?? note-長い\n' * 3000,
                'diff': '+ private fixture diff\n' * 4000}
    with patch.object(runner, '_job_snapshot', return_value=snapshot):
        result = runner.run_job(job, {}, executor=provider)
        directory = Path(result['run_dir'])
        resumed = runner.resume_job(job, directory, {}, executor=provider)
    handoff = calls[1][1] if len(calls) == 2 else ''
    added = len(handoff.encode()) - len(calls[0][1].encode()) if calls else 0
    checkpoint = directory / 'handoff.json'
    outcomes = {
        'handoff/once': [p for p, _ in calls] == ['claude', 'codex'] and resumed['status'] == 'completed',
        'handoff/request': job.prompt in handoff,
        'handoff/full-record': checkpoint.is_file() and json.loads(checkpoint.read_text()) == snapshot,
        'handoff/bounded': 0 < added <= 4096 and 'private fixture diff' not in handoff,
        'usage/prompt-bytes': [a.get('prompt_bytes') for a in result['attempts']] ==
                              [len(prompt.encode()) for _, prompt in calls],
    }
    verification = vault / '01-Projects/agent-runs/service-suite/verification-sample'
    verification.mkdir(parents=True)
    usage = {'input_tokens': 23}
    (verification / '0-claude-outcome.json').write_text(json.dumps({
        'provider': 'claude', 'provider_status': 'completed', 'usage': usage}))
    (verification / 'usage.json').write_text(json.dumps(usage))
    report = build_usage_report(vault)
    totals = sum(g['token_totals'].get('input_tokens', 0) for g in report['usage_by_provider_model'])
    outcomes['usage/worker-and-verification'] = totals == 34 and report['attempts_selected'] == 3
    return outcomes, added


def measure(repeat=3):
    """Every case must pass on every repetition. Wall time is diagnostic only."""
    if not 1 <= repeat <= 50:
        raise ValueError('repeat must be between 1 and 50')
    failures = {}
    durations = []
    sizes = []
    passed = 0
    for _ in range(repeat):
        start = time.perf_counter()
        cases = dict(_control_cases())
        with tempfile.TemporaryDirectory() as temp:
            workflows, added = _workflow_cases(Path(temp))
        cases.update(workflows)
        sizes.append(added)
        durations.append((time.perf_counter() - start) * 1000)
        for name, ok in cases.items():
            if ok:
                passed += 1
            else:
                failures[name] = failures.get(name, 0) + 1
    return {'suite': 'runner-v1', 'repeats': repeat, 'cases': len(cases),
            'checks': repeat * len(cases), 'passed': passed, 'failures': failures,
            'handoff_bytes_max': max(sizes), 'median_ms': round(median(durations), 3)}


_QUESTIONS = {
    'retry': ('Events in seconds are [0 A start, 3 A timeout, 4 B start, 8 B success, 9 A late-success]. '
              'Only an active attempt may commit. Which attempt should be recorded, and when? '
              'Write the summary exactly as ID@time.', 'B@8'),
    'paths': ('A release includes tracked files under src/ ending in .py, excluding src/test/. '
              'Inputs are src/a.py, src/test/a.py, src/z.pyc, src/tool/x.py, src-old/b.py. '
              'Return the qualifying paths in input order. Write the summary as a comma-separated '
              'list without spaces.', 'src/a.py,src/tool/x.py'),
    'usage': ('A single execution records these observations: X partial input 60, X terminal cumulative '
              'input 85, Y terminal cumulative input 20, Y repeated terminal input 20, Z missing. '
              'Compute observed input and count missing attempts. Write the summary exactly as '
              'observed/missing using decimal digits.', '105/1'),
}


def _tools_observed(events):
    """Identify recorded tool activity that invalidates a self-contained exercise."""
    tools = set()
    for event in events:
        item = event.get('item')
        if isinstance(item, dict) and item.get('type') in (
                'command_execution', 'mcp_tool_call', 'web_search', 'file_change',
                'dynamic_tool_call', 'collab_tool_call'):
            tools.add(item['type'])
        message = event.get('message')
        content = message.get('content') if isinstance(message, dict) else None
        if event.get('type') == 'assistant' and isinstance(content, list):
            for block in content:
                if (isinstance(block, dict) and block.get('type') in ('tool_use', 'server_tool_use')
                        and block.get('name') != 'StructuredOutput'):
                    tools.add(str(block.get('name') or 'unknown'))
    return sorted(tools)


def _live(args):
    """Score a single read-only batch. Do not send expected answers or retry."""
    from . import delegation
    current = dict(os.environ)
    selected = runner.terminal_environment(current) if args.environment == 'terminal' else current
    env = runner.load_dotenv(args.env_file, selected)
    if not env.get('AGENTS_VAULT_ROOT'):
        raise ValueError('A live benchmark requires the existing AGENTS_VAULT_ROOT')
    request = json.dumps({key: question for key, (question, _) in _QUESTIONS.items()})
    prompt = delegation.brief('research', request, 'Use only the given data. Do not use tools. '
                              'Follow each exact summary format and give evidence for each answer.', batch=True)
    with tempfile.TemporaryDirectory() as work:
        job = runner.Job(Path(work), Path(env['AGENTS_VAULT_ROOT']).resolve(), prompt,
                         mode='research', provider=args.live, codex_model=delegation.LUNA,
                         timeout=120, fallback=False,
                         delegation={'kind': 'research', 'items': list(_QUESTIONS),
                                     'reason': 'Explicit live benchmark', 'acceptance': 'local scoring'})
        result = runner.run_job(job, env)
    attempt = (result.get('attempts') or [{}])[-1]
    directory = Path(result['run_dir'])
    stream = directory / f'0-{args.live}-stdout.jsonl'
    tools = _tools_observed(runner._events(stream.read_text(errors='replace'))) if stream.is_file() else None
    answers = json.loads(result['text']) if result['status'] == 'completed' and tools == [] else {}
    failed = [key for key, (_, expected) in _QUESTIONS.items()
              if answers.get(key, {}).get('summary') != expected]
    score = {'status': result['status'], 'provider': args.live, 'requested_model': attempt.get('requested_model'),
             'actual_model': attempt.get('actual_model'), 'usage': attempt.get('usage_info', {}).get('values'),
             'elapsed_seconds': attempt.get('elapsed_seconds'), 'prompt_bytes': attempt.get('prompt_bytes'),
             'passed': len(_QUESTIONS) - len(failed), 'failed': failed, 'tools_observed': tools,
             'run_dir': result['run_dir']}
    runner.save(directory / 'benchmark.json', score, env)
    runner._index_result(directory, result, env)
    return score


def main(args):
    report = measure(args.repeat)
    if args.live and not report['failures']:
        report['live'] = _live(args)
    if args.json:
        print(json.dumps(report, sort_keys=True))
    else:
        print('{suite} offline: {passed}/{checks} checks, {cases} cases x {repeats}, '
              'handoff +{handoff_bytes_max} bytes max, {median_ms} ms median'.format(**report))
        for name, count in report['failures'].items():
            print(f'FAIL {name} ({count})')
        if 'live' in report:
            print('Live batch', json.dumps(report['live']))
    live = report.get('live', {})
    if live and live['status'] != 'completed':
        return 2
    return int(bool(report['failures'] or live.get('failed')))
