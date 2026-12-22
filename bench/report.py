"""Regenerate the tables and SVG from the saved trial log and raw traces."""
import csv
from html import escape
import json
from pathlib import Path
import sys

MODES = {'parallel':'Unscheduled','fixed2':'Fixed N=2','adaptive':'Adaptive','preempt':'Adaptive + STOP'}
COLORS = ['#51647c','#8663b8','#087f73','#be592c']

def quantile(values,q):
    xs = sorted(values)
    idx = (len(xs)-1)*q
    i = int(idx)
    return xs[i]+(idx-i)*(xs[min(i+1,len(xs)-1)]-xs[i])

def pair(xs):
    return [quantile(xs,q) for q in (.5,.9)]

def fmt(values, precision=2):
    return ' / '.join(f'{v:.{precision}f}' for v in values)

def chart(stats,meta,folder,runs):
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="620" viewBox="0 0 1280 620" role="img" aria-labelledby="title desc">',
           '<title id="title">Scheduling tradeoffs on a single Mac</title>',
           '<desc id="desc">Median makespan, peak resident memory, peak swap increase and foreground probe p95. Labels include absolute peak swap. Thin lines extend to trial p90.</desc>',
           '<rect width="1280" height="620" rx="14" fill="#fafbfc"/>',
           '<g font-family="Helvetica Neue, Arial, sans-serif" fill="#182c42" style="font-variant-numeric: tabular-nums">']
    def text(x,y,s,size=15,bold=400,color='#182c42',anchor='start'):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{bold}" text-anchor="{anchor}" fill="{color}">{escape(str(s))}</text>')
    def line(x,y,x2,y2,color='#dce3ea',w=1):
        svg.append(f'<path d="M{x:.2f} {y} L{x2:.2f} {y2}" stroke="{color}" stroke-width="{w}"/>')
    text(36,47,'What does scheduling buy on a laptop?',30,700)
    text(36,79,f"{meta['machine']}   /   {meta['cores']} cores   /   {int(meta['ram'])//2**30} GiB   /   {meta['trials']} trials per cell",16,400,'#52657a')
    text(1242,78,'Lower is better     •     Bar = median     •     End tick = trial p90',15,500,'#52657a','end')
    cols=[('wall','Makespan · s',2),('rss','Peak RSS · MiB',0),
          ('growth','Peak swap Δ · MiB',1),('probe95','Probe p95 · ms',2)]
    for idx,(_,label,_) in enumerate(cols):
        text(238+idx*259,125,label,17,650)
    line(36,141,1244,141)
    for block,n in enumerate([6,8]):
        y = 169+block*204
        text(36,y,f'{n} AGENTS',14,700,'#536c84')
        for i,(mode,name) in enumerate(MODES.items()):
            row = stats[n,mode]
            by = y+30+37*i
            text(36,by+5,name,16,600,COLORS[i])
            for idx,(key,label,prec) in enumerate(cols):
                x = 238+idx*259
                a,b = row[key]
                scale = max(.001,max(r[key][1] for r in stats.values()))
                w,u = 147*a/scale,147*b/scale
                if key=='growth' and all(r['growth']==0 for r in runs):
                    text(x,by+5,f"0 rise   /   {row['swap'][0]:,.0f} peak",15,500,'#53657a')
                    continue
                line(x,by,x+147,by,'#e6ebf0',2)
                svg.append(f'<rect x="{x}" y="{by-7}" width="{w:.2f}" height="14" rx="3" fill="{COLORS[i]}"/>')
                line(x+w,by,x+u,by,COLORS[i],2)
                line(x+u,by-5,x+u,by+5,COLORS[i],2)
                text(x+214,by+5,f'{a:,.{prec}f}',16,600,anchor='end')
        line(36,y+169,1244,y+169)
    note = ('No measured swap increase. Absolute swap includes other apps.' if all(r["growth"]==0 for r in runs)
            else 'Swap Δ is the increase above each trial’s starting usage. System counters include other apps.')
    text(36,574,note,15,500,'#52657a')
    text(36,598,'RSS sums sampled process trees. The foreground probe launches /usr/bin/true. STOP pauses eligible builds for about 150 ms.',14,400,'#52657a')
    svg.append('</g></svg>')
    (folder/'comparison.svg').write_text('\n'.join(svg))

def report(folder):
    meta = json.loads((folder/'machine.json').read_text())
    runs = [json.loads(x) for x in (folder/'runs.jsonl').read_text().splitlines()]
    assert len(runs)==8*meta['trials']
    for r in runs:
        with (folder/r['trace']).open() as f:
            samples = list(csv.DictReader(f))
        probes = [float(s['probe_ms']) for s in samples if float(s['probe_ms'])>0]
        assert len(r['jobs'])==3*r['n'] and len(probes)>0
        assert abs(float(samples[-1]['seconds'])-r['wall'])<.25
        for q in (50,95,99):
            r[f'probe{q}']=quantile(probes,q/100)
        for q in (50,99):
            r[f'job{q}']=quantile([j['seconds']*1000 for j in r['jobs']],q/100)
    stats={}
    for n in (6,8):
        for mode in MODES:
            group = [r for r in runs if (r['n'],r['mode'])==(n,mode)]
            assert sorted(r['rep'] for r in group)==list(range(1,meta['trials']+1))
            stats[n,mode]={k:pair([r[k] for r in group]) for k in group[0] if isinstance(group[0][k],(int,float))}
    chart(stats,meta,folder,runs)
    lines = ['# Local benchmark', '',
             f"{meta['machine']}, {meta['cores']} cores, {int(meta['ram'])//2**30} GiB, {meta['system']}. "
             f"{meta['trials']} trials per cell. Each entry gives **median / p90 across trials**. "
             "Job and probe percentiles are computed within each trial first. All percentiles use linear interpolation.",'',
             '![Workstation benchmark](comparison.svg)','']
    def table(title,columns):
        lines.extend(['## '+title,'','| Agents | Policy | '+' | '.join(c[1] for c in columns)+' |',
                      '|---:|:---|'+'---:|'*len(columns)])
        for (n,m),row in stats.items():
            lines.append(f'| {n} | {MODES[m]} | '+' | '.join(fmt(row[k],p) for k,_,p in columns)+' |')
        lines.append('')
    table('Completion and interaction',[('wall','Wall s',2),('job50','Job p50 ms',0),('job99','Job p99 ms',0),
          ('probe50','Probe p50 ms',2),('probe95','Probe p95 ms',2),('probe99','Probe p99 ms',2)])
    table('Memory and coordination',[('rss','Peak RSS MiB',0),('swap','Peak swap MiB',1),
          ('growth','Swap rise MiB',1),('retries','Bind retries',1),('stops','Pauses',1)])
    table(f"System counters in {meta['pagesize']//1024} KiB pages",[('pageins','Page-ins',0),('pageouts','Page-outs',0),
          ('swapins','Swap-ins',1),('swapouts','Swap-outs',1)])
    obs=json.loads((folder/'overhead.json').read_text())
    direct,wrapped=zip(*obs['pairs'])
    added=[b-a for a,b in obs['pairs']]
    lines.extend(['## Uncontended overhead','',
        f"Across {len(added)} alternating pairs of process launches, direct `/usr/bin/true` took {fmt(pair(direct))} ms, "
        f"wrapped took {fmt(pair(wrapped))} ms and **paired added time was {fmt(pair(added))} ms**. "
        f"One cold wrapped invocation including daemon startup took {obs['cold']:.2f} ms total. "
        f"Warm connect, ping and disconnect cost {fmt(pair(obs['rpc_us']))} µs per RPC across seven batches of 500.",'',
        '## Scope','',
        f"{sum(len(r['jobs']) for r in runs)} completed commands, {sum(r['stops'] for r in runs)} pauses, "
        f"{sum(r['swapouts'] for r in runs)} swap-out pages across measured windows. "
        f"Starting swap ranged from {min(r['swap0'] for r in runs):.1f} to {max(r['swap0'] for r in runs):.1f} MiB. "
        "Page and swap counters include unrelated activity. RSS sums the sampled workload descendants and can count shared pages more than once. "
        "See the [methodology](../../README.md) for limits and reproduction.",''])
    if (folder/'cold.json').exists():
        cold=json.loads((folder/'cold.json').read_text())
        lines.extend(['## Cold-start check','',
            f"A separate {len(cold)}-pair check used a fresh daemon directory for each pair and a 120 ms gap between pairs. "
            f"Direct launches took {fmt(pair([a for a,b in cold]))} ms, wrapped launches took {fmt(pair([b for a,b in cold]))} ms, "
            f"and paired added time was **{fmt(pair([b-a for a,b in cold]))} ms**. "
            "The cold test includes directory creation and daemon startup. Its cadence and machine state differ from the warm test.",''])
    (folder/'SUMMARY.md').write_text('\n'.join(lines))
    print('\n'.join(lines))
if __name__=='__main__':
    report(Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).parent/'results')
