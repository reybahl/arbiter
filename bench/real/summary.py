"""Verify the raw traces, then rebuild both the GitHub chart and detailed tables."""
import csv
from html import escape
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from report import quantile, pair, fmt

MODES=['unscheduled','fixed:2','adaptive']
NAMES=['Unscheduled','fixed:2','adaptive']
COLORS=['#b3c3d8','#b6a1ff','#56e5bb']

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

def chart(out,meta,groups):
    paper='#101922'; ink='#f1f5fa'; muted='#adbdce'; rule='#293946'
    doc=['<svg xmlns="http://www.w3.org/2000/svg" width="1300" height="692" viewBox="0 0 1300 692" role="img" aria-labelledby="title desc">',
         '<title id="title">Mixed repository workload on one Mac</title>',
         '<desc id="desc">Two sizes of real Rust, TypeScript, Python and HTTP workloads. Bars show median makespan, light job latency and peak workload RSS. The table also shows maximum swap growth, port retries and batch completions.</desc>',
         f'<rect width="1300" height="692" rx="18" fill="{paper}"/>',
         '<g font-family="Helvetica Neue, Helvetica, Arial, sans-serif" style="font-variant-numeric: tabular-nums">']
    def text(x,y,s,size=18,c=ink,w=500,align='start'):
        doc.append(f'<text x="{x}" y="{y}" font-weight="{w}" fill="{c}" font-size="{size}" text-anchor="{align}">{escape(str(s))}</text>')
    def rect(x,y,w,h,c,r=0):
        doc.append(f'<rect x="{x}" y="{y}" width="{w:.2f}" height="{h}" rx="{r}" fill="{c}"/>')
    def line(x,y,x2,y2,c=rule,width=1):
        doc.append(f'<path d="M{x:.1f} {y} L{x2:.1f} {y2}" stroke="{c}" stroke-width="{width}"/>')
    for i,h in enumerate([13,21,30]): rect(37+i*10,63-h,6,h,COLORS[2],2)
    text(82,61,'arbiter',34,ink,700)
    text(229,60,'Mixed builds on one Mac',30,muted,500)
    text(1260,57,f"{meta['model']}    /    {meta['cores']} cores    /    {meta['ram']//2**30} GiB",19,muted,500,'end')
    text(38,101,'Rust regex     ·     Zod type-checks     ·     PyPA packaging tests     ·     Loopback HTTP',19,muted)
    line(38,125,1260,125)
    columns=[('wall',230,'Batch · s'),('light50',459,'Light p50 · s'),('rss',688,'RSS · GiB')]
    text(38,163,'Policy',17,muted,600)
    for k,x,label in columns: text(x,163,label,17,muted,600)
    text(995,163,'Swap +MiB',17,muted,600,'end')
    text(1130,163,'Retries',17,muted,600,'end')
    text(1260,163,'Done',17,muted,600,'end')
    scales={k:max([.001]+[g[k][1] for g in groups.values() if k in g]) for k,_,_ in columns}
    for block,n in enumerate([6,8]):
        y=202+block*202
        text(38,y,f'{n} WORKSPACES',16,'#8da5b9',700)
        line(205,y-6,1260,y-6)
        for i,m in enumerate(MODES):
            g=groups[n,m]
            cy=y+40+48*i
            c=COLORS[i]
            if i==2: rect(22,cy-21,1256,42,'#142e30',7)
            text(39,cy+6,NAMES[i],20,c,650)
            for k,x,_ in columns:
                if k not in g:
                    text(x,cy+6,'—',18,muted)
                    continue
                val,p90=g[k]
                mid=126*val/scales[k]
                end=x+126*p90/scales[k]
                rect(x,cy-6,126,12,'#263745',3)
                rect(x,cy-6,mid,12,c,3)
                line(x+mid,cy,end,cy,c,2)
                line(end,cy-6,end,cy+6,c,2)
                text(x+197,cy+6,f'{val:.2f}',19,ink,600,'end')
            text(995,cy+6,f"{g['maxrise']:.0f}",19,ink,600,'end')
            text(1130,cy+6,g['retry_total'],19,c if g['retry_total']==0 else ink,600,'end')
            text(1260,cy+6,f"{g['done']}/{g['attempts']}",19,ink,600,'end')
    line(38,583,1260,583)
    rect(39,610,44,11,COLORS[2],2)
    line(83,615,106,615,COLORS[2],2)
    line(106,609,106,621,COLORS[2],2)
    text(125,621,'Median and p90 across completed trials. Lower is better for all metrics except batches done.',18,ink)
    text(38,657,'Light jobs include queue time. RSS is sampled peak. Swap shows the largest rise. Retries count server bind failures across trials.',16,muted)
    doc.append('</g></svg>')
    (out/'comparison.svg').write_text('\n'.join(doc)+'\n')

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
    chart(out,meta,groups)
    (out/'stats.json').write_text(json.dumps({f'{n}-{m}':g for (n,m),g in groups.items()},indent=2)+'\n')
    lines=['# Real repository benchmark','',f"{meta['model']} · {meta['cores']} cores · {meta['ram']//2**30} GiB · {meta['system']}",'',
           f"{len(runs)} scored batches, {sum(len(r['jobs']) for r in runs)} observed commands and "
           f"{sum(r['probes'] for r in runs):,} foreground probes. Values give **median / p90** across completed trials. "
           "Job and probe percentiles are computed inside each trial first. Linear interpolation is used throughout. "
           "With two or three builds per batch and three trials per cell, p99 approximates the slowest job and the estimates are descriptive.",'',
           '![Mixed builds](comparison.svg)','']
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
