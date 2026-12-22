"""Matched-order uniform and mixed trials with the original heavy watchdog."""
from pathlib import Path
import argparse
import json
import os
import platform
import random
import shutil
import subprocess
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent))
from heavy.run import WORK,run,command,snapshot,GIB,PAGE

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--out',type=Path,default=ROOT/time.strftime('results-%Y%m%d-%H%M%S'))
    ap.add_argument('--resume',action='store_true')
    args=ap.parse_args()
    out=args.out.resolve()
    out.mkdir(exist_ok=args.resume)
    tsroot=Path(shutil.which('tsc')).resolve().parents[1]
    env={'TYPESCRIPT_ROOT':str(tsroot)}
    node=[shutil.which('node'),'--max-old-space-size=2450',str(ROOT/'build.cjs')]
    heavy=('heavy',WORK)
    build=('heavy',node+['690','build'])
    check=('light',node+['22','check'])
    cases={'u6':[heavy]*6,'u8':[heavy]*8,'mix':[build]*4+[check]*4}
    meta=dict(model=command('sysctl','-n','machdep.cpu.brand_string'),system=platform.platform(),
              cores=os.cpu_count(),ram=int(command('sysctl','-n','hw.memsize')),page=PAGE,
              node=command('node','-v'),typescript=command('tsc','-v'),trials=3,start=snapshot())
    if not args.resume:
        (out/'machine.json').write_text(json.dumps(meta,indent=2))
    rng=random.Random(212)
    arrivals=random.Random(662)
    plan=[]
    for rep in range(1,4):
        order=arrivals.sample(range(8),8)
        for case in rng.sample(list(cases),3):
            modes=['fixed2','fixed3','adaptive']
            if case=='mix': modes.append('parallel')
            rng.shuffle(modes)
            for mode in modes:
                plan.append(dict(case=case,mode=mode,rep=rep,tag=f'{rep}-{case}-{mode}',
                                 order=order if case=='mix' else list(range(len(cases[case])))))
    if not args.resume:
        (out/'plan.json').write_text(json.dumps(plan,indent=2))
    else:
        assert json.loads((out/'plan.json').read_text())==plan
    with tempfile.TemporaryDirectory(dir='/tmp') as tmp,(out/'runs.jsonl').open('a') as log:
        rt=Path(tmp)
        if not args.resume:
            profiles=[]
            for name,job in [('uniform',heavy),('build',build),('check',check)]:
                tag='train-'+name
                r=run(out,rt,1,'adaptive',tag,0,commands=[job],extra_env=env,training=True)
                (out/(tag+'.json')).write_text(json.dumps(r,indent=2))
                if r['stop']: raise RuntimeError(r['stop'])
                profiles.append((out/(tag+'.tsv')).read_text())
            (out/'seed.tsv').write_text(''.join(profiles))
        records=list(map(json.loads,(out/'runs.jsonl').read_text().splitlines()))
        for p in plan:
            if any(r['tag']==p['tag'] for r in records): continue
            if sum(bool(r['stop']) for r in records if (r['case'],r['mode'])==(p['case'],p['mode']))>=2:
                print('Omitting after two interventions',p['tag'],flush=True)
                continue
            time.sleep(3)
            tasks=cases[p['case']]
            r=run(out,rt,len(tasks),p['mode'],p['tag'],p['rep'],
                  commands=tasks,order=p['order'],extra_env=env)
            r['case']=p['case']
            records.append(r)
            print(json.dumps(r),file=log,flush=True)
            if r['stop']=='critical memory pressure':
                time.sleep(20)
                if snapshot()['pressure']>=4: raise RuntimeError('pressure did not clear')
            elif r['stop']: raise RuntimeError(r['stop'])
    if (ROOT/'report_delta.py').exists():
        subprocess.run([sys.executable,ROOT/'report_delta.py',out],check=True)
if __name__=='__main__': main()
