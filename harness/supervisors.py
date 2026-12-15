"""Trusted provider configuration and read-only supervisor transports."""
from dataclasses import dataclass
import json
import re
from pathlib import Path
import subprocess
import tempfile
from typing import Callable

from .runner import ROOT, classify


@dataclass(frozen=True)
class Supervisor:
    provider: str
    model: str
    invoke: Callable[[str, str], tuple[str, str]]

    @property
    def identity(self):
        return [self.provider, self.model]


def devin(model, request):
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
                                stderr=subprocess.DEVNULL, timeout=75, check=True)
        trajectory = json.loads(export.read_text())
        if any(step.get('tool_calls') for step in trajectory['steps']):
            raise ValueError('unexpected tool call')
        event = dict(type='devin_result', exit_code=result.returncode, trajectory=trajectory)
        reply = classify('devin', json.dumps(event), '', result.returncode)
        if reply.status != 'completed':
            raise ValueError('missing final response')
        return reply.actual_model, reply.text


ORIGINAL = Supervisor('devin', 'swe-2-1-medium', devin)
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
