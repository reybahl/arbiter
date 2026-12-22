"""Bounded macOS memory-intensive benchmark. Run via make heavy."""
import argparse
import csv
import json
import os
from pathlib import Path
import platform
import random
import shutil
import subprocess as sp
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
BINARY = HERE.parents[1]/'arbiter'
WORK = [str(HERE/'roundtrip'),'232','4']
MODES = ['parallel','fixed2','adaptive','preempt']
GIB = 1024**3
PAGE = os.sysconf('SC_PAGE_SIZE')
sys.path.insert(0,str(HERE.parent))
from report import quantile

def command(*args,env=None):
    return sp.check_output(args,env=env,text=True,timeout=5).strip()

def snapshot():
    """Record benchmark-relevant VM state without session metadata."""
    return dict(swap=command('sysctl','-n','vm.swapusage'),
                pressure=int(command('sysctl','-n','kern.memorystatus_vm_pressure_level')))

def run(out,rt,n,mode,tag,rep,*,commands=None,order=None,extra_env=None,training=False):
    training = training or tag=='training'
    commands = commands or [('heavy',WORK)]*n
    if order is None: order=list(range(n))
    assert sorted(order)==list(range(n)) and len(commands)==n
    env = dict(os.environ,ARBITER_HOME=str(rt/tag),ARBITER_IDLE='10',ARBITER_BYPASS='1')
    env.update(extra_env or {})
    env.pop('PORT',None)
    home=rt/tag
    home.mkdir(mode=0o700)
    sched = mode in ('adaptive','preempt')
    if sched:
        if not training:
            shutil.copy(out/'seed.tsv',home/'profiles.tsv')
        command(BINARY,'ping',env=env)
    before=snapshot()
    if shutil.disk_usage('/private/var/vm').free<13*GIB or before['pressure']>=4:
        raise RuntimeError(f'unsafe to start {tag}: {before}')
    pending=list(order)
    tasks={}
    launches={}
    jobs=[]
    stop=''
    since=None
    trace=out/(tag+'.csv')
    print('Start',tag,before,flush=True)
    with sp.Popen([HERE.parent/'meter'],stdin=sp.PIPE,stdout=sp.PIPE,text=True) as meter,trace.open('w') as f:
        header=meter.stdout.readline()
        f.write(header)
        keys=header.strip().split(',')
        readings=[]
        def read():
            line=meter.stdout.readline()
            if not line: raise RuntimeError('meter exited')
            f.write(line)
            r=dict(zip(keys,map(float,line.split(','))))
            readings.append(r)
            return r
        first=read()
        start=time.monotonic()
        try:
            while pending or tasks:
                while pending and len(tasks)<{'fixed2':2,'fixed3':3}.get(mode,n):
                    i=pending.pop(0)
                    kind,cmd=commands[i]
                    if sched:
                        cmd=[BINARY,'run','--agent='+str(i),'--class='+kind]+(
                            ['--preempt'] if mode=='preempt' else [])+['--']+cmd
                    launches[i]=time.monotonic()
                    tasks[i]=sp.Popen(cmd,stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.PIPE,
                                      text=True,cwd=HERE,env=dict(env,SHARD_SEED=str(i+1)))
                row=read()
                t=time.monotonic()
                for i,p in list(tasks.items()):
                    if p.poll() is None: continue
                    raw,err=p.communicate()
                    del tasks[i]
                    j=dict(agent=i,rc=p.returncode,latency=t-start,error=err)
                    if p.returncode or not raw:
                        stop='unexpected worker exit'
                    else:
                        j.update(json.loads(raw))
                    jobs.append(j)
                if row['pressure']>=4:
                    if since is None: since=t
                    if t-since>.75: stop='critical memory pressure'
                else:
                    since=None
                if row['swap']-first['swap']>9*GIB: stop='swap growth >9 GiB'
                if row['probe_ms']>750: stop='probe >750 ms'
                if len(readings)%10==0 and shutil.disk_usage('/private/var/vm').free<10*GIB:
                    stop='disk reserve <10 GiB'
                if any(t-launches[i]>75 and commands[i][1]!=WORK for i in tasks):
                    stop='TypeScript timeout'
                if t-start>145: stop='batch timeout'
                if stop: break
            wall=time.monotonic()-start
        finally:
            for p in tasks.values():
                if p.poll() is None: p.kill()
            for i,p in tasks.items():
                raw,err=p.communicate(timeout=5)
                jobs.append(dict(agent=i,rc=p.returncode,guard=True,error=err))
            meter.stdin.close()
            f.write(meter.stdout.read())
            if meter.wait(): raise RuntimeError('meter failed')
    top=command(BINARY,'top','--once',env=env) if sched else ''
    if training and not stop:
        seed=command(BINARY,'profiles',env=env)
        assert len(seed.splitlines())==1
        (out/('seed.tsv' if tag=='training' else tag+'.tsv')).write_text(seed+'\n')
    with trace.open() as f:
        data=[{k:float(v) for k,v in row.items()} for row in csv.DictReader(f)]
    probes=[r['probe_ms'] for r in data if r['probe_ms']]
    gaps=[b['seconds']-a['seconds'] for a,b in zip(data,data[1:])]
    for j in jobs: j['kind']=commands[j['agent']][0]
    done=[j for j in jobs if j.get('duration')]
    overlap=sorted([(j['started'],1) for j in done]+[(j['started']+j['duration'],-1) for j in done])
    active=peak=0
    for t,inc in overlap:
        active+=inc
        peak=max(peak,active)
    summary=dict(order=order,tag=tag,rep=rep,n=n,mode=mode,wall=wall,stop=stop,before=before,after=snapshot(),
                 jobs=jobs,completed=len(done),never_started=pending,concurrency=peak,
                 stops=int(top.split('stops ')[1].split()[0]) if top else 0,
                 probes=len(probes),p95=quantile(probes,.95),p99=quantile(probes,.99),
                 stall100=sum(v>=100 for v in probes),gap250=sum(g>=.25 for g in gaps),
                 maxgap=max(gaps),maxprobe=max(probes),
                 killed=sum(j['rc'] in (-9,137) and not j.get('guard') for j in jobs),
                 rss=max(r['rss'] for r in data)/GIB,
                 swap0=data[0]['swap']/GIB,swap=max(r['swap'] for r in data)/GIB,
                 pressure=max(r['pressure'] for r in data),
                 **{k:int(data[-1][k]-data[0][k]) for k in ['pageins','pageouts','swapins','swapouts']})
    summary['growth']=summary['swap']-summary['swap0']
    summary['cpu']=sum(j['cpu_s'] for j in done)/wall
    print(tag, {k:round(summary[k],3) for k in ['wall','completed','concurrency','cpu','rss','growth',
          'pageouts','swapouts','p95','p99','stall100','stops','pressure']},stop,flush=True)
    return summary

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--out',type=Path,default=HERE/time.strftime('results-%Y%m%d-%H%M%S'))
    parser.add_argument('--trials',type=int,default=3)
    parser.add_argument('--resume',action='store_true')
    args=parser.parse_args()
    out=args.out.resolve()
    out.mkdir(exist_ok=args.resume)
    meta=dict(model=command('sysctl','-n','machdep.cpu.brand_string'),system=platform.platform(),
              cores=os.cpu_count(),ram=int(command('sysctl','-n','hw.memsize')),page=PAGE,
              trials=args.trials,command=['roundtrip',*WORK[1:]],start=snapshot())
    if args.resume:
        meta=json.loads((out/'machine.json').read_text())
        assert args.trials==meta['trials']
    else:
        (out/'machine.json').write_text(json.dumps(meta,indent=2))
    print(out,meta,flush=True)
    with tempfile.TemporaryDirectory(dir='/tmp') as root,(out/'runs.jsonl').open('a') as log:
        rt=Path(root)
        if args.resume:
            training=json.loads((out/'training.json').read_text())
        else:
            training=run(out,rt,1,'adaptive','training',0)
            (out/'training.json').write_text(json.dumps(training,indent=2))
        recorded=[json.loads(line) for line in (out/'runs.jsonl').read_text().splitlines()]
        if training['stop']: raise RuntimeError('training aborted')
        job=training['jobs'][0]
        if not 1.5*GIB<=job['maxrss']<=3*GIB or not 5<=job['duration']<=20:
            raise RuntimeError('calibration outside target')
        rng=random.Random(401)
        for rep in range(1,args.trials+1):
            sizes=[6,8]
            if rep%2==0: sizes.reverse()
            for n in sizes:
                modes=MODES.copy()
                rng.shuffle(modes)
                for mode in modes:
                    tag=f'{rep}-{n}-{mode}'
                    if any(x['tag']==tag for x in recorded): continue
                    if sum(bool(x['stop']) for x in recorded if (x['n'],x['mode'])==(n,mode))>=2:
                        print('Omitting after two guard stops',tag,flush=True)
                        continue
                    time.sleep(3)
                    r=run(out,rt,n,mode,tag,rep)
                    recorded.append(r)
                    print(json.dumps(r),file=log,flush=True)
                    if r['stop']=='critical memory pressure':
                        time.sleep(20)
                        if snapshot()['pressure']>=4: raise RuntimeError('pressure did not clear')
                    elif r['stop']: raise RuntimeError('guard tripped: '+r['stop'])
    print('Finished all trials',flush=True)
    if (HERE/'summarize.py').is_file():
        sp.run([sys.executable,HERE/'summarize.py',out],check=True)
if __name__=='__main__': main()
