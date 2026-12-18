"""Windows MiniAI side of Stop. JSON stdin, local inference, no chat or thinking logs."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import time


def generate(worker, payload):
    base = '127.0.0.1:' + str(worker['port']())
    api = worker['api']
    url = 'http://' + base + '/api'
    schema = {'type': 'object', 'required': ['verdict', 'issue', 'quote'], 'properties': {
        'verdict': {'type': 'string', 'enum': ['pass', 'revise']},
        'issue': {'type': 'string'},
        'quote': {'type': 'string', 'enum': ['', *payload['quotes']]},
    }}
    request = dict(model='deepseek-r1:7b', prompt=payload['prompt'], stream=False, think=True,
                   format=schema, options=dict(num_ctx=12288, num_predict=1600, temperature=0))
    proc = subprocess.Popen([worker['OLLAMA'], 'serve'], cwd=worker['ROOT'],
                            env=dict(os.environ, OLLAMA_HOST=base, OLLAMA_NO_CLOUD='1'),
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(40):
            if proc.poll() is not None:
                raise RuntimeError('Ollama exited')
            try:
                api(url + '/version', timeout=1)
                break
            except OSError:
                time.sleep(0.25)
        else:
            raise TimeoutError('Ollama startup')
        result = api(url + '/generate', request, timeout=70)
        return {k: result[k] for k in ('model', 'done_reason', 'prompt_eval_count', 'response')}
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(5)


def main():
    import msvcrt
    worker = runpy.run_path(str(Path(os.environ['LOCALAPPDATA'])/'MiniAI/bin/worker.py'))
    data = json.load(sys.stdin)
    with (worker['ROOT']/'worker.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        print(json.dumps(generate(worker, data)))


if __name__ == '__main__':
    main()
