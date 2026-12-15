"""Trusted provider configuration and read-only supervisor transports."""
from dataclasses import dataclass
from datetime import datetime, timezone
import fcntl
from functools import partial
import json
import re
from pathlib import Path
import subprocess
import tempfile
import time
from typing import Callable

from .context import _atomic_write
from .runner import ROOT, classify


@dataclass(frozen=True)
class Supervisor:
    provider: str
    model: str
    invoke: Callable[[str, str], tuple[str, str]]
    final_review: Callable[[str, str], tuple[str, str]] | None = None

    @property
    def identity(self):
        return [self.provider, self.model]


class Unavailable(Exception):
    """A sanitized transport failure. Never carry CLI arguments or stderr."""

    def __init__(self, reason, retry_at):
        self.reason = reason
        self.retry_at = retry_at
        reset = datetime.fromtimestamp(retry_at, timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
        super().__init__(f'{reason}, retry after {reset}')


def health_path():
    return Path.home()/'.local/state/agents/supervision/devin-health.json'


def cooldown(path):
    """Share the free model pool's backoff across local hooks and workers."""
    try:
        data = json.loads(path.read_text())
        reason, retry = data['reason'], data['retry_at']
        if (isinstance(reason, str)
                and re.fullmatch(r'rate limit|login required|CLI missing|timeout|CLI exit -?[0-9]{1,4}', reason)
                and type(retry) in (float, int) and time.time() < retry <= time.time() + 86400):
            return Unavailable(reason, retry)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def _cli_failure(error):
    now = time.time()
    if isinstance(error, FileNotFoundError):
        return Unavailable('CLI missing', now + 30)
    if isinstance(error, subprocess.TimeoutExpired):
        return Unavailable('timeout', now + 30)
    message = (error.stderr or b'').decode(errors='replace').lower()
    if 'rate limit' in message or 'quota exceeded' in message:
        # Prefer the reported UTC reset to rounded durations, including across midnight.
        delay = 60
        match = re.search(r'reset[^\n]{0,100}?(?:at )?([01]?\d|2[0-3]):([0-5]\d) utc', message)
        if match:
            target = int(match[1]) * 3600 + int(match[2]) * 60
            delay = (target - now % 86400) % 86400
            if delay > 86340:
                delay = 60
        return Unavailable('rate limit', now + max(1, delay))
    if any(word in message for word in ('not logged in', 'unauthorized', 'login expired', 'not authenticated')):
        return Unavailable('login required', now + 30)
    return Unavailable(f'CLI exit {error.returncode}', now + 30)


def devin(model, request, *, timeout=25):
    path = health_path()
    failure = cooldown(path)
    if failure:
        raise failure
    try:
        return _invoke_devin(model, request, timeout)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError) as error:
        failure = _cli_failure(error)
    # Lock only while comparing deadlines. A late timeout must not shorten a quota wait.
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with path.with_suffix('.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            prior = cooldown(path)
            if prior is None or prior.retry_at < failure.retry_at:
                _atomic_write(path, json.dumps({'reason': failure.reason, 'retry_at': failure.retry_at}))
    except OSError:
        pass  # The original diagnostic remains useful on a read-only filesystem.
    raise failure


def _invoke_devin(model, request, timeout):
    home = Path.home()
    cli = home/'.local/bin/devin'
    env = {'HOME': str(home), 'PATH': '/opt/homebrew/bin:/usr/bin:/bin', 'NO_COLOR': '1'}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        config, prompt, export = (folder/n for n in ('config.json', 'request', 'atif.json'))
        config.write_text(json.dumps({'auto_update': False, 'subagents_enabled': False,
                                      'permissions': {'deny': ['*', 'exec', 'read', 'edit', 'write',
                                                               'run_subagent', 'mcp__*']}}))
        prompt.write_text(request)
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


# Full answer reviews can exceed the command budget. Keep a margin below
# Codex's 95-second outer timeout so we can return an advisory on failure.
ORIGINAL = Supervisor('devin', 'swe-2-1-medium', devin, final_review=partial(devin, timeout=75))
ACTIVE = ORIGINAL
OBSERVER = Supervisor('devin', 'swe-2-1-low', devin)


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
