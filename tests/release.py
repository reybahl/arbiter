import json
import os
from pathlib import Path
import pty
import select
import shlex
import shutil
import signal
import socket
import subprocess as sp
import tempfile
import termios
import time
import unittest

BIN=os.environ.get('TEST_ARBITER', str(Path(__file__).resolve().parents[1]/'arbiter'))

class Release(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(dir='/tmp')
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.env=dict(os.environ,HOME=tmp.name,ARBITER_HOME=str(self.home/'run'),ARBITER_IDLE='1',TERM='xterm-256color')
        for k in ('CODEX_HOME','CLAUDE_CONFIG_DIR','XDG_CONFIG_HOME','CURSOR_CONFIG_DIR','GEMINI_CONFIG_DIR',
                  'ARBITER_BYPASS','ARBITER_ACTIVE','ARBITER_POLICY'):
            self.env.pop(k,None)
        self.claude=self.home/'.claude/settings.json'
        self.codex=self.home/'.codex/hooks.json'
        self.plugin=self.home/'.config/opencode/plugins/arbiter.js'
        self.cursor=self.home/'.cursor/hooks.json'
        self.antigravity=self.home/'.gemini/config/hooks.json'

    def cli(self,*args,data=None,ok=True):
        p=sp.run([BIN,*args],env=self.env,cwd=self.home,input=data,text=True,capture_output=True,timeout=8)
        self.assertEqual(p.returncode==0,ok,p.stderr)
        return p.stdout

    def event(self,cmd,agent='claude',tool='Bash'):
        payload={'hook_event_name':'PreToolUse','tool_name':tool,
                 'tool_input':{'command':cmd,'description':'café 🐋','timeout':45000,'other':[None,True,{'k':-1.5}]}}
        output=self.cli('hook',agent,data=json.dumps(payload))
        if not output: return None
        result=json.loads(output)['hookSpecificOutput']
        self.assertEqual(result['hookEventName'],'PreToolUse')
        self.assertEqual(result.get('permissionDecision'),'allow' if agent=='codex' else None)
        new=result['updatedInput']
        rewritten=new.pop('command')
        payload['tool_input'].pop('command')
        self.assertEqual(new,payload['tool_input'])
        return rewritten

    def test_exact_roundtrip(self):
        self.assertEqual(self.cli('hook','status').count('absent'),5)
        for before in [None,'{  }\n','{ "hooks" : { "Stop": [] }, "x":1.0 }\n',
                       '{"hooks":{"PreToolUse":[  ]}}',
                       '{"hooks":{"PreToolUse":[ {"matcher":"Read", "hooks":[{"type":"command","command":"echo other"}]} ]}}']:
            files=[self.claude,self.codex]
            for f in files:
                f.parent.mkdir(exist_ok=True)
                if before is not None: f.write_text(before)
            self.cli('hook','install')
            files.extend([self.plugin,self.cursor,self.antigravity])
            state=[f.read_bytes() for f in files]
            self.cli('hook','install')
            self.assertEqual(state,[f.read_bytes() for f in files])
            self.assertEqual(self.cli('hook','status').count('installed'),5)
            for f in files[:2]:
                hook=json.loads(f.read_text())['hooks']['PreToolUse'][0]
                self.assertEqual(hook['matcher'],'Bash')
                self.assertEqual(Path(shlex.split(hook['hooks'][0]['command'])[0]).resolve(),Path(BIN).resolve())
            chook=json.loads(self.cursor.read_text())['hooks']['preToolUse'][0]
            self.assertEqual(chook['matcher'],'Shell')
            self.assertEqual(Path(shlex.split(chook['command'])[0]).resolve(),Path(BIN).resolve())
            ahook=json.loads(self.antigravity.read_text())['arbiter']['PreToolUse'][0]
            self.assertEqual(ahook['matcher'],'run_command')
            self.assertEqual(Path(shlex.split(ahook['hooks'][0]['command'])[0]).resolve(),Path(BIN).resolve())
            self.cli('hook','uninstall')
            self.cli('hook','uninstall')
            for f in files:
                if before is None or f in (self.plugin,self.cursor,self.antigravity): self.assertFalse(f.exists())
                else:
                    self.assertEqual(f.read_text(),before)
                    f.unlink()

    def test_cursor_and_antigravity_roundtrip_and_payloads(self):
        # Cursor: existing hooks preserved, roundtrip exact, Shell preToolUse rewrite + cwd
        for before in [None,'{"version":1,"hooks":{"afterFileEdit":[{"command":"echo x"}]}}\n',
                       '{"version":1,"hooks":{"preToolUse":[{"matcher":"Write","command":"echo w"}]}}']:
            self.cursor.parent.mkdir(exist_ok=True)
            if before is not None: self.cursor.write_text(before)
            self.cli('hook','install','cursor')
            self.cli('hook','install','cursor')
            self.assertIn('installed',self.cli('hook','status','cursor'))
            self.cli('hook','uninstall','cursor')
            if before is None: self.assertFalse(self.cursor.exists())
            else:
                self.assertEqual(self.cursor.read_text(),before)
                self.cursor.unlink()
        # Antigravity: sibling top-level hooks preserved, roundtrip exact
        for before in [None,'{"lint":{"PostToolUse":[{"matcher":"run_command","hooks":[{"command":"echo ok"}]}]}}\n']:
            self.antigravity.parent.mkdir(parents=True,exist_ok=True)
            if before is not None: self.antigravity.write_text(before)
            self.cli('hook','install','antigravity')
            self.cli('hook','install','antigravity')
            self.assertIn('installed',self.cli('hook','status','antigravity'))
            self.cli('hook','uninstall','antigravity')
            if before is None: self.assertFalse(self.antigravity.exists())
            else:
                self.assertEqual(self.antigravity.read_text(),before)
                self.antigravity.unlink()
        # Payload rewriting + cwd resolution for both Cursor and Antigravity
        sub=self.home/'ws'
        sub.mkdir()
        tool=sub/'local-check'
        tool.write_text('#!/bin/sh\nexit 0\n')
        tool.chmod(0o700)
        cpayload=json.dumps({'hook_event_name':'preToolUse','tool_name':'Shell','cwd':str(sub),
                             'tool_input':{'command':'./local-check --fast','timeout':30}})
        cout=json.loads(self.cli('hook','cursor',data=cpayload))
        self.assertTrue(cout['updated_input']['command'].endswith(' run --auto -- ./local-check --fast'))
        self.assertEqual(cout['updated_input']['timeout'],30)
        cskip=json.loads(self.cli('hook','cursor',data=json.dumps(
            {'hook_event_name':'preToolUse','tool_name':'Shell','tool_input':{'command':'echo hi'}})))
        self.assertEqual(cskip,{})
        apayload=json.dumps({'hookEventName':'PreToolUse','cwd':str(sub),
                             'toolCall':{'name':'run_command','args':{'CommandLine':'./local-check "a b"'}}})
        aout=json.loads(self.cli('hook','antigravity',data=apayload))
        self.assertEqual(aout['decision'],'allow')
        self.assertTrue(aout['overwrite']['CommandLine'].endswith(' run --auto -- ./local-check "a b"'))
        askip=json.loads(self.cli('hook','antigravity',data=json.dumps(
            {'hookEventName':'PreToolUse','toolCall':{'name':'run_command','args':{'CommandLine':'echo hi'}}})))
        self.assertEqual(askip,{})

    def test_preserves_later_additions(self):
        self.cli('hook','install','codex')
        config=json.loads(self.codex.read_text())
        item={'matcher':'Read','hooks':[{'type':'command','command':'my-command'}]}
        config['hooks']['PreToolUse'].insert(0,item)
        config['other']=123
        self.codex.write_text(json.dumps(config,indent=2))
        self.cli('hook','uninstall','codex')
        self.assertEqual(json.loads(self.codex.read_text()),{'other':123,'hooks':{'PreToolUse':[item]}})
        self.assertFalse(self.claude.exists())

    def test_empty_config_env_vars_fallback(self):
        self.env.update(XDG_CONFIG_HOME='',CLAUDE_CONFIG_DIR='',CODEX_HOME='',
                        CURSOR_CONFIG_DIR='',GEMINI_CONFIG_DIR='')
        self.cli('hook','install')
        all_files=(self.claude,self.codex,self.plugin,self.cursor,self.antigravity)
        self.assertTrue(all(p.exists() for p in all_files))
        self.assertEqual(self.cli('hook','status').count('installed'),5)
        self.cli('hook','uninstall')
        self.assertFalse(any(p.exists() for p in all_files))

    def test_invalid_or_conflicting_configs(self):
        self.codex.parent.mkdir()
        for value in ['{"hooks":', '{"hooks":42}','{"hooks":{"PreToolUse":{}}}', '{"hooks":{},"hooks":{}}',
                      '{"x":"bad\\u123"}','[true]', '{"hooks":{"PreToolUse":[{"hooks":"oops"}]}}']:
            self.codex.write_text(value)
            self.cli('hook','install',ok=False)
            self.assertEqual(self.codex.read_text(),value)
            self.assertFalse(self.claude.exists())
        self.codex.unlink()
        self.plugin.parent.mkdir(parents=True)
        self.plugin.write_text('my custom plugin')
        self.cli('hook','install',ok=False)
        self.assertEqual(self.plugin.read_text(),'my custom plugin')
        self.assertFalse(self.claude.exists())

    def test_rewrite_only_literals(self):
        self.env['PATH']=str(self.home)+':'+self.env['PATH']
        for name in ['go','make','next','bun','pnpm','cargo','pytest','tsc','npm','custom-check']:
            f=self.home/name
            f.write_text('#!/bin/sh\nexit 0\n')
            f.chmod(0o700)
        self.assertIsNone(self.event('a_shell_only_function arg'))
        for cmd in ['go build ./...','make check','git status','cargo fmt','npm run build','python3 tests/test.py',
                    './custom-check --full','/usr/bin/cc -c input.c','cargo build --release','cargo check','cargo test -- --nocapture','tsc --noEmit',
                    'next build','pytest -q "a b.py"', "pytest -k 'a | b'",'bun install','npm install','pnpm install']:
            for agent in ['claude','codex']:
                out=self.event(cmd,agent)
                self.assertTrue(out.endswith(' run --auto -- '+cmd),out)
                self.assertIsNone(self.event(out,agent))
        for cmd in ['source profile','cd foo','echo hi','exit','export X=1','sudo make check','arbiter top','tsc --watch',
                    'pytest --pdb','tsc --help','bash -i','next dev','pytest | tee out','cargo test && echo end',
                    'ENV=x cargo test','pytest "$HOME"','tsc $(echo oops)','tsc; true','tsc\necho x',
                    'pytest 2>file','tsc \x60pwd\x60','tsc # comment','tsc "unclosed','ARBITER_BYPASS=1 cargo build']:
            self.assertIsNone(self.event(cmd),cmd)
        self.assertIsNone(self.event('cargo build',tool='Read'))
        (self.home/'subdir').mkdir()
        self.assertIsNone(self.event('./subdir'))
        self.env['ARBITER_BYPASS']='1'
        self.assertIsNone(self.event('cargo build'))
        self.assertEqual(self.cli('hook','rewrite',data='pytest'),'')

    def test_hook_exec_with_quotes_and_spaces(self):
        folder=self.home/"dev's tools"
        folder.mkdir()
        binary=folder/'arbiter'
        shutil.copy2(BIN,binary)
        self.env['PATH']=str(folder)+':'+self.env['PATH']
        fake=folder/'pytest'
        fake.write_text('#!/bin/sh\nprintf "%s|%s|%s" "$ARBITER_ACTIVE" "$1" "$2"\n')
        fake.chmod(0o700)
        sp.run([binary,'hook','install','claude'],env=self.env,check=True,stdout=sp.PIPE)
        hook=json.loads(self.claude.read_text())['hooks']['PreToolUse'][0]['hooks'][0]['command']
        payload=json.dumps(dict(hook_event_name='PreToolUse',tool_name='Bash',tool_input={'command':"""pytest "a b" 'c | d'"""}))
        out=sp.check_output(['/bin/sh','-c',hook],env=self.env,text=True,input=payload)
        rewritten=json.loads(out)['hookSpecificOutput']['updatedInput']['command']
        for expected in ['|a b|c | d','|a b|c | d']:
            self.assertEqual(sp.check_output(['/bin/sh','-c',rewritten],env=self.env,text=True),expected)
            self.env['ARBITER_BYPASS']='1'

    def test_opencode_plugin(self):
        self.env['PATH']=str(self.home)+':'+self.env['PATH']
        for name in ['cargo','tsc']:
            f=self.home/name
            f.write_text('#!/bin/sh\nexit 0\n')
            f.chmod(0o700)
        self.cli('hook','install','opencode')
        module=self.home/'test.mjs'
        module.write_text(self.plugin.read_text())
        script="""
        import plugin from './test.mjs'
        import assert from 'node:assert/strict'
        let before
        await plugin.setup({tool:{hook:async (name, fn)=>{assert.equal(name,'execute.before');before=fn}}})
        const event={tool:'bash',input:{command:'cargo build',description:'ok'}}
        before(event)
        assert(event.input.command.endsWith(' run --auto -- cargo build'))
        assert.equal(event.input.description,'ok')
        const old=await plugin.server()
        const output={args:{command:'tsc --noEmit'}}
        await old['tool.execute.before']({tool:'bash'},output)
        assert(output.args.command.endsWith(' run --auto -- tsc --noEmit'))
        for (const cmd of ['cd folder','bash -i','cargo check | cat']) {
          const input={command:cmd};before({tool:'bash',input});assert.equal(input.command,cmd)
        }
        process.env.ARBITER_BYPASS='1'
        const input={command:'cargo build'};before({tool:'bash',input});assert.equal(input.command,'cargo build')
        """
        sp.run(['node','--input-type=module','-e',script],cwd=self.home,env=self.env,check=True,timeout=12)

    def test_shims_are_selective(self):
        self.cli('shims','install')
        folder=self.home/'run/shims'
        self.env['PATH']=f'{folder}:{self.home}:'+self.env['PATH']
        for name in ['cargo','tsc','next','pytest','npm','pnpm','bun']:
            f=self.home/name
            f.write_text('#!/bin/sh\necho "${ARBITER_ACTIVE:-direct}"\n')
            f.chmod(0o700)
        for cmd in ['npm login','cargo fmt','next dev','tsc --watch','pytest --pdb','pnpm start','bun run','pytest -q','tsc --noEmit']:
            self.assertEqual(sp.check_output(cmd.split(),env=self.env,text=True).strip(),'direct')
        for cmd in ['cargo test','npm install','pnpm install','bun install']:
            self.assertEqual(sp.check_output(cmd.split(),env=self.env,text=True).strip(),'1')
        fake=self.home/'npm'
        fake.write_text('#!/bin/sh\nprintf "%s|%s|%s" "${ARBITER_ACTIVE:-direct}" "$#" "$2"\n')
        args=['npm','install','two words']
        self.assertEqual(sp.check_output(args,env=self.env,text=True),'1|2|two words')
        self.env['ARBITER_BYPASS']='1'
        self.assertEqual(sp.check_output(args,env=self.env,text=True),'direct|2|two words')

    def test_cheap_pass_and_expiry(self):
        cmd='git --exec-path'
        self.assertIn('observe',self.cli('explain','--',*cmd.split()))
        first=self.event(cmd,'codex')
        self.assertTrue(first.endswith(cmd))
        sp.run(shlex.split(first),cwd=self.home,env=self.env,check=True,stdout=sp.PIPE)
        self.assertIn('pass',self.cli('explain','--',*cmd.split()))
        self.assertIsNone(self.event(cmd))
        self.assertIsNone(self.event(cmd,'codex'))
        self.assertEqual(self.cli('hook','rewrite',data=cmd),'')
        self.assertFalse((self.home/'run/arbiter.sock').exists())
        cache=self.home/'run/auto.tsv'
        fields=cache.read_text().split()
        self.assertNotIn('git',cache.read_text())
        fields[3]='1'
        cache.write_text('\t'.join(fields)+'\n')
        self.assertIn('observe',self.cli('explain','--',*cmd.split()))
        self.assertIsNotNone(self.event(cmd))

    def test_custom_job_learning(self):
        tool=self.home/'my-check'
        tool.write_text("""#!/usr/bin/env python3
import os, time
from pathlib import Path
if not Path('fast').exists():
    end=time.process_time()+.55
    while time.process_time()<end: pass
print(os.environ.get('ARBITER_ACTIVE','direct'))
""")
        tool.chmod(0o700)
        self.env['PATH']=str(self.home)+':'+self.env['PATH']
        args=['my-check','--repo','two words']
        def invoke():
            cmd=self.event(shlex.join(args),'codex')
            return sp.check_output(shlex.split(cmd),env=self.env,cwd=self.home,text=True).strip()
        self.assertEqual(invoke(),'direct')
        (self.home/'fast').touch()
        self.assertTrue(self.cli('explain','--',*args).startswith('manage'))
        self.assertTrue(self.cli('explain','--','my-check','other').startswith('observe'))
        sub=self.home/'elsewhere'
        sub.mkdir()
        self.assertTrue(sp.check_output([BIN,'explain','--',*args],cwd=sub,env=self.env,text=True).startswith('observe'))
        self.env['ARBITER_BYPASS']='1'
        self.assertIsNone(self.event(shlex.join(args)))
        self.assertEqual(self.cli('run','--auto','--',*args).strip(),'direct')
        del self.env['ARBITER_BYPASS']
        for _ in range(3):
            self.assertEqual(invoke(),'1')
        self.assertTrue(self.cli('explain','--',*args).startswith('pass'))
        self.assertIsNone(self.event(shlex.join(args)))

    def test_custom_shim_and_rss_promotion(self):
        tool=self.home/'memory-check'
        tool.write_text("""#!/usr/bin/env python3
import os
data=b'x'*(130*1024**2)
print(os.environ.get('ARBITER_ACTIVE','direct'))
""")
        tool.chmod(0o700)
        self.cli('shims','install','memory-check')
        self.cli('shims','install','../bad',ok=False)
        self.env['PATH']=f'{self.home}/run/shims:{self.home}:'+self.env['PATH']
        for expected in ['direct','1']:
            self.assertEqual(sp.check_output(['memory-check'],cwd=self.home,env=self.env,text=True).strip(),expected)
        self.assertTrue(self.cli('explain','--','memory-check').startswith('manage'))

    def test_lock_exceptions_and_failure(self):
        self.assertIn('manage',self.cli('explain','--','npm','install'))
        self.assertIn('manage',self.cli('explain','--','cargo','build'))
        self.assertIn('observe',self.cli('explain','--','npm','run','check'))
        self.assertIn('observe',self.cli('explain','--','cargo','fmt'))
        p=sp.run([BIN,'run','--auto','--','python3','-c','raise SystemExit(27)'],env=self.env)
        self.assertEqual(p.returncode,27)
        self.assertFalse((self.home/'run/auto.tsv').exists())

    def test_fixed_modes(self):
        self.cli('run','--policy=fixed:0','--','true',ok=False)
        for n in (2,3):
            ps=[sp.Popen([BIN,f'--policy=fixed:{n}','run','--','/bin/sleep','.65'],
                         env=self.env,stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL) for _ in range(4)]
            try:
                end=time.monotonic()+3
                while time.monotonic()<end:
                    view=self.cli('top','--once')
                    if view.count('running')+view.count('\nqueued')==4: break
                    time.sleep(.02)
                self.assertEqual(view.count('running'),n,view)
                self.assertEqual(view.count('\nqueued'),4-n,view)
            finally:
                for p in ps: p.wait(timeout=5)

    def test_daemon_with_closed_standard_descriptors(self):
        # Simulate a detached launcher. Its listener must survive the daemon
        # redirecting stdin, stdout and stderr to /dev/null.
        sp.run(['/bin/sh','-c','exec "$1" ping 0<&- 1>&- 2>&-', 'sh', BIN],
               env=self.env, cwd=self.home, check=True, timeout=5)
        self.assertIn('jobs run',self.cli('top','--once'))

    def test_busy_port(self):
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0)); sock.listen()
            port=sock.getsockname()[1]
            actual=self.cli('run',f'--port={port}','--','sh','-c','echo "$PORT"')
            self.assertNotEqual(int(actual),port)
            self.assertIn('1 busy ports avoided',self.cli('top','--once'))

    def test_terminal_restore(self):
        for key in [b'q',None]:
            master,slave=pty.openpty()
            original=termios.tcgetattr(slave)
            p=sp.Popen([BIN,'top'],env=self.env,stdin=slave,stdout=slave,stderr=slave)
            try:
                data=b''
                deadline=time.monotonic()+4
                while b'max RSS' not in data and time.monotonic()<deadline and select.select([master],[],[],3)[0]:
                    data+=os.read(master,8192)
                self.assertIn(b'RSS/PEAK',data)
                if key: os.write(master,key)
                else: p.send_signal(signal.SIGINT)
                self.assertEqual(p.wait(timeout=3),0)
                while select.select([master],[],[],.05)[0]: data+=os.read(master,8192)
                self.assertIn(b'\x1b[?25h\x1b[?1049l',data)
                self.assertNotIn(b'\x1b[2J',data)
                self.assertEqual(original,termios.tcgetattr(slave))
            finally:
                if p.poll() is None: p.kill(); p.wait()
                os.close(master); os.close(slave)

if __name__=='__main__': unittest.main(verbosity=2)
