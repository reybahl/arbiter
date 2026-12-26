import os
from pathlib import Path
import signal
import subprocess as sp
import tempfile
import sys
import time
import unittest

BIN = os.environ.get('TEST_ARBITER',str(Path(__file__).resolve().parents[1]/'arbiter'))

def until(predicate,timeout=5):
    end = time.monotonic()+timeout
    while time.monotonic()<end:
        if predicate():
            return
        time.sleep(.02)
    raise AssertionError('condition timed out')

class Integration(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir='/tmp')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = dict(os.environ, ARBITER_HOME=str(self.root),ARBITER_IDLE='1')
        self.env.pop('ARBITER_POLICY',None)
        self.env.pop('ARBITER_ACTIVE',None)
        self.env.pop('ARBITER_BYPASS',None)
    def cli(self,*args):
        return sp.check_output([BIN,*args],env=self.env,cwd=self.root,text=True,timeout=5)
    def launch(self,script,*opts):
        p = sp.Popen([BIN,'run','--class=light',*opts,'--','/bin/sh','-c',script],
                     cwd=self.root,env=self.env,stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
        def cleanup():
            if p.poll() is None:
                p.kill()
                p.wait(timeout=3)
        self.addCleanup(cleanup)
        return p
    def top(self):
        return self.cli('top','--once')
    def test_live_tree_delta(self):
        # The registered shell owns little memory. The separately spawned
        # Python child must be included in the live measurement.
        (self.root/'hold.py').write_text(
            "from pathlib import Path\nimport time\nx=bytearray(b'x' * (48*2**20))\n"
            "Path('ready').touch()\ntime.sleep(2)\n")
        p = self.launch(f'"{sys.executable}" hold.py & wait')
        until(lambda: (self.root/'ready').exists())
        time.sleep(.30)
        row = next(x.split() for x in self.top().splitlines() if x.startswith('running'))
        peak,rss,held = map(int,row[4:7])
        self.assertGreaterEqual(rss,45)
        self.assertLess(held,peak+64)
        self.assertGreaterEqual(held,64)
        self.assertEqual(p.wait(timeout=4),0)
    def test_kill_wrapper(self):
        p = self.launch('echo "$$ $PORT $TMPDIR $ARBITER_SOCKET" > first; exec sleep 30','--lock=db')
        until(lambda: (self.root/'first').exists())
        pid,port,tmp,sock = (self.root/'first').read_text().split()
        self.assertTrue(Path(tmp).is_dir())
        self.assertEqual(Path(sock).parent,Path(tmp))
        self.assertIn(port,self.top())
        q = self.launch('echo done > second','--lock=./db')
        until(lambda: 'queued' in self.top())
        p.kill()
        self.assertEqual(p.wait(timeout=3),-signal.SIGKILL)
        self.assertEqual(q.wait(timeout=3),0)
        until(lambda: not Path(tmp).exists())
        self.assertNotIn('running',self.top())
        def gone():
            try: os.kill(int(pid),0)
            except ProcessLookupError: return True
        until(gone)
    def test_kill_child(self):
        p = self.launch('echo $$ $TMPDIR > info; exec sleep 30')
        until(lambda: (self.root/'info').exists())
        pid,tmp = (self.root/'info').read_text().split()
        os.kill(int(pid),signal.SIGKILL)
        self.assertEqual(p.wait(timeout=3),137)
        until(lambda: not Path(tmp).exists())
    def test_coalesce_status(self):
        script = 'echo run >> log; sleep .45; exit 9'
        p = self.launch(script,'--coalesce=same')
        until(lambda: (self.root/'log').exists())
        q = self.launch(script,'--coalesce=same')
        until(lambda: 'joined' in self.top())
        self.assertEqual([p.wait(timeout=3),q.wait(timeout=3)],[9,9])
        self.assertEqual((self.root/'log').read_text(),'run\n')
    def test_cancel_queued_leader(self):
        p = self.launch('sleep 10','--lock=a')
        until(lambda:'running' in self.top())
        q = self.launch('exit 0','--lock=a','--coalesce=x')
        until(lambda:'queued' in self.top())
        f = self.launch('exit 0','--lock=a','--coalesce=x')
        until(lambda:'joined' in self.top())
        q.kill()
        self.assertEqual(f.wait(timeout=3),125)
        p.kill()
    def test_idle_relaunch(self):
        self.cli('run','--','/bin/sleep','.04')
        before = self.cli('profiles')
        self.assertRegex(before,r'^[0-9a-f]+\s+1\s+[1-9]')
        until(lambda:not (self.root/'arbiter.sock').exists())
        self.assertEqual(before,self.cli('profiles'))
    def test_shared_target_across_worktrees(self):
        fake = self.root/'cargo'
        fake.write_text('#!/bin/sh\nmkdir "$CARGO_TARGET_DIR" 2>/dev/null || true\n'
                        'mkdir "$CARGO_TARGET_DIR/owner" || exit 42\n'
                        'sleep .25\nrmdir "$CARGO_TARGET_DIR/owner"\n')
        fake.chmod(0o700)
        self.env['CARGO_TARGET_DIR'] = str(self.root/'shared')
        for worktree in ('a','b'):
            (self.root/worktree).mkdir()
        def build(tree):
            p = sp.Popen([BIN,'run','--class=light','--',str(fake),'build'],
                         cwd=self.root/tree,env=self.env,stdin=sp.DEVNULL,
                         stdout=sp.DEVNULL,stderr=sp.DEVNULL)
            self.addCleanup(p.wait,timeout=3)
            return p
        a = build('a')
        until(lambda:(self.root/'shared/owner').exists())
        b = build('b')
        until(lambda:'queued' in self.top())
        self.assertEqual((a.wait(timeout=3),b.wait(timeout=3)),(0,0))
    def test_tmp_cleanup_preserves_external_symlink_target(self):
        sentinel = self.root/'keep'
        sentinel.mkdir()
        (sentinel/'file').touch()
        tmp = self.cli('run','--','/bin/sh','-c',
                       'ln -s "$PWD/keep" "$TMPDIR/link"; echo "$TMPDIR"').strip()
        until(lambda:not Path(tmp).exists())
        self.assertTrue((sentinel/'file').exists())
    def test_large_profiles_not_truncated(self):
        rows = ''.join(f'{i:016x}\t1\t134217728\t1.000000\t1.000000\n' for i in range(1, 257))
        (self.root/'profiles.tsv').write_text(rows)
        out = self.cli('profiles')
        self.assertEqual(len(out.splitlines()), 256)
        self.assertGreater(len(out), 10000)
    def test_daemon_death_mid_run_preserves_exit_and_cleans_tmp(self):
        p = self.launch('echo "$TMPDIR" > dir; sleep .45; exit 7')
        until(lambda:(self.root/'dir').exists())
        tmp = (self.root/'dir').read_text().strip()
        self.assertTrue(Path(tmp).is_dir())
        pids = sp.check_output(['lsof','-t',str(self.root/'arbiter.sock')],text=True).split()
        for pid in pids:
            os.kill(int(pid),signal.SIGKILL)
        self.assertEqual(p.wait(timeout=4),7)
        self.assertFalse(Path(tmp).exists())
    def test_idle_boundary_connections_succeed(self):
        self.cli('ping')
        time.sleep(.92)
        for _ in range(15):
            self.cli('ping')
            time.sleep(.015)
if __name__ == '__main__':
    unittest.main(verbosity=2)
