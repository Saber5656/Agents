#!/usr/bin/env python3
"""Run from a stable, trusted Agents checkout with python3 -I."""
import json
import re
from pathlib import Path
import shlex
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from harness.context import _atomic_write
from harness.supervision import EVENTS, counts, drain, main
from harness.supervisors import ACTIVE, OBSERVER, cooldown, health_path


def install(target):
    path = target.resolve()
    config = json.loads(path.read_text()) if path.exists() else {}
    hooks = config.setdefault('hooks', {})
    if any('codex-handoff.py' in h.get('command', '') for groups in hooks.values()
           for group in groups for h in group['hooks']):
        raise ValueError('Restore the handoff profile before registering legacy supervision.')
    command = shlex.join([sys.executable, '-I', str(Path(__file__).resolve())])
    for name in EVENTS:
        groups = hooks.setdefault(name, [])
        matches = [h for group in groups for h in group['hooks'] if h.get('command') == command]
        if matches:
            for hook in matches:
                if hook.get('statusMessage') == 'Devin supervision · ' + name:
                    hook['onFailure'] = 'continue'
            continue
        groups.append({'hooks': [{'type': 'command', 'command': command, 'timeout': 95, 'onFailure': 'continue',
                                  'statusMessage': 'Devin supervision · ' + name}]})
    _atomic_write(path, json.dumps(config, indent=2, ensure_ascii=False) + '\n')


if __name__ == '__main__':
    if sys.argv[1:] == ['--install']:
        install(Path.home()/'.codex/hooks.json')
        print('Registered only. Verify and trust all five commands in Codex /hooks before use.')
    elif sys.argv[1:] == ['--status']:
        failure = cooldown(health_path()) if ACTIVE.provider == 'devin' else None
        status = {'provider': ACTIVE.provider, 'model': ACTIVE.model,
                  'task_model': ACTIVE.model_for('plan'), 'observer_model': OBSERVER.model,
                  'today_utc': counts(health_path().parent)['stages'], 'state': 'no_active_cooldown'}
        if failure:
            status.update(state='cooldown', reason=failure.reason, retry_at=failure.retry_at,
                          message=str(failure))
        elif ACTIVE.provider == 'unavailable':
            status.update(state='invalid_configuration')
        print(json.dumps(status))
    elif (len(sys.argv) == 4 and sys.argv[1] == '--watch'
          and re.fullmatch(r'[a-f0-9]{64}\.turn', sys.argv[2])
          and re.fullmatch(r'[a-f0-9]{32}', sys.argv[3])):
        drain(Path.home()/'.local/state/agents/supervision'/sys.argv[2], sys.argv[3])
    elif len(sys.argv) == 1:
        raise SystemExit(main())
    else:
        raise SystemExit('Use --install to register the hooks')
