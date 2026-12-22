"""Opt-in end-to-end check of the installed, trusted Codex PreToolUse hook."""
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import re
import subprocess
import tempfile
import threading

COMMAND = 'pytest -q -s test_probe.py'
PROBE = '''import os

def test_lease():
    assert os.environ.get("ARBITER_ACTIVE") == "1", "pytest ran outside arbiter"
    port = int(os.environ["PORT"])
    assert 0 < port < 65536
    print("arbiter-probe-port", port)
'''


class Responses(BaseHTTPRequestHandler):
    """Serve a fixed tool request, then finish. Never store the request body."""
    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path != '/v1/responses' or self.server.calls >= 2:
            return self.send_error(404)
        self.rfile.read(int(self.headers.get('Content-Length', '0')))
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.end_headers()
        self.send('response.created', response={'id':'resp_test','object':'response','status':'in_progress'})
        item = self.server.request_item if self.server.calls == 0 else {
            'type':'message', 'id':'msg_end', 'role':'assistant',
            'content':[{'type':'output_text','text':'done'}],
        }
        self.server.calls += 1
        self.send('response.output_item.done', output_index=0, item=item)
        self.send('response.completed', response={'id':'resp_test','output':[item],'status':'completed'})

    def send(self, event, **fields):
        data = json.dumps(dict(type=event, **fields))
        self.wfile.write(f'event: {event}\ndata: {data}\n\n'.encode())
        self.wfile.flush()


def check(mode):
    args = json.dumps({'cmd':COMMAND, 'yield_time_ms':3000})
    item = {'id':'fc_probe', 'call_id':'call_probe'}
    if mode == 'code':
        item.update(type='custom_tool_call', name='exec',
                    input=f'text(await tools.exec_command({args}))')
        flags = ['--enable','code_mode','--enable','code_mode_only']
    else:
        item.update(type='function_call', name='exec_command', arguments=args)
        flags = ['--disable','code_mode_only','--disable','code_mode']
    with tempfile.TemporaryDirectory() as project, HTTPServer(('127.0.0.1',0),Responses) as server:
        (Path(project)/'test_probe.py').write_text(PROBE)
        server.calls = 0
        server.request_item = item
        provider = ('model_providers.arbiter_fixture={name="fixture",wire_api="responses",'
                    f'base_url="http://127.0.0.1:{server.server_port}/v1",'
                    'requires_openai_auth=false,stream_max_retries=0,request_max_retries=0}')
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            result = subprocess.run(
                ['codex','exec','--no-subagents','--ephemeral','--skip-git-repo-check','--json',
                 *flags,'-m','gpt-5.4','-c','model_provider="arbiter_fixture"','-c',provider,
                 '-C',project,'Arbiter local hook check'],
                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
        finally:
            server.shutdown()
        if result.returncode or server.calls != 2:
            raise SystemExit(f'{mode}: Codex did not complete the local fixture (exit {result.returncode})')
        for line in result.stdout.splitlines():
            event = json.loads(line)
            job = event.get('item',{})
            if job.get('type') != 'command_execution' or job.get('status') != 'completed':
                continue
            match = re.search(r'arbiter-probe-port (\d+)', job.get('aggregated_output',''))
            if match and job.get('exit_code') == 0 and ' run --auto -- '+COMMAND in job.get('command',''):
                print(f'{mode}: Codex rewrote plain pytest, worker reported port {match[1]}, test passed')
                return
        raise SystemExit(f'{mode}: no successful automatic rewrite. Check pytest on PATH, '
                         'arbiter hook status codex and Codex /hooks trust.')


if __name__=='__main__':
    if any(key in os.environ for key in ('ARBITER_BYPASS','ARBITER_ACTIVE')):
        raise SystemExit('Run outside an arbiter job with ARBITER_BYPASS unset.')
    for dispatch in ('direct','code'):
        check(dispatch)
