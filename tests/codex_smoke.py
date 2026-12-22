"""Opt-in end-to-end check of the installed, trusted Codex PreToolUse hook."""
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import re
import subprocess
import tempfile
import threading

COMMAND = 'make check'
PROBE = '''import os, time
from pathlib import Path
if os.environ.get("ARBITER_ACTIVE") == "1":
    assert Path.cwd().name == 'second'
    port = int(os.environ["PORT"])
    assert 0 < port < 65536
    print("arbiter-probe-port", port)
else:
    assert Path.cwd().name == 'first'
    deadline = time.process_time() + .55
    while time.process_time() < deadline:
        pass
    print("arbiter-observed")
'''


class Responses(BaseHTTPRequestHandler):
    """Serve a fixed tool request, then finish. Never store the request body."""
    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path != '/v1/responses' or self.server.calls >= 3:
            return self.send_error(404)
        self.rfile.read(int(self.headers.get('Content-Length', '0')))
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.end_headers()
        self.send('response.created', response={'id':'resp_test','object':'response','status':'in_progress'})
        seq = self.server.calls
        item = dict(self.server.items[seq], id=f'fc_probe_{seq}', call_id=f'call_probe_{seq}') if seq < 2 else {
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
    flags = ['--enable','code_mode','--enable','code_mode_only'] if mode=='code' else [
        '--disable','code_mode_only','--disable','code_mode']
    with tempfile.TemporaryDirectory() as project, HTTPServer(('127.0.0.1',0),Responses) as server:
        first,second=(Path(project).resolve()/name for name in ('first','second'))
        def git(*args):
            subprocess.run(['git',*args],cwd=project,check=True,timeout=10,
                           env=dict(os.environ,GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull))
        git('init','-q',str(first))
        (first/'probe.py').write_text(PROBE)
        (first/'Makefile').write_text('check:\n\t@python3 probe.py\n')
        git('-C',str(first),'add','Makefile','probe.py')
        git('-C',str(first),'-c','user.name=fixture','-c','user.email=fixture@example.org',
            'commit','-qm','fixture')
        git('-C',str(first),'worktree','add','--detach','-q',str(second))
        server.calls = 0
        server.items = []
        for tree in (first,second):
            args = json.dumps({'cmd':COMMAND, 'workdir':str(tree), 'yield_time_ms':3000})
            if mode=='code':
                item=dict(type='custom_tool_call',name='exec',
                          input=f'text(await tools.exec_command({args}))')
            else:
                item=dict(type='function_call',name='exec_command',arguments=args)
            server.items.append(item)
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
        if result.returncode or server.calls != 3:
            raise SystemExit(f'{mode}: Codex did not complete the local fixture (exit {result.returncode})')
        observed = False
        for line in result.stdout.splitlines():
            event = json.loads(line)
            job = event.get('item',{})
            if job.get('type') != 'command_execution' or job.get('status') != 'completed':
                continue
            match = re.search(r'arbiter-probe-port (\d+)', job.get('aggregated_output',''))
            if job.get('exit_code') != 0 or ' run --auto -- '+COMMAND not in job.get('command',''):
                continue
            if 'arbiter-observed' in job.get('aggregated_output',''):
                observed = True
            if match and observed:
                print(f'{mode}: Codex observed make check in first, managed it in second on port {match[1]}, test passed')
                return
        raise SystemExit(f'{mode}: no successful automatic rewrite. Check make and python3 on PATH, '
                         'arbiter hook status codex and Codex /hooks trust.')


if __name__=='__main__':
    if any(key in os.environ for key in ('ARBITER_BYPASS','ARBITER_ACTIVE')):
        raise SystemExit('Run outside an arbiter job with ARBITER_BYPASS unset.')
    for dispatch in ('direct','code'):
        check(dispatch)
