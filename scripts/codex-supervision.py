#!/usr/bin/env python3
"""Run from a stable, trusted Agents checkout with python3 -I."""
import json
from pathlib import Path
import shlex
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from harness.context import _atomic_write
from harness.supervision import EVENTS, main


def install(target):
    path = target.resolve()
    config = json.loads(path.read_text()) if path.exists() else {}
    hooks = config.setdefault('hooks', {})
    command = shlex.join([sys.executable, '-I', str(Path(__file__).resolve())])
    for name in EVENTS:
        groups = hooks.setdefault(name, [])
        if any(h.get('command') == command for group in groups for h in group['hooks']):
            continue
        groups.append({'hooks': [{'type': 'command', 'command': command, 'timeout': 95, 'onFailure': 'block',
                                  'statusMessage': 'Devin supervision · ' + name}]})
    _atomic_write(path, json.dumps(config, indent=2, ensure_ascii=False) + '\n')


if __name__ == '__main__':
    if sys.argv[1:] == ['--install']:
        install(Path.home()/'.codex/hooks.json')
        print('Registered only. Verify and trust all five commands in Codex /hooks before use.')
    elif len(sys.argv) == 1:
        raise SystemExit(main())
    else:
        raise SystemExit('Use --install to register the hooks')
