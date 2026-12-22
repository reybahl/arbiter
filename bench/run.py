"""Run with make bench. Requires macOS, Python 3.10+, tsc and Apple clang."""
import argparse
import concurrent.futures as futures
import csv
import json
import os
from pathlib import Path
import platform
import random
import shutil
import subprocess as sp
import tempfile
import threading
import time
from workload import fixtures, tasks

HERE = Path(__file__).resolve().parent
ARB = str(HERE.parent/'arbiter')
MODES = ['parallel','fixed2','adaptive','preempt']
MIB = 2**20

def output(*args, **kw):
    return sp.check_output(args, text=True, **kw).strip()

def execute(n, mode, work, env, trace):
    scheduled = mode in ('adaptive','preempt')
    if scheduled:
        output(ARB, 'ping', env=env)
    cap = threading.Semaphore(2 if mode == 'fixed2' else n)
    barrier = threading.Barrier(n+1)
    def agent(i):
        jobs = []
        barrier.wait()
        for kind, weight, cmd in tasks(i):
            if scheduled:
                cmd = [ARB, 'run', '--class='+weight, '--agent='+str(i)] + (
                    ['--preempt'] if mode == 'preempt' and kind in ('cc','tsc') else []) + ['--'] + cmd
            tick = time.perf_counter()
            with cap:
                p = sp.run(cmd, cwd=work/str(i), env=env, stdin=sp.DEVNULL, capture_output=True,
                           timeout=120, text=True)
                if p.returncode:
                    raise RuntimeError((cmd,p.returncode,p.stdout,p.stderr))
            jobs.append(dict(agent=i,kind=kind,seconds=time.perf_counter()-tick,
                             retries=p.stdout.count('bind-retry')))
        return jobs
    with futures.ThreadPoolExecutor(n) as pool, trace.open('w+') as f:
        fs = [pool.submit(agent,i) for i in range(n)]
        with sp.Popen([HERE/'meter'], stdin=sp.PIPE, stdout=sp.PIPE, text=True) as meter:
            f.write(meter.stdout.readline())
            f.write(meter.stdout.readline())
            drain = threading.Thread(target=lambda: shutil.copyfileobj(meter.stdout,f))
            drain.start()
            start = time.perf_counter()
            barrier.wait()
            try:
                jobs = [job for task in fs for job in task.result()]
                wall = time.perf_counter()-start
            finally:
                meter.stdin.close()
                drain.join()
                meter.wait()
            assert meter.returncode == 0
        f.seek(0)
        rows = [{k: float(v) for k,v in row.items()} for row in csv.DictReader(f)]
    assert max(r['rss'] for r in rows) > 0 and len(rows)>3
    top = output(ARB,'top','--once',env=env) if scheduled else ''
    result = dict(mode=mode,n=n,wall=wall,jobs=jobs,trace=trace.name,
                  stops=int(top.split('stops ')[1].split()[0]) if top else 0,
                  retries=sum(j['retries'] for j in jobs),
                  rss=max(r['rss'] for r in rows)/MIB,
                  swap0=rows[0]['swap']/MIB,swap=max(r['swap'] for r in rows)/MIB,
                  pressure=max(r['pressure'] for r in rows),
                  **{k:int(rows[-1][k]-rows[0][k]) for k in ['pageins','pageouts','swapins','swapouts']})
    result['growth'] = result['swap']-result['swap0']
    print(n,mode,round(wall,3),'s',round(result['rss']),'MiB',len(rows),'samples',
          result['stops'],'stops',result['retries'],'retries',flush=True)
    return result

def overhead(env):
    def timed(cmd):
        start = time.perf_counter()
        sp.run(cmd,env=env,check=True,stdin=sp.DEVNULL,stdout=sp.DEVNULL)
        return 1000*(time.perf_counter()-start)
    direct = ['/usr/bin/true']
    wrapped = [ARB,'run','--',*direct]
    cold = timed(wrapped)
    pairs = []
    for i in range(101):
        order = [direct,wrapped] if i%2 else [wrapped,direct]
        pair = list(map(timed,order))
        pairs.append(pair if i%2 else pair[::-1])
    return dict(cold=cold,pairs=pairs,rpc_us=[float(output(ARB,'ping','500',env=env).split()[0])
                                            for _ in range(7)])

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--trials',type=int,default=7)
    ap.add_argument('--out',type=Path,default=HERE/time.strftime('results-%Y%m%d-%H%M%S'))
    args = ap.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    print(f"Saving trials to {out}",flush=True)
    meta = dict(machine=output('sysctl','-n','machdep.cpu.brand_string'),system=platform.platform(),
                cores=os.cpu_count(),ram=output('sysctl','-n','hw.memsize'),pagesize=os.sysconf('SC_PAGE_SIZE'),
                python=platform.python_version(),tsc=output('tsc','--version'),node=output('node','--version'),
                cc=output('cc','--version').splitlines()[0],trials=args.trials)
    (out/'machine.json').write_text(json.dumps(meta,indent=2))
    with tempfile.TemporaryDirectory(prefix='work-',dir=HERE) as w, tempfile.TemporaryDirectory(dir='/tmp') as rt:
        work = Path(w)
        fixtures(work,8)
        def environment(name):
            e = dict(os.environ,ARBITER_HOME=str(Path(rt)/name),ARBITER_IDLE='15',ARBITER_BYPASS='1')
            e.pop('PORT',None)
            return e
        (out/'overhead.json').write_text(json.dumps(overhead(environment('timing'))))
        warm = environment('warm')
        print('Training + warming all fixtures', flush=True)
        training = execute(8,'adaptive',work,warm,out/'training.csv')
        (out/'training.json').write_text(json.dumps(training))
        profiles = output(ARB,'profiles',env=warm)
        if len(profiles.splitlines()) != 24:
            raise RuntimeError(f'incomplete training: {profiles}')
        (out/'seed.tsv').write_text(profiles+'\n')
        rng = random.Random(441)
        with (out/'runs.jsonl').open('w') as log:
            for rep in range(1,args.trials+1):
                sizes = [6,8]
                rng.shuffle(sizes)
                for n in sizes:
                    modes = MODES.copy()
                    rng.shuffle(modes)
                    for mode in modes:
                        tag = f'{rep}-{n}-{mode}'
                        env = environment(tag)
                        home = Path(env['ARBITER_HOME'])
                        home.mkdir(mode=0o700)
                        shutil.copyfile(out/'seed.tsv',home/'profiles.tsv')
                        r = execute(n,mode,work,env,out/(tag+'.csv'))
                        print(json.dumps(dict(rep=rep,**r)),file=log,flush=True)
                        time.sleep(.35)
    sp.run(['python3',HERE/'cold.py',out],check=True)
    sp.run(['python3',HERE/'report.py',out],check=True)
if __name__ == '__main__':
    main()
