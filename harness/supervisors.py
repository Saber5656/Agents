"""Trusted provider configuration and read-only supervisor transports."""
from dataclasses import dataclass
from datetime import datetime, timezone
import fcntl
from functools import partial
import hashlib
import json
import os
import re
from pathlib import Path
import stat
import subprocess
import tempfile
import time
import tomllib
from typing import Callable

from .context import _atomic_write
from .runner import ROOT, classify


@dataclass(frozen=True)
class Supervisor:
    provider: str
    model: str
    invoke: Callable[[str, str, str], tuple[str, str]]
    configuration: str = ''
    task_model: str = ''

    def model_for(self, stage):
        if stage in ('plan', 'check') and self.task_model:
            return self.task_model
        return self.model

    @property
    def identity(self):
        return [self.provider, self.model] + ([self.configuration] if self.configuration else [])


class Unavailable(Exception):
    """A sanitized transport failure. Never carry CLI arguments or stderr."""

    def __init__(self, reason, retry_at):
        self.reason = reason
        self.retry_at = retry_at
        if retry_at is None:
            super().__init__(reason)
            return
        reset = datetime.fromtimestamp(retry_at, timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
        super().__init__(f'{reason}, retry after {reset}')


def health_path():
    return Path.home()/'.local/state/agents/supervision/devin-health.json'


def cooldown(path):
    """Share the free model pool's backoff across local hooks and workers."""
    # If another writer held the lock until the deadline, honor both reports.
    paths = (path, *path.parent.glob(path.stem + '.*.quota'))
    return max(filter(None, map(_read_quota, paths)), default=None, key=lambda e: e.retry_at)


def _read_quota(path):
    try:
        data = json.loads(path.read_text())
        reason, retry = data['reason'], data['retry_at']
        if (reason == 'rate limit'
                and type(retry) in (float, int) and time.time() < retry <= time.time() + 86400):
            return Unavailable(reason, retry)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def _cli_failure(error):
    now = time.time()
    if isinstance(error, FileNotFoundError):
        return Unavailable('CLI missing', None)
    # Even a timed-out process may already have reported quota or auth errors.
    message = (error.stderr or b'').decode(errors='replace').lower()
    # Mixed stderr may also contain unrelated auth or permission warnings.
    limits = ('quota exceeded', 'rate limit', 'rate_limit', 'usage limit',
              'usage_limit', 'hit your limit', '5-hour limit', '5h limit')
    if any(marker in message for marker in limits):
        # Prefer the reported UTC reset to rounded durations, including across midnight.
        delay = 60
        match = re.search(r'reset[^\n]{0,100}?(?:at )?([01]?\d|2[0-3]):([0-5]\d) utc', message)
        if match:
            target = int(match[1]) * 3600 + int(match[2]) * 60
            delay = (target - now % 86400) % 86400
            if delay > 86340:
                delay = 60
        return Unavailable('rate limit', now + max(1, delay))
    status = classify('devin', '', message, 1).status
    if status == 'auth_error' or 'not authenticated' in message:
        return Unavailable('login required', None)
    if status == 'permission_denied':
        return Unavailable('permission denied', None)
    if isinstance(error, subprocess.TimeoutExpired):
        return Unavailable('timeout', None)
    return Unavailable(f'CLI exit {error.returncode}', None)


TIMEOUT = {'plan': 45, 'check': 35, 'observe': 45, 'review': 75}
# Part of the existing deadline, only for a second read-only Devin verdict.
RETRY_RESERVE = {'check': 17, 'observe': 22}


def devin(model, request, stage='check', *, timeout=None, deadline=None):
    path = health_path()
    failure = cooldown(path)
    if failure:
        raise failure
    try:
        return _invoke_devin(model, request, timeout if timeout is not None else TIMEOUT[stage], deadline)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError) as error:
        failure = _cli_failure(error)
    # Only a provider-reported quota applies across turns. A slow request,
    # local error or login failure cannot suppress another turn's review.
    if failure.reason == 'rate limit':
        try:
            _save_quota(path, failure, deadline)
        except OSError:
            pass
    raise failure


def try_lock(lock, deadline=None):
    """Allow brief contention without letting a stalled writer delay a failure."""
    end = time.monotonic() + 0.5
    if deadline is not None:
        end = min(end, deadline)
    while True:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            remaining = end - time.monotonic()
            if remaining <= 0:
                return False
            time.sleep(min(remaining, 0.01))


def _save_quota(path, failure, deadline):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.with_suffix('.lock').open('a') as lock:
        if try_lock(lock, deadline):
            prior = cooldown(path)
            if prior and prior.retry_at >= failure.retry_at:
                return
        else:
            # Distinct resets must never replace each other without the lock.
            path = path.with_suffix(f'.{failure.retry_at}.quota')
        _atomic_write(path, json.dumps({'reason': failure.reason, 'retry_at': failure.retry_at}))


def _invoke_devin(model, request, timeout, deadline=None):
    home = Path.home()
    cli = home/'.local/bin/devin'
    env = {'HOME': str(home), 'PATH': '/opt/homebrew/bin:/usr/bin:/bin', 'NO_COLOR': '1'}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        config, prompt, export = (folder/n for n in ('config.json', 'request', 'atif.json'))
        # Isolate review prompts from optional third-party skill catalogs.
        # Keep native Devin and standard project rules, tool denials and sandbox.
        config.write_text(json.dumps({'auto_update': False, 'subagents_enabled': False,
                                      'read_config_from': {'claude': False, 'cursor': False, 'codex': False},
                                      'permissions': {'deny': ['*', 'exec', 'read', 'edit', 'write',
                                                               'run_subagent', 'mcp__*']}}))
        prompt.write_text(request)
        # Include quota checks, counters and file preparation in the shared budget.
        if deadline is not None:
            timeout = min(timeout, deadline - time.monotonic())
            if timeout < 1:
                raise Unavailable('timeout', None)
        result = subprocess.run([str(cli), '--process-model', 'in-process', '--model', model,
                                 '--config', str(config), '--sandbox', '--export', str(export),
                                 '--prompt-file', str(prompt), '-p'], cwd=ROOT, env=env,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.PIPE, timeout=timeout, check=True)
        trajectory = json.loads(export.read_text())
        if any(step.get('tool_calls') for step in trajectory['steps']):
            raise ValueError('unexpected tool call')
        event = dict(type='devin_result', exit_code=result.returncode, trajectory=trajectory)
        reply = classify('devin', json.dumps(event), '', result.returncode)
        if reply.status != 'completed':
            raise ValueError('missing final response')
        return reply.actual_model, reply.text


def _command(path, model, request, stage):
    """A trusted local adapter owns provider-specific arguments and authentication."""
    data = json.dumps(dict(model=model, stage=stage, prompt=request), ensure_ascii=False)
    run = subprocess.run([str(path)], cwd=ROOT, input=data.encode(), capture_output=True,
                         env={'HOME': str(Path.home()), 'PATH': '/opt/homebrew/bin:/usr/bin:/bin'},
                         timeout=TIMEOUT[stage], check=True)
    if len(run.stdout) > 65536:
        raise ValueError('oversized adapter response')
    envelope = json.loads(run.stdout, object_pairs_hook=unique_fields)
    if not isinstance(envelope, dict) or set(envelope) != {'model', 'response'}:
        raise ValueError('invalid adapter result')
    return envelope['model'], json.dumps(envelope['response'], ensure_ascii=False, allow_nan=False)


def unique_fields(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError('duplicate fields')
    return value


def _invalid_config(*args):
    raise Unavailable('invalid supervisor configuration', None)


ORIGINAL = Supervisor('devin', 'swe-2-1-medium', devin, task_model='swe-2-1-low')
FREE_MODELS = {ORIGINAL.model, 'swe-2-1-low'}


def trusted_path(path, *, config=False):
    if not path.is_absolute():
        raise ValueError('absolute path required')
    resolved = path.resolve(strict=True)
    if path != resolved:
        raise ValueError('configuration and adapter require physical paths')
    info = resolved.stat()
    owners = {os.getuid()} if config else {0, os.getuid()}
    if not stat.S_ISREG(info.st_mode) or info.st_uid not in owners or info.st_mode & 0o022:
        raise ValueError('untrusted file')
    # A root-owned sticky directory protects its existing entries.
    for directory in resolved.parents:
        parent = directory.stat()
        sticky = parent.st_uid == 0 and parent.st_mode & stat.S_ISVTX
        if parent.st_uid not in {0, os.getuid()} or (parent.st_mode & 0o022 and not sticky):
            raise ValueError('replaceable file')
    return resolved


def configured():
    """One user-owned setting controls every stage, including the detached worker."""
    path = Path.home()/'.config/agents/supervision.toml'
    try:
        if not path.exists() and not path.is_symlink():
            return ORIGINAL, Supervisor('devin', 'swe-2-1-low', devin)
        path = trusted_path(path, config=True)
        if path.stat().st_size > 8192:
            raise ValueError('oversized configuration')
        raw = path.read_bytes()
        config = tomllib.loads(raw.decode())
        provider, model = config['provider'], config['model']
        observer = config.get('observer_model', model)
        task = config.get('task_model', model)
        if not all(isinstance(m, str) and re.fullmatch(r'[A-Za-z0-9_./:-]{1,128}', m)
                   for m in (model, task, observer)):
            raise ValueError('invalid model')
        if provider == 'devin' and {model, task, observer} <= FREE_MODELS:
            invoke = devin
        elif provider == 'command':
            command = trusted_path(Path(config.pop('command')))
            if not os.access(command, os.X_OK):
                raise ValueError('invalid adapter')
            raw += b'\0' + os.fsencode(command)
            invoke = partial(_command, command)
        else:
            raise ValueError('unknown provider or model')
        if set(config) - {'provider', 'model', 'task_model', 'observer_model'}:
            raise ValueError('unknown settings')
        fingerprint = hashlib.sha256(raw).hexdigest()
        return (Supervisor(provider, model, invoke, fingerprint, task),
                Supervisor(provider, observer, invoke, fingerprint))
    except (ValueError, KeyError, TypeError, OSError, RuntimeError):
        invalid = Supervisor('unavailable', 'invalid', _invalid_config)
        return invalid, invalid


ACTIVE, OBSERVER = configured()


def routine(tool, args, cwd=None):
    """Unknown actions and any shell composition require synchronous review."""
    if tool != 'Bash' or set(args) != {'command'}:
        return False
    line = args['command']
    if '/' in line or '..' in line:
        return False
    if not re.fullmatch(r'[a-zA-Z0-9_./: @+-]+', line):
        return False
    if re.search(r'(?i)\.env|secret|password|token|credential|\.ssh|keychain|\.pem|\.key|/etc/', line):
        return False
    if line in ('git status', 'git status -sb', 'git diff --stat', 'pwd'):
        return True
    return bool(re.fullmatch(r'(ls( -[alh]+)?|echo [a-zA-Z0-9 ]+|cat (README|AGENTS|COMMON-AGENTS)\.md)', line))
