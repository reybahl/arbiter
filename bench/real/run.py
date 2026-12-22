"""Pinned upstream repositories, isolated clean builds, no timed downloads."""
import argparse
from contextlib import ExitStack
import csv
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import select
import shutil
import signal
import subprocess as sp
import sys
import tarfile
import tempfile
import time

HERE = Path(__file__).resolve().parent
from common import snapshot, command, GIB, PAGE, BINARY, quantile

SOURCES = {
    'cargo': ('https://static.crates.io/crates/regex/regex-1.13.2.crate',
              '9807af0e638c12e753aa1b4e601791bf2a8f71274023c8bbeec12fc149950857'),
    'tsc': ('https://codeload.github.com/colinhacks/zod/tar.gz/refs/tags/v3.23.8',
            'ecd3ac7eb5bac88202b1146c308c8bbd48e63fc64d6d7f14b5577dde5da02c48'),
    'pytest': ('https://files.pythonhosted.org/packages/source/p/packaging/packaging-24.2.tar.gz',
               'c228a6dc5e932d346bc5739379109d49e8853dd8223571c7c5b55260edc0b97f')
}
COMMANDS = {
    'cargo':['cargo','build','--locked','--offline','-j','3'],
    'tsc':['tsc','--noEmit','--strict','--target','es2020','--module','commonjs','--skipLibCheck','src/index.ts'],
    'pytest':['pytest','-o','addopts=','-q','tests/test_licenses.py','tests/test_utils.py'],
    'http':[sys.executable,str(HERE/'http_check.py')]
}
TASKS = ['cargo','tsc','pytest','cargo','tsc','pytest','cargo','tsc']

def prepare(base,env):
    roots={}
    for kind,(url,digest) in SOURCES.items():
        f=base/(kind+'.tgz')
        sp.run(['curl','-fsSL','--retry','2',url,'-o',f],check=True)
        if hashlib.sha256(f.read_bytes()).hexdigest()!=digest:
            raise ValueError(f'{kind} archive digest mismatch')
        folder=base/kind
        with tarfile.open(f) as archive:
            archive.extractall(folder,filter='data')
        roots[kind],=folder.iterdir()
    sp.run(['cargo','fetch','--locked','--target',command('rustc','-vV').split('host: ')[1].splitlines()[0]],
           cwd=roots['cargo'],check=True,env=env)
    return [shutil.copytree(roots[k],base/str(i)) for i,k in enumerate(TASKS)]

def batch(out,rt,dirs,env,n,policy,tag):
    runhome=rt/tag
    runhome.mkdir(mode=0o700)
    managed=policy!='unscheduled'
    env=dict(env,ARBITER_HOME=str(runhome),ARBITER_IDLE='10')
    if managed:
        if tag!='training':
            shutil.copy(out/'seed.tsv',runhome/'profiles.tsv')
        command(BINARY,'ping',env=env)
    for i,d in enumerate(dirs[:n]):
        if TASKS[i]=='cargo' and (d/'target').exists():
            shutil.rmtree(d/'target')
    before=snapshot()
    if shutil.disk_usage('/private/var/vm').free<13*GIB or before['pressure']>=4:
        raise RuntimeError('preflight: low disk or critical pressure')
    print('starting',tag,flush=True)
    jobs=[]
    stop=''
    since=None
    trace=out/(tag+'.csv')
    tasks={}
    with ExitStack() as outputs, trace.open('w') as f, sp.Popen(
            [HERE.parent/'meter'],stdin=sp.PIPE,stdout=sp.PIPE,bufsize=0) as meter:
        buffered=b''
        def line():
            nonlocal buffered
            deadline=time.monotonic()+1
            while b'\n' not in buffered:
                if not select.select([meter.stdout],[],[],max(0,deadline-time.monotonic()))[0]:
                    raise RuntimeError('meter stalled')
                chunk=os.read(meter.stdout.fileno(),4096)
                if not chunk: raise RuntimeError('meter stopped')
                buffered+=chunk
            raw,buffered=buffered.split(b'\n',1)
            text=raw.decode()+'\n'
            f.write(text)
            return text
        ticks=0
        try:
            keys=line().strip().split(',')
            def read():
                return dict(zip(keys,map(float,line().split(','))))
            first=read()
            start=time.monotonic()
            for wave in [TASKS[:n],['http']*n]:
                release=time.monotonic()
                for i,kind in enumerate(wave):
                    cmd=COMMANDS[kind]
                    weight={'cargo':'heavy','tsc':'medium'}.get(kind,'light')
                    if managed:
                        cmd=[BINARY,'run','--policy='+policy,'--agent='+str(i),'--class='+weight]+(
                             ['--port=3000'] if kind=='http' else [])+['--']+cmd
                    output=outputs.enter_context(tempfile.TemporaryFile(mode='w+t'))
                    p=sp.Popen(cmd,cwd=dirs[i],env=env,stdin=sp.DEVNULL,stdout=output,
                               stderr=sp.STDOUT,start_new_session=True)
                    tasks[i]=(p,kind,output)
                while tasks:
                    row=read()
                    ticks+=1
                    now=time.monotonic()
                    for i,(p,kind,output) in list(tasks.items()):
                        if p.poll() is None: continue
                        output.seek(0)
                        raw=output.read()
                        del tasks[i]
                        j=dict(agent=i,kind=kind,latency=now-release,rc=p.returncode)
                        jobs.append(j)
                        if p.returncode:
                            print(raw[:1200],flush=True)
                            stop='worker failure'
                        elif kind=='http':
                            j.update(json.loads(raw))
                        elif kind=='pytest' and '54 passed' not in raw:
                            stop='pytest count mismatch'
                        elif kind=='cargo' and not (dirs[i]/'target/debug/libregex.rlib').exists():
                            stop='missing build output'
                    if row['pressure']>=4:
                        if since is None: since=now
                        if now-since>.75: stop='critical memory pressure'
                    else: since=None
                    if row['swap']-first['swap']>9*GIB: stop='swap growth >9 GiB'
                    if row['probe_ms']>750: stop='probe >750 ms'
                    if ticks%10==0 and shutil.disk_usage('/private/var/vm').free<10*GIB:
                        stop='disk reserve <10 GiB'
                    if now-release>75 or now-start>145: stop='timeout'
                    if stop: break
                if stop: break
            wall=time.monotonic()-start
        finally:
            for p,_,_ in tasks.values():
                if p.poll() is None:
                    if managed: p.kill()  # EOF causes daemon to kill the job group
                    else: os.killpg(p.pid,signal.SIGKILL)
            for p,_,_ in tasks.values(): p.wait(timeout=5)
            meter.stdin.close()
            meter.stdin=None
            try:
                tail,_=meter.communicate(timeout=2)
            except sp.TimeoutExpired:
                meter.kill()
                tail,_=meter.communicate(timeout=2)
            f.write((buffered+tail).decode())
            if meter.returncode and sys.exc_info()[0] is None: raise RuntimeError('meter failed')
    if tag=='training' and not stop:
        seed=command(BINARY,'profiles',env=env)
        assert len(seed.splitlines())==2*n
        (out/'seed.tsv').write_text(seed+'\n')
    with trace.open() as f:
        data=[{k:float(v) for k,v in r.items()} for r in csv.DictReader(f)]
    probes=[r['probe_ms'] for r in data if r['probe_ms']>0]
    summary=dict(tag=tag,n=n,policy=policy,wall=wall,jobs=jobs,stop=stop,before=before,after=snapshot(),
        rss=max(r['rss'] for r in data)/GIB,swap0=first['swap']/GIB,swap=max(r['swap'] for r in data)/GIB,
        pressure=max(r['pressure'] for r in data),p95=quantile(probes,.95),p99=quantile(probes,.99),
        probes=len(probes),stalls=sum(p>=100 for p in probes),retries=sum(j.get('retry',0) for j in jobs),
        redirected=sum(j.get('redirected',0) for j in jobs),
        **{k:int(data[-1][k]-first[k]) for k in ('pageins','pageouts','swapins','swapouts')})
    summary['growth']=summary['swap']-summary['swap0']
    print(tag,{k:round(summary[k],3) for k in ('wall','rss','growth','p95','p99','retries','redirected')},stop,flush=True)
    return summary

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--out',type=Path,default=HERE/time.strftime('results-%Y%m%d-%H%M%S'))
    args=parser.parse_args()
    out=args.out.resolve()
    out.mkdir(exist_ok=False)
    env=dict(os.environ,CARGO_INCREMENTAL='0',CARGO_PROFILE_DEV_DEBUG='0',
             PYTHONPATH='src',PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',PYTHONDONTWRITEBYTECODE='1')
    for key in ('PORT','ARBITER_ACTIVE','ARBITER_BYPASS','ARBITER_POLICY','CARGO_TARGET_DIR','RUSTC_WRAPPER'):
        env.pop(key,None)
    meta=dict(model=command('sysctl','-n','machdep.cpu.brand_string'),cores=os.cpu_count(),
              ram=int(command('sysctl','-n','hw.memsize')),system=platform.platform(),page=PAGE,
              versions={k:command(k,'--version') for k in ['cargo','rustc','node','tsc','pytest']},
              python=platform.python_version(),sources=SOURCES,start=snapshot())
    rng=random.Random(8201)
    plan=[(rep,n,policy) for rep in range(1,4) for n in rng.sample([6,8],2)
          for policy in rng.sample(['unscheduled','fixed:2','adaptive'],3)]
    (out/'machine.json').write_text(json.dumps(dict(meta,plan=plan),indent=2))
    print(out,flush=True)
    with tempfile.TemporaryDirectory(dir='/tmp') as tmp, (out/'runs.jsonl').open('w') as log:
        rt=Path(tmp)
        dirs=prepare(rt,env)
        train=batch(out,rt,dirs,env,8,'fixed:2','training')
        (out/'training.json').write_text(json.dumps(train,indent=2))
        if train['stop']: raise RuntimeError(train['stop'])
        stopped={}
        for rep,n,policy in plan:
            if stopped.get((n,policy),0)>=2: continue
            time.sleep(3)
            r=batch(out,rt,dirs,env,n,policy,f"{rep}-{n}-{policy.replace(':','')}")
            print(json.dumps(dict(rep=rep,**r)),file=log,flush=True)
            if r['stop']=='critical memory pressure':
                stopped[n,policy]=stopped.get((n,policy),0)+1
                time.sleep(20)
                if snapshot()['pressure']>=4: raise RuntimeError('pressure did not clear')
            elif r['stop']: raise RuntimeError(r['stop'])
    if (HERE/'summary.py').exists():
        sp.run([sys.executable,HERE/'summary.py',out],check=True)
if __name__=='__main__': main()
