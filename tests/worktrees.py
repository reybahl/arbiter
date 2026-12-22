"""Behavior across actual linked Git checkouts, without touching the user's repo."""
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile
import time
import unittest

BIN = os.environ.get('TEST_ARBITER', str(Path(__file__).resolve().parents[1]/'arbiter'))
COMMAND = ['python3', 'verify.py']


class Worktrees(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir='/tmp')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.main = self.root/'primary repo'
        self.run_dir = self.root/'runtime'
        self.env = dict(os.environ, HOME=tmp.name, ARBITER_HOME=str(self.run_dir),
                        ARBITER_IDLE='2', ARBITER_POLICY='fixed:3',
                        GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
        for key in ('GIT_DIR','GIT_WORK_TREE','GIT_COMMON_DIR','ARBITER_ACTIVE','ARBITER_AGENT',
                    'ARBITER_BYPASS','ARBITER_SOCKET','PORT','CARGO_TARGET_DIR'):
            self.env.pop(key,None)
        self.git('init','-q',str(self.main))
        self.git('-C',str(self.main),'-c','user.name=fixture','-c','user.email=fixture@example.org',
                 'commit','-qm','fixture','--allow-empty')
        self.a = self.link('first agent')
        self.b = self.link('second agent')

    def git(self,*args):
        sp.run(['git',*args],env=self.env,cwd=self.root,check=True,timeout=10)

    def link(self,name):
        path=self.root/name
        self.git('-C',str(self.main),'worktree','add','-q','--detach',str(path))
        return path

    def cli(self,cwd,*args,stdin=None):
        return sp.check_output([BIN,*args],cwd=cwd,env=self.env,input=stdin,
                               timeout=15,text=True).strip()

    def explain(self,cwd,*cmd):
        return self.cli(cwd,'explain','--',*(cmd or COMMAND)).split()[0]

    def run_auto(self,cwd):
        return self.cli(cwd,'run','--auto','--',*COMMAND)

    def launch(self,cwd,*args):
        p=sp.Popen([BIN,*args],cwd=cwd,env=self.env,stdout=sp.PIPE,
                   stderr=sp.PIPE,stdin=sp.DEVNULL,text=True)
        def cleanup():
            if p.poll() is None: p.kill()
            p.communicate(timeout=5)
        self.addCleanup(cleanup)
        return p

    def wait_for(self,test):
        end=time.monotonic()+5
        while time.monotonic()<end:
            if test(): return
            time.sleep(.02)
        self.fail('timed out waiting for fixture')

    def test_linked_promotion_and_boundaries(self):
        for d in (self.main,self.a,self.b):
            (d/'src').mkdir()
        (self.a/'src/verify.py').write_text(
            'import time\nend=time.process_time()+.55\nwhile time.process_time()<end: pass\n')
        (self.b/'src/verify.py').write_text('import os\nprint(os.environ["ARBITER_ACTIVE"])\n')
        self.assertEqual(self.explain(self.a/'src'),'observe')
        self.run_auto(self.a/'src')
        self.assertEqual(self.explain(self.main/'src'),'manage')
        self.assertEqual(self.explain(self.b/'src'),'manage')
        self.assertEqual(self.run_auto(self.b/'src'),'1')
        self.assertEqual(self.explain(self.b),'observe')
        self.assertEqual(self.explain(self.b/'src',*COMMAND,'--different'),'observe')
        clone=self.root/'separate'
        self.git('clone','-q','--local',str(self.main),str(clone))
        (clone/'src').mkdir()
        self.assertEqual(self.explain(clone/'src'),'observe')
        self.git('init','-q',str(self.b/'src'))
        self.assertEqual(self.explain(self.b/'src'),'observe')

    def test_cheap_hook_and_relative_gitfile(self):
        pointer=self.b/'.git'
        target=pointer.read_text().split(': ',1)[1].strip()
        pointer.write_text('gitdir: '+os.path.relpath(Path(target).resolve(),self.b.resolve())+'\n')
        for d in (self.a,self.b):
            (d/'branch only').mkdir()
        a,b=self.a/'branch only',self.b/'branch only'
        cmd=['git','--exec-path']
        self.cli(a,'run','--auto','--',*cmd)
        self.assertEqual(self.explain(b,*cmd),'pass')
        self.assertEqual(self.cli(b,'hook','rewrite',stdin='git --exec-path'),'')
        payload=json.dumps(dict(hook_event_name='PreToolUse',tool_name='Bash',
                                tool_input=dict(command='git --exec-path')))
        for agent in ('claude','codex'):
            self.assertEqual(self.cli(b,'hook',agent,stdin=payload),'')
        self.assertIn('run --auto',self.cli(self.main,'hook','codex',stdin=payload))
        link=self.root/'alias'
        link.symlink_to(b)
        self.assertEqual(self.explain(link,*cmd),'pass')

    def test_independent_leases_and_shared_estimates(self):
        # Identical command and coalesce key, but each tree has its own outputs.
        for d in (self.a,self.b):
            (d/'verify.py').write_text("""import os, time
from pathlib import Path
Path('lease').write_text(os.environ['TMPDIR']+' '+os.environ['PORT'])
time.sleep(1)
""")
        opts=['run','--coalesce=identical','--lock=build','--',*COMMAND]
        procs=[self.launch(d,*opts) for d in (self.a,self.b)]
        self.wait_for(lambda:all((d/'lease').exists() for d in (self.a,self.b)))
        leases=[(d/'lease').read_text().split() for d in (self.a,self.b)]
        self.assertNotEqual(leases[0][0],leases[1][0])
        self.assertNotEqual(leases[0][1],leases[1][1])
        view=self.cli(self.main,'top','--once')
        agents={s.split()[9] for s in view.splitlines() if s.startswith('running')}
        self.assertEqual(len(agents),2,view)
        for p in procs: self.assertEqual(p.wait(timeout=4),0)
        def trained():
            rows=self.cli(self.main,'profiles').splitlines()
            return len(rows)==1 and rows[0].split()[1]=='2'
        self.wait_for(trained)
        self.assertTrue(all(not Path(d).exists() for d,_ in leases))

    def test_eight_cold_starts_share_one_observation(self):
        trees=[self.main,self.a,self.b]+[self.link(f'tree-{i}') for i in range(5)]
        for d in trees:
            (d/'verify.py').write_text("""import os, time
from pathlib import Path
if 'ARBITER_ACTIVE' not in os.environ:
    end=time.process_time()+.55
    while time.process_time()<end: pass
print(Path.cwd().name,os.getenv('ARBITER_ACTIVE','observed'))
""")
        ps=[self.launch(d,'run','--auto','--',*COMMAND) for d in trees]
        outputs=[]
        for d,p in zip(trees,ps):
            out,err=p.communicate(timeout=15)
            self.assertEqual(p.returncode,0,err)
            self.assertTrue(out.startswith(d.name+' '),out)
            outputs.append(out.split()[-1])
        self.assertEqual(outputs.count('observed'),1,outputs)
        self.assertEqual(outputs.count('1'),7,outputs)

    def test_simultaneous_cheap_job_runs_in_both_trees(self):
        for d in (self.a,self.b):
            (d/'verify.py').write_text("""import os,time
from pathlib import Path
Path('started').touch()
time.sleep(.4)
print(os.getenv('ARBITER_ACTIVE','direct'))
""")
        a=self.launch(self.a,'run','--auto','--',*COMMAND)
        self.wait_for(lambda:(self.a/'started').exists())
        b=self.launch(self.b,'run','--auto','--',*COMMAND)
        for p in [a,b]:
            out,err=p.communicate(timeout=4)
            self.assertEqual(p.returncode,0,err)
            self.assertEqual(out.strip(),'direct')
        self.assertEqual(self.explain(self.main),'pass')
        self.assertFalse((self.run_dir/'arbiter.sock').exists())

    def test_bare_common_directory(self):
        bare=self.root/'repo.git'
        self.git('clone','--bare','-q',str(self.main),str(bare))
        for d in ['alpha','beta']:
            self.git('-C',str(bare),'worktree','add','-q','--detach',str(self.root/d))
        cmd=['git','--exec-path']
        self.cli(self.root/'alpha','run','--auto','--',*cmd)
        self.assertEqual(self.explain(self.root/'beta',*cmd),'pass')
        self.assertEqual(self.explain(self.main,*cmd),'observe')

    def test_malformed_metadata_falls_back_locally(self):
        for d in (self.a,self.b):
            (d/'.git').write_text('gitdir: missing-directory\n')
        self.cli(self.a,'run','--auto','--','git','--exec-path')
        out=self.cli(self.b,'explain','--','git','--exec-path')
        self.assertTrue(out.startswith('observe') and 'scope=directory' in out,out)


if __name__=='__main__':
    unittest.main(verbosity=2)
