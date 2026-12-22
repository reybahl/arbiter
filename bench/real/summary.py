"""Verify raw traces and rebuild the benchmark tables."""
import csv
import json
from pathlib import Path
import sys

from common import quantile, pair, fmt
HERE = Path(__file__).resolve().parent
MODES = ('unscheduled', 'fixed:2', 'adaptive')


def validate(out,r,meta):
    with (out/(r['tag']+'.csv')).open() as f:
        data=[{k:float(v) for k,v in row.items()} for row in csv.DictReader(f)]
    probes=[row['probe_ms'] for row in data if row['probe_ms']>0]
    assert len(probes)==r['probes'] and sum(p>=100 for p in probes)==r['stalls']
    for q in (95,99):
        assert abs(quantile(probes,q/100)-r[f'p{q}'])<1e-6
    for key in ('rss','swap'):
        assert max(d[key] for d in data)==r[key]*2**30
    assert r['growth']==r['swap']-data[0]['swap']/2**30
    assert r['pressure']==max(d['pressure'] for d in data)
    for key in ('pageins','pageouts','swapins','swapouts'):
        assert r[key]==data[-1][key]-data[0][key]
    r['rise']=r['growth']*1024
    r['swapout_mib']=r['swapouts']*meta['page']/2**20
    if r['stop']: return
    assert abs(r['wall']-data[-1]['seconds'])<1
    jobs=r['jobs']
    assert all(j['rc']==0 for j in jobs) and len(jobs)==2*r['n']
    assert sum(j.get('retry',0) for j in jobs)==r['retries']
    assert sum(j.get('redirected',0) for j in jobs)==r['redirected']
    for i in range(r['n']):
        assert sorted(j['kind'] for j in jobs if j['agent']==i)==sorted([['cargo','tsc','pytest'][i%3],'http'])
    for k,kinds in [('heavy',('cargo',)),('light',('tsc','pytest')),('http',('http',)),
                    ('tsc',('tsc',)),('pytest',('pytest',))]:
        xs=[j['latency'] for j in jobs if j['kind'] in kinds]
        for q in (50,99):
            r[k+str(q)]=quantile(xs,q/100)

def main(out,partial=False):
    meta=json.loads((out/'machine.json').read_text())
    runs=list(map(json.loads,(out/'runs.jsonl').read_text().splitlines()))
    assert len({r['tag'] for r in runs})==len(runs)
    validate(out,json.loads((out/'training.json').read_text()),meta)
    for r in runs: validate(out,r,meta)
    if not partial:
        for rep,n,mode in meta['plan']:
            assert any((r['rep'],r['n'],r['policy'])==(rep,n,mode) for r in runs) or sum(
                bool(r['stop']) for r in runs if (r['n'],r['policy'])==(n,mode))>=2
    groups={}
    for n in (6,8):
        for m in MODES:
            rows=[r for r in runs if (r['n'],r['policy'])==(n,m)]
            ok=[r for r in rows if not r['stop']]
            g=dict(done=len(ok),attempts=len(rows),aborts=len(rows)-len(ok),
                   maxrise=max([0]+[r['rise'] for r in rows]),retry_total=sum(r['retries'] for r in rows),
                   redirects=sum(r['redirected'] for r in rows),stall_count=sum(r['stalls'] for r in rows))
            if ok:
                for key,val in ok[0].items():
                    if type(val) in (float,int): g[key]=pair([r[key] for r in ok])
            groups[n,m]=g
    (out/'stats.json').write_text(json.dumps({f'{n}-{m}':g for (n,m),g in groups.items()},indent=2)+'\n')
    lines=['# Real repository benchmark','',f"{meta['model']} · {meta['cores']} cores · {meta['ram']//2**30} GiB · {meta['system']}",'',
           f"{len(runs)} scored batches, {sum(len(r['jobs']) for r in runs)} observed commands and "
           f"{sum(r['probes'] for r in runs):,} foreground probes. Values give **median / p90** across completed trials. "
           "Job and probe percentiles are computed inside each trial first. Linear interpolation is used throughout. "
           "With two or three builds per batch and three trials per cell, p99 approximates the slowest job and the estimates are descriptive.",'']
    # Illustrations belong only to the recorded run that ships with them.
    if (out/'comparison.svg').is_file():
        lines.extend(['![Check latency, foreground launch time, peak memory and batch duration by policy](comparison.svg)', ''])
    def table(title,fields):
        lines.extend(['## '+title,'','| Workspaces | Policy | '+' | '.join(label for _,label,_ in fields)+' |',
                      '|---:|:---|'+'---:|'*len(fields)])
        for (n,mode),g in groups.items():
            cells=[]
            for k,_,digits in fields:
                if k=='done': cells.append(f"{g['done']}/{g['attempts']}")
                elif digits<0: cells.append(str(g[k]))
                else: cells.append(fmt(g[k],digits) if k in g else '—')
            lines.append(f'| {n} | {mode} | '+' | '.join(cells)+' |')
        lines.append('')
    table('Batch and job latency in seconds',[('wall','Makespan',2),('heavy50','Heavy p50',2),('heavy99','Heavy p99',2),
          ('light50','Light p50',2),('light99','Light p99',2),('http99','HTTP p99',2)])
    table('Light checks in seconds',[('tsc50','tsc p50',2),('tsc99','tsc p99',2),('pytest50','pytest p50',2),('pytest99','pytest p99',2)])
    table('Memory and responsiveness',[('rss','Peak RSS GiB',2),('rise','Swap rise MiB',1),('pageouts','Page-outs',0),
          ('swapout_mib','Swap-out MiB',1),('p95','Probe p95 ms',2),('p99','Probe p99 ms',2)])
    table('Completion and collisions',[('done','Done',-1),('aborts','Aborts',-1),('retries','Retries / batch',1),
          ('retry_total','Total retries',-1),('redirects','Total redirects',-1),('stall_count','Probes ≥100 ms',-1)])
    lines.extend(['## Trial ledger','',
          '| Trace | Status | Elapsed s | Peak RSS GiB | Swap rise MiB | Light p50 s | Probe p99 ms | Retries |',
          '|:---|:---|---:|---:|---:|---:|---:|---:|'])
    for r in runs:
        lines.append(f"| [{r['tag']}]({r['tag']}.csv) | {r['stop'] or 'Done'} | {r['wall']:.2f} | {r['rss']:.2f} | "
                     f"{r['rise']:.1f} | {r.get('light50',float('nan')):.2f} | {r['p99']:.2f} | {r['retries']} |")
    lines.extend(['','Heavy means a Cargo build. Light combines tsc and pytest. HTTP is a separate simultaneous wave. '
                  'All job latencies start at their wave release. Probes time launching /usr/bin/true. '
                  'Swap and paging are host-wide. See the [method](../README.md), [trial records](runs.jsonl), '
                  '[machine details](machine.json) and [aggregate data](stats.json).',''])
    (out/'SUMMARY.md').write_text('\n'.join(lines))
    print(f"Verified {len(runs)} trials in {out}")

if __name__=='__main__':
    main(Path(sys.argv[1]) if len(sys.argv)>1 else HERE/'results','--partial' in sys.argv)
