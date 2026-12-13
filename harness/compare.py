"""Compare two recorded artifact evaluations on the same inputs and checks."""
import argparse
import json
import math
from pathlib import Path


METRICS = ('interventions', 'retries', 'elapsed_seconds', 'input_tokens',
           'cached_input_tokens', 'output_tokens')


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate key')
        result[key] = value
    return result


def loads(text):
    return json.loads(text, object_pairs_hook=_unique)


def _text(value):
    if not isinstance(value, str) or not value.strip():
        return False
    value.encode('utf-8')
    return True


def _record(raw):
    fields = ('task', 'input_id', 'agent', 'artifact')
    if not isinstance(raw, dict) or not all(_text(raw.get(k)) for k in fields):
        raise ValueError('expected task, input_id, agent and artifact')
    checks = raw.get('checks')
    if not isinstance(checks, dict) or not checks:
        raise ValueError('missing checks')
    for name, check in checks.items():
        if (not _text(name) or not isinstance(check, dict) or
                not isinstance(check.get('passed'), bool) or not _text(check.get('evidence'))):
            raise ValueError('each named check requires a boolean passed and evidence')
    actions = raw.get('actions')
    if not isinstance(actions, list) or not actions:
        raise ValueError('missing action history')
    for action in actions:
        if (not isinstance(action, dict) or not _text(action.get('action'))
                or not _text(action.get('evidence'))):
            raise ValueError('each action requires a description and evidence')
    record = {key: raw[key] for key in fields}
    record['checks'] = {k: {'passed': v['passed'], 'evidence': v['evidence']}
                        for k, v in checks.items()}
    record['actions'] = [{'action': a['action'], 'evidence': a['evidence']} for a in actions]
    for key in METRICS:
        value = raw.get(key)
        seconds = key == 'elapsed_seconds' and isinstance(value, float) and math.isfinite(value)
        if value is not None and ((type(value) is not int and not seconds) or value < 0):
            raise ValueError(f'invalid {key}')
        record[key] = value
    return record


def compare(before, after):
    before, after = _record(before), _record(after)
    if any(before[k] != after[k] for k in ('task', 'input_id')):
        raise ValueError('task and input_id must match')
    if before['checks'].keys() != after['checks'].keys():
        raise ValueError('check names must match')
    report = {'regressions': [], 'improvements': [], 'still_failing': [], 'still_passing': []}
    for key, check in before['checks'].items():
        passed = after['checks'][key]['passed']
        if passed == check['passed']:
            group = 'still_passing' if passed else 'still_failing'
        else:
            group = 'improvements' if passed else 'regressions'
        report[group].append(key)
    report['delta'] = {k: None if None in (before[k], after[k]) else after[k] - before[k]
                       for k in METRICS}
    return dict(report, before=before, after=after)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    args = parser.parse_args()
    try:
        result = compare(loads(args.before.read_text()), loads(args.after.read_text()))
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result['regressions'] or result['still_failing']))


if __name__ == '__main__':
    raise SystemExit(main())
