"""Verify each trace and rebuild the comparison from raw logs. No jobs run."""
import csv
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from report import fmt, pair, quantile

CASES={'u6':'Uniform · 6','u8':'Uniform · 8','mix':'Mixed · 8'}
NAMES={'parallel':'Unscheduled','fixed2':'Fixed N=2','fixed3':'Fixed N=3','adaptive':'Adaptive v2'}
OLD=HERE.parent/'heavy'/'results'
GIB=1024**3

def read_log(folder):
    return [json.loads(line) for line in (folder/'runs.jsonl').read_text().splitlines()]

def check_trace(folder,r,page):
    with (folder/(r['tag']+'.csv')).open() as f:
        data=[{k:float(v) for k,v in row.items()} for row in csv.DictReader(f)]
    probes=[row['probe_ms'] for row in data if row['probe_ms']>0]
    assert len(probes)==r['probes'] and max(probes)==r['maxprobe']
    assert sum(p>=100 for p in probes)==r['stall100']
    assert sum(b['seconds']-a['seconds']>=.25 for a,b in zip(data,data[1:]))==r['gap250']
    assert abs(data[-1]['seconds']-r['wall'])<1 or r['stop']
    for q in [95,99]:
        assert abs(r[f'p{q}']-quantile(probes,q/100))<1e-6
    for k in ['swap','rss']: assert r[k]*GIB==max(row[k] for row in data)
    assert r['growth']==r['swap']-data[0]['swap']/GIB
    for k in ['pageouts','pageins','swapouts','swapins']:
        assert data[-1][k]-data[0][k]==r[k]
    assert r['pressure']==max(row['pressure'] for row in data)
    if r['stop']=='critical memory pressure': assert r['pressure']>=4
    r['swapMiB']=r['swapouts']*page/2**20
    r['critical']=int(r['pressure']>=4)

def check_jobs(r,fingerprints):
    good=[j for j in r['jobs'] if 'duration' in j]
    assert len(good)==r['completed']
    assert r['stop'] or len(good)==r['n']
    if r['mode'].startswith('fixed'): assert r['concurrency']<=int(r['mode'][-1])
    for j in good:
        assert j['rc']==0 and j['seed']==j['agent']+1
        assert j['duration']<=j['latency']+.002
        if r['case']=='mix':
            assert j['kind']==('light' if j['agent']>=4 else 'heavy')
            if j['kind']=='light':
                assert j['emit']==0 and j['port']>0 and j['retries'] in (0,1)
            else:
                assert j['emit']==690 and j['bytes']>0
            fingerprint=j['bytes']
        else:
            assert j['kind']=='heavy'
            fingerprint=j['zip_bytes']
        key=(r['case'],j['seed'])
        assert fingerprints.setdefault(key,fingerprint)==fingerprint
    if not r['stop']:
        r['occupancy']=sum(j['duration'] for j in good)/r['wall']
    for kind in ['light','heavy']:
        js=[j for j in good if j['kind']==kind]
        expected=4 if r['case']=='mix' else (r['n'] if kind=='heavy' else 0)
        if not expected or len(js)!=expected: continue
        for q in (50,99):
            r[f'{kind}{q}']=quantile([j['latency'] for j in js],q/100)
        if kind=='light':
            r['retries']=sum(j['retries'] for j in js)
            r['checkEnds']=max(j['latency'] for j in js)
            r['fastChecks']=sum(j['latency']<=1.5 for j in js)

def load(out,partial=False):
    plan=json.loads((out/'plan.json').read_text())
    meta=json.loads((out/'machine.json').read_text())
    fresh=read_log(out)
    assert len(set(r['tag'] for r in fresh))==len(fresh)
    for rep in range(1,meta['trials']+1):
        assert len({tuple(r['order']) for r in plan if r['case']=='mix' and r['rep']==rep})==1
    assert all(any(all(p[k]==r[k] for k in p) for p in plan) for r in fresh)
    for p in plan:
        if not partial and not any(p['tag']==r['tag'] for r in fresh):
            assert sum(bool(r['stop']) for r in fresh if (r['case'],r['mode'])==(p['case'],p['mode']))>=2
    fingerprints={}
    for r in fresh:
        check_trace(out,r,meta['page'])
        check_jobs(r,fingerprints)
    old=[r for r in read_log(OLD) if r['mode']=='parallel']
    assert len(old)==4 and all(r['stop'] for r in old)
    for r in old:
        r['case']=f"u{r['n']}"
        r['historical']=True
        check_trace(OLD,r,json.loads((OLD/'machine.json').read_text())['page'])
    return meta,old+fresh

def groups(runs):
    return {(c,m):[r for r in runs if r['case']==c and r['mode']==m]
            for c in CASES for m in NAMES}

def summarize(out,meta,runs):
    rows=groups(runs)
    lines=['# Delta-reservation benchmark','',
           f"{meta['model']} · {meta['cores']} cores · {meta['ram']//GIB} GiB · {meta['system']} · {meta['typescript']}",'',
           'Each entry is **median / p90 across trials** unless marked as a count. '
           'Job p50 and p99 include queue time from the common release. Foreground percentiles use the process-launch probe. '
           'Percentiles are computed within each batch first. A four-job p99 is close to the slowest job. '
           'With three trials per cell, all tail estimates are descriptive.', '',
           '**†** Historical uniform unscheduled baselines come from the [previous heavy run](../../heavy/results/SUMMARY.md). '
           'All four were cancelled at critical pressure. The current run did not repeat them. '
           'Timing and job statistics require completion. For resource and probe statistics, a star marks interrupted windows only, '
           'used when a cell has no completions. A dash means no measurement. See the per-trial log below for every cancellation.', '',
           '![Batch results](comparison.svg)','']
    machine={}
    def table(name,columns):
        lines.extend(['## '+name,'','| Storm | Policy | '+' | '.join(c[1] for c in columns)+' |',
                      '|:---|:---|'+'---:|'*len(columns)])
        for (c,m),g in rows.items():
            if not g: continue
            ok=[r for r in g if not r['stop']]
            key=c+'-'+m
            obj=machine.setdefault(key,{'attempts':len(g),'completions':len(ok),'aborts':len(g)-len(ok),
                                        'historical':bool(g[0].get('historical'))})
            fields=[]
            for k,_,digits in columns:
                if k=='finish': fields.append(f'{len(ok)}/{len(g)}'); continue
                if digits<0:
                    obj[k]=sum(r[k] for r in g)
                    fields.append(str(obj[k]))
                    continue
                eligible=ok if k in ('wall','occupancy','concurrency','cpu') else (ok or g)
                vals=[r[k] for r in eligible if k in r]
                obj[k]=pair(vals) if vals else None
                fields.append(fmt(obj[k],digits)+(' *' if not ok else '') if vals else '—')
            suffix=' †' if g[0].get('historical') else ''
            lines.append(f'| {CASES[c]} | {NAMES[m]}{suffix} | '+' | '.join(fields)+' |')
        lines.append('')
    table('Completion and job latency in seconds',[('finish','Done',0),('wall','Makespan',2),
          ('heavy50','Heavy p50',2),('heavy99','Heavy p99',2),('light50','Light p50',2),('light99','Light p99',2)])
    table('Foreground and coordination',[('p95','Probe p95 ms',2),('p99','Probe p99 ms',2),
          ('retries','Port retries',1),('stall100','≥100 ms count',-1),('gap250','≥250 ms gaps',-1),
          ('killed','Unexpected SIGKILL',-1),('critical','Critical batches',-1)])
    table('Memory and paging',[('rss','Peak RSS GiB',2),('swap','Peak swap GiB',2),('growth','Peak rise GiB',2),
          ('pageouts','Page-outs',0),('swapMiB','Swap-out MiB',1)])
    table('Concurrency and checks',[('occupancy','Avg workers',2),('concurrency','Max workers',0),
          ('cpu','Avg cores',2),('checkEnds','Last check s',2),('fastChecks','Checks ≤1.5 s',1)])
    lines.extend(['## Matched rounds against N=2','',
        'Each difference is adaptive v2 minus fixed N=2 in the same round. Negative values favor adaptive. '
        'The last column requires a shorter makespan and lower foreground p95 and p99 together.', '',
        '| Storm | Round | Wall Δ s | Probe p95 Δ ms | Probe p99 Δ ms | Check p99 Δ s | All three improved |',
        '|:---|---:|---:|---:|---:|---:|:---|'])
    for case in CASES:
        fixed={r['rep']:r for r in rows[case,'fixed2'] if not r['stop']}
        for r in rows[case,'adaptive']:
            if r['stop'] or r['rep'] not in fixed: continue
            f=fixed[r['rep']]
            ds=[r[k]-f[k] for k in ('wall','p95','p99')]
            change=f"{r['light99']-f['light99']:+.2f}" if case=='mix' else '—'
            lines.append(f"| {CASES[case]} | {r['rep']} | "+' | '.join(f'{d:+.2f}' for d in ds)+
                         f" | {change} | {'Yes' if max(ds)<0 else 'No'} |")
    lines.extend(['','## Workload calibration','',
        '| Command | Solo time s | Solo peak MiB | Scored runtime range s | Scored peak range MiB |',
        '|:---|---:|---:|---:|---:|'])
    for tag,mixed,kind,label in [('uniform',False,'heavy','zlib test'),('build',True,'heavy','TypeScript build'),
                                 ('check',True,'light','TypeScript check + HTTP')]:
        solo=json.loads((out/('train-'+tag+'.json')).read_text())
        check_trace(out,solo,meta['page'])
        j=solo['jobs'][0]
        measured=[job for r in runs if (r['case']=='mix')==mixed and not r.get('historical')
                  for job in r['jobs'] if job['kind']==kind and 'duration' in job]
        if not measured: continue
        times=[job['duration'] for job in measured]
        peaks=[job['maxrss']/2**20 for job in measured]
        lines.append(f"| {label} | {j['duration']:.2f} | {j['maxrss']/2**20:.0f} | "
                     f"{min(times):.2f}–{max(times):.2f} | {min(peaks):.0f}–{max(peaks):.0f} |")
    lines.extend(['','## Trial ledger','',
          '| Trial | Order | Outcome | Elapsed s | RSS GiB | Swap start → peak GiB | Page-outs | Probe p95 / p99 ms | Max probe ms | Retries |',
          '|:---|:---|:---|---:|---:|---:|---:|---:|---:|---:|'])
    for r in runs:
        prefix='../../heavy/results/' if r.get('historical') else ''
        tag=r['tag']
        order=''.join('H' if i<4 else 'L' for i in r['order']) if r['case']=='mix' else '—'
        status='Stopped' if r['stop'] else 'Complete'
        lines.append(f"| [{tag}]({prefix}{tag}.csv) | {order} | {status} | {r['wall']:.2f} | {r['rss']:.2f} | "
                     f"{r['swap0']:.2f} → {r['swap']:.2f} | {r['pageouts']} | {r['p95']:.2f} / {r['p99']:.2f} | "
                     f"{r['maxprobe']:.1f} | {r.get('retries','—')} |")
    lines.extend(['','## Interruptions',''])
    for r in runs:
        if r['stop']:
            lines.append(f"- {r['tag']} stopped after {r['wall']:.2f} s for {r['stop']}. "
                         f"{r['completed']}/{r['n']} commands finished. Peak rise was {r['growth']:.2f} GiB.")
    lines.extend(['','## Scope','',
          'Trial order H and L indicates heavy and light submissions. A stopped time measures time to intervention. '
          'Aggregate RSS is sampled. Page-outs and swap-outs are distinct system counters. Swap-out MiB is logical volume. '
          'Swap rise is measured against the start of each window. Swap may turn over even if the peak is flat. '
          'Available memory and prior evictions varied across trials. A watchdog kill is excluded from unexpected SIGKILL counts. '
          'Port retries apply only to the mixed storm. See the [methodology](../README.md) and [machine-readable results](stats.json).',''])
    (out/'SUMMARY.md').write_text('\n'.join(lines))
    (out/'stats.json').write_text(json.dumps(machine,indent=2))
    return rows

if __name__=='__main__':
    out=Path(sys.argv[1]) if len(sys.argv)>1 else HERE/'results'
    meta,runs=load(out,'--partial' in sys.argv)
    cells=summarize(out,meta,runs)
    if (HERE/'chart_delta.py').exists():
        from chart_delta import render
        render(out,cells,CASES,NAMES)
    print(f"Verified {len(runs)-4} fresh and four historical trials")
