"""Validate raw measurements and regenerate the heavy benchmark report."""
import csv
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from report import quantile, pair, fmt
from chart import render

MODES = {'parallel':'Unscheduled','fixed2':'Fixed N=2','adaptive':'Adaptive','preempt':'Adaptive + STOP'}
GIB=1024**3

def validate(out,meta,runs):
    fingerprints={}
    for r in runs:
        with (out/(r['tag']+'.csv')).open() as f:
            data=[{k:float(v) for k,v in row.items()} for row in csv.DictReader(f)]
        probes=[s['probe_ms'] for s in data if s['probe_ms']>0]
        assert len(probes)==r['probes']
        assert r['stall100']==sum(t>=100 for t in probes)
        assert r['gap250']==sum(b['seconds']-a['seconds']>=.25 for a,b in zip(data,data[1:]))
        assert max(probes)==r['maxprobe']
        assert r['swap0']==data[0]['swap']/GIB
        assert r['pressure']==max(d['pressure'] for d in data)
        assert r['killed']==sum(j['rc'] in (-9,137) and not j.get('guard') for j in r['jobs'])
        if r['stop']=='critical memory pressure':
            assert r['pressure']>=4
        for q in (95,99):
            assert abs(quantile(probes,q/100)-r['p'+str(q)])<1e-6
        for k in ('pageins','pageouts','swapins','swapouts'):
            assert data[-1][k]-data[0][k]==r[k]
        for k in ('rss','swap'):
            assert max(d[k] for d in data)==r[k]*GIB
        assert r['growth']==r['swap']-r['swap0']
        assert abs(data[-1]['seconds']-r['wall'])<1 or r['stop']
        assert all(a['seconds']<=b['seconds'] for a,b in zip(data,data[1:]))
        r['outMiB']=r['swapouts']*meta['page']/2**20
        r['pageMiB']=r['pageouts']*meta['page']/2**20
        if r['stop']: continue
        assert r['completed']==len(r['jobs'])==r['n']
        assert sorted(j['seed'] for j in r['jobs'])==list(range(1,r['n']+1))
        for j in r['jobs']:
            assert j['rc']==0
            assert fingerprints.setdefault(j['seed'],j['zip_bytes'])==j['zip_bytes']
        if r['mode']=='fixed2': assert r['concurrency']<=2
        r['occupancy']=sum(j['duration'] for j in r['jobs'])/r['wall']
        r['run50']=quantile([j['duration'] for j in r['jobs']],.5)
        r['job50']=quantile([j['latency'] for j in r['jobs']],.5)
        r['job99']=quantile([j['latency'] for j in r['jobs']],.99)
        r['workerRSS']=quantile([j['maxrss']/GIB for j in r['jobs']],.5)
        r['critical']=sum(b['seconds']-a['seconds'] for a,b in zip(data,data[1:]) if a['pressure']>=4)

def report(out):
    meta=json.loads((out/'machine.json').read_text())
    runs=[json.loads(s) for s in (out/'runs.jsonl').read_text().splitlines()]
    train=json.loads((out/'training.json').read_text())
    validate(out,meta,[train,*runs])
    assert len({r['tag'] for r in runs})==len(runs)
    render(out,meta,runs,MODES)
    stats={}
    lines=['# Heavy workload measurements','',
           f"{meta['model']}, {meta['cores']} cores, {meta['ram']/GIB:.0f} GiB, {meta['system']}. "
           f"{len(runs)} measured batches. An isolated three-thread worker ran for {train['jobs'][0]['duration']:.2f} s "
           f"and peaked at {train['jobs'][0]['maxrss']/GIB:.3f} GiB. "
           "The separate training run is excluded from scored results.",'',
           "Entries give **median / p90 across completed batches** unless marked as counts. "
           "Within-batch job and foreground percentiles are computed first. Quantiles use linear interpolation. "
           "Three trials give limited tail precision.",'']
    lines.extend(['![Heavy batch results](comparison.svg)',''])
    groups={}
    for n in (6,8):
        for mode in MODES:
            g=[r for r in runs if (r['n'],r['mode'])==(n,mode)]
            if not g: continue
            groups[n,mode]=g
            ok=[r for r in g if not r['stop']]
            if ok:
                stats[n,mode]={k:pair([r[k] for r in ok]) for k,v in ok[0].items() if isinstance(v,(int,float))}
    def table(title,columns):
        lines.extend(['## '+title,'','| Agents | Policy | '+' | '.join(c[1] for c in columns)+' |',
                      '|---:|:---|'+'---:|'*len(columns)])
        for (n,m),row in stats.items():
            lines.append(f'| {n} | {MODES[m]} | '+' | '.join(fmt(row[k],p) for k,_,p in columns)+' |')
        lines.append('')
    table('Time and responsiveness',[('wall','Makespan s',2),('p95','Probe p95 ms',2),('p99','Probe p99 ms',2),
           ('job50','Job p50 s',2),('job99','Job p99 s',2)])
    table('Memory and paging',[('rss','Peak RSS GiB',2),('swap','Peak swap GiB',2),('growth','Peak rise GiB',2),
          ('outMiB','Swap-out MiB',1),('pageMiB','Page-out MiB',1)])
    table('Host VM counters in pages',[('pageins','Page-ins',0),('pageouts','Page-outs',0),
          ('swapins','Swap-ins',0),('swapouts','Swap-outs',0)])
    table('Worker behavior',[('run50','Worker p50 s',2),('workerRSS','Peak per worker p50 GiB',2),
          ('concurrency','Max overlap',0),('occupancy','Avg workers',2),('cpu','Avg cores',2),('maxprobe','Longest probe ms',1)])
    if any(r['stop'] for r in runs):
        lines.extend(['## Interrupted windows only','',
              'Median / p90 through cancellation and cleanup. Elapsed time is time to the guard decision. '
              'These samples are excluded from all completed-batch tables.','',
              '| Agents | Policy | Windows | Elapsed s | Peak swap GiB | Rise GiB | Swap-out MiB | Page-outs | p95 ms | p99 ms |',
              '|---:|:---|---:|---:|---:|---:|---:|---:|---:|---:|'])
        for (n,m),g in groups.items():
            stopped=[r for r in g if r['stop']]
            if not stopped: continue
            vals=[fmt(pair([r[k] for r in stopped]),prec) for k,prec in
                  [('wall',2),('swap',2),('growth',2),('outMiB',1),('pageouts',0),('p95',2),('p99',2)]]
            lines.append(f'| {n} | {MODES[m]} | {len(stopped)} | '+' | '.join(vals)+' |')
        lines.append('')
    lines.extend(['## Events across all trials','',
         '| Agents | Policy | Finished batches | Probes ≥100 ms | Gaps ≥250 ms | Unexpected SIGKILL | STOPs | Guard trips |',
         '|---:|:---|---:|---:|---:|---:|---:|---:|'])
    for (n,m),g in groups.items():
        bad=sum(bool(r['stop']) for r in g)
        lines.append(f'| {n} | {MODES[m]} | {len(g)-bad}/{len(g)} | '+
                     ' | '.join(str(sum(r[k] for r in g)) for k in ['stall100','gap250','killed','stops'])+f' | {bad} |')
    lines.extend(['','## Individual trials in execution order','',
                  '| Run | Wall s | Peak RSS GiB | Swap start → peak GiB | Swap-out MiB | Page-outs | p95 / p99 ms | Overlap | STOPs |',
                  '|:---|---:|---:|---:|---:|---:|---:|---:|---:|'])
    for r in runs:
        tag=r['tag']
        wall=f"{r['wall']:.2f}" if not r['stop'] else f"Stopped at {r['wall']:.2f}"
        overlap=r['concurrency'] if not r['stop'] else '—'
        lines.append(f"| [{tag}]({tag}.csv) | {wall} | {r['rss']:.2f} | {r['swap0']:.2f} → {r['swap']:.2f} | "
                     f"{r['outMiB']:.1f} | {r['pageouts']} | {r['p95']:.2f} / {r['p99']:.2f} | {overlap} | {r['stops']} |")
    if any(r['stop'] for r in runs):
        lines.extend(['','### Watchdog interventions',''])
        for r in runs:
            if r['stop']:
                lines.append(f"- **{r['tag']}** stopped for {r['stop']}. {r['completed']} of {r['n']} commands finished. "
                             f"The guard cancelled {sum(bool(j.get('guard')) for j in r['jobs'])}. "
                             f"The longest foreground probe took {r['maxprobe']:.1f} ms.")
    jobs=[j for r in runs for j in r['jobs'] if 'duration' in j]
    lines.extend(['','## Measurement checks','',
           f"{len(jobs)} verified round trips across {sum(r['probes'] for r in runs):,} probes. "
           f"Observed worker RSS ranged from {min(j['maxrss'] for j in jobs)/GIB:.2f} to {max(j['maxrss'] for j in jobs)/GIB:.2f} GiB. "
           f"Actual worker durations ranged from {min(j['duration'] for j in jobs):.2f} to {max(j['duration'] for j in jobs):.2f} s. "
           f"{sum(j['duration']>20 for j in jobs)} exceeded 20 s. "
           f"{sum(j['maxrss']<1.5*GIB for j in jobs)} peaked below 1.5 GiB under contention.",'',
           f"Each VM page is {meta['page']//1024} KiB. Swap-out MiB is the reported page count times page size, "
           "a logical volume that can differ from physical SSD writes. Peak rise is relative to each batch start. "
           "Peak RSS sums sampled workload processes. Job latency includes queueing. Average workers and cores are total worker duration and CPU time respectively divided by makespan. "
           "An unexpected SIGKILL would be a possible OOM event. No process signal by itself establishes the cause. "
           "See the [methodology](../README.md) for guard thresholds and limitations.",''])
    lines.extend(['## Coverage','',
        f"Planned {meta['trials']} attempts per policy and size. The guard stops further attempts in a cell after two interventions. "
        f"Initial swap in the measured windows ranged from {min(r['swap0'] for r in runs):.2f} to {max(r['swap0'] for r in runs):.2f} GiB. "
        "A completed run with zero peak increase can still record swap-out activity if other pages were released.",''])
    (out/'SUMMARY.md').write_text('\n'.join(lines))
    (out/'stats.json').write_text(json.dumps({f'{n}-{m}':v for (n,m),v in stats.items()},indent=2))
    return stats

if __name__=='__main__':
    out=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).parent/'results'
    stats=report(out)
    print('Checked',len(stats),'cells with completions. Report saved in',out)
