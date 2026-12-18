#!/usr/bin/env python3
"""Register two user hooks or handle a single command hook on stdin."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import threading

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
from harness.context import _atomic_write
from harness.handoff import EVENTS, MODEL, REVIEWER, blocked, decode, handle

STATE = Path.home()/'.local/state/agents/handoff'
TARGET = Path.home()/'.codex/hooks.json'


def command():
    return shlex.join([sys.executable, '-I', str(HERE)])


def profile(source, *, preparing):
    data = decode(source)
    hooks = data.setdefault('hooks', {})
    legacy = str(HERE.with_name('codex-supervision.py'))
    for event, groups in list(hooks.items()):
        kept = []
        for group in groups:
            others = []
            for entry in group['hooks']:
                cmd = entry.get('command', '')
                if 'codex-supervision.py' in cmd or HERE.name in cmd:
                    argv = shlex.split(cmd)
                    if (len(argv) != 3 or argv[1:] != ['-I', legacy] or
                            entry.get('statusMessage') != 'Devin supervision · ' + event):
                        raise ValueError('Unexpected supervisor hook. Inspect before replacing.')
                    if not preparing:
                        continue
                others.append(entry)
            # Codex keys trust by file, event, group and handler index.
            if others or event in EVENTS:
                kept.append({**group, 'hooks': others})
        if kept:
            hooks[event] = kept
        else:
            del hooks[event]
    for event in EVENTS:
        entry = dict(type='command', command=command(), timeout=105,
                     onFailure='block' if event == 'UserPromptSubmit' else 'continue',
                     statusMessage='Gemini · ' + MODEL if event == 'UserPromptSubmit'
                     else 'Windows · ' + REVIEWER)
        if event == 'UserPromptSubmit':
            entry['additionalContextLimit'] = 0
        hooks.setdefault(event, []).append({'hooks': [entry]})
    return json.dumps(data, ensure_ascii=False, indent=2) + '\n'


def backup_path(target):
    return target.parent / ('.' + target.name + '.before-handoff')


def current(path):
    return path.read_text() if path.exists() else None


def registration(target):
    saved = decode(backup_path(target).read_text())
    path = target.resolve()
    if str(path) != saved['path'] or current(path) not in (saved['before'], saved['prepared'], saved['after']):
        raise ValueError('Hooks changed since registration. Refusing to overwrite.')
    return saved


def prepare(target):
    path = target.resolve()
    backup = backup_path(target)
    if backup.is_symlink():
        raise ValueError('Unexpected backup link.')
    if backup.exists():
        saved = registration(target)
        if current(path) in (saved['prepared'], saved['after']):
            return
        if saved['active']:
            raise ValueError('Previous settings already restored. Check the backup.')
    else:
        source = current(path)
        config = '{}' if source is None else source
        saved = dict(path=str(path), before=source, active=False,
                     prepared=profile(config, preparing=True), after=profile(config, preparing=False))
        target.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(backup, json.dumps(saved))
    # A retry can resume after backup creation but before the first settings write.
    if current(path) != saved['before']:
        raise ValueError('Hook configuration changed during registration.')
    _atomic_write(path, saved['prepared'])


def staged(target):
    backup = backup_path(target)
    if backup.exists():
        return not decode(backup.read_text())['active']
    if target.exists() and HERE.name in target.read_text():
        raise ValueError('Missing handoff registration record.')
    return False


def list_hooks():
    # Query the desktop binary itself. Never infer, compute or store trust.
    binary = '/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex'
    with subprocess.Popen([binary, 'app-server'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True) as proc:
        def rpc(i, method, params):
            proc.stdin.write(json.dumps(dict(id=i, method=method, params=params)) + '\n')
            proc.stdin.flush()
            for line in proc.stdout:
                msg = json.loads(line)
                if msg.get('id') == i:
                    return msg['result']
            raise ValueError('Cannot verify hook registration.')
        timer = threading.Timer(20, proc.kill)
        timer.start()
        try:
            rpc(1, 'initialize', dict(clientInfo=dict(name='handoff', version='1'),
                                      capabilities=dict(experimentalApi=True)))
            data, = rpc(2, 'hooks/list', dict(cwds=[str(HERE.parents[1])]))['data']
            if data['errors']:
                raise ValueError('Codex reports a hook configuration error.')
            return data['hooks']
        finally:
            proc.terminate()
            timer.cancel()


def activate(target, native):
    saved = registration(target)
    matches = [h for h in native if h['command'] == command() and h['sourcePath'] == str(target)]
    if (len(matches) != 2 or {h['eventName'] for h in matches} != {'userPromptSubmit', 'stop'}
            or any(not h['enabled'] or h['trustStatus'] != 'trusted' for h in matches)):
        raise ValueError('Review and trust both Gemini and Windows hooks in /hooks before activation.')
    if current(target) not in (saved['prepared'], saved['after']):
        raise ValueError('Finish preparation before activation.')
    _atomic_write(target.resolve(), saved['after'])
    _atomic_write(backup_path(target), json.dumps(dict(saved, active=True)))


def restore(target):
    saved = registration(target)
    if saved['before'] is None:
        target.resolve().unlink(missing_ok=True)
    else:
        _atomic_write(target.resolve(), saved['before'])
    backup_path(target).unlink()


def main():
    os.umask(0o077)
    if sys.argv[1:] == ['--prepare']:
        prepare(TARGET)
        print('Review the two new commands in /hooks before running --activate.')
    elif sys.argv[1:] == ['--activate']:
        activate(TARGET, list_hooks())
        print('Profile switched. Restart Codex and verify both hooks in /hooks.')
    elif sys.argv[1:] == ['--restore']:
        restore(TARGET)
        print('Previous configuration restored. Check hook trust before use.')
    elif len(sys.argv) == 1:
        try:
            output = {} if staged(TARGET) else handle(decode(sys.stdin.read()), STATE)
        except Exception:
            output = blocked('入力フックを処理できませんでした。設定を確認してください。')
        print(json.dumps(output))
    else:
        raise SystemExit('Expected --prepare, --activate, --restore, or a hook event on stdin.')


if __name__ == '__main__':
    main()
