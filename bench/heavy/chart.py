"""One point per measured batch, with distinct symbols for interrupted work."""
from html import escape
import statistics

def render(out,meta,runs,modes):
    ink='#112c40'
    muted='#536879'
    teal='#007668'
    red='#b63427'
    colors=['#496080','#7354a5',teal,'#be6300']
    doc=['<svg xmlns="http://www.w3.org/2000/svg" width="1340" height="680" viewBox="0 0 1340 680" role="img" aria-labelledby="title desc">',
         '<title id="title">Heavy test workload under macOS memory pressure</title>',
         '<desc id="desc">Each point represents a batch. Red crosses show the observed windows for cancelled batches, whose times are not makespans.</desc>',
         '<rect width="1340" height="680" rx="12" fill="#fafbfc"/>',
         '<g font-family="Helvetica Neue, Helvetica, Arial, sans-serif" style="font-variant-numeric:tabular-nums">']
    def label(x,y,s,size=15,w=400,color=ink,anchor='start'):
        doc.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{w}" text-anchor="{anchor}">{escape(str(s))}</text>')
    def line(x,y,x2,y2,c='#dae2e8',w=1):
        doc.append(f'<path d="M{x:.1f} {y:.1f}L{x2:.1f} {y2:.1f}" stroke="{c}" stroke-width="{w}"/>')
    def point(x,y,c,stop):
        if stop:
            line(x-3,y-3,x+3,y+3,red,2)
            line(x-3,y+3,x+3,y-3,red,2)
        else:
            doc.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.7" fill="{c}" stroke="white" stroke-width=".6"/>')
    label(36,49,'Heavy jobs under memory pressure',31,700)
    label(36,80,f"{meta['model']}   /   {meta['cores']} cores   /   {meta['ram']//2**30} GiB    •    Three-thread zlib tests",17,400,muted)
    point(913,45,teal,False)
    label(928,50,'Completed batch',15,500)
    point(1100,45,red,True)
    label(1114,50,'Stopped by watchdog',15,500,red)
    label(1304,80,'Each mark is one trial. Lower is better.',15,400,muted,'end')
    cols=[('wall','Finish time · s'),('growth','Peak swap rise · GiB'),('p95','Probe p95 · ms'),('p99','Probe p99 · ms')]
    label(35,129,'Policy',16,600)
    label(230,129,'Done',16,600,anchor='middle')
    for col,(k,title) in enumerate(cols):
        label(298+col*257,129,title,16,600)
    line(35,146,1304,146)
    for g,n in enumerate((6,8)):
        y=171+g*213
        label(35,y,f'{n} AGENTS',14,700,muted)
        for i,(mode,name) in enumerate(modes.items()):
            row=[r for r in runs if r['n']==n and r['mode']==mode]
            if not row: continue
            complete=[r for r in row if not r['stop']]
            cy=y+30+40*i
            color=colors[i]
            label(35,cy+5,name,16,600,color)
            label(230,cy+5,f'{len(complete)}/{len(row)}',15,600,ink if len(complete)==len(row) else red,'middle')
            for col,(k,title) in enumerate(cols):
                x=298+col*257
                maxval=max(.01,max(r[k] for r in runs))
                line(x,cy,x+145,cy,'#d4dee5',1.3)
                line(x,cy-4,x,cy+4)
                for a,r in enumerate(row):
                    dy=(a-(len(row)-1)/2)*8
                    point(x+145*r[k]/maxval,cy+dy,color,r['stop'])
                if complete:
                    value=f"{statistics.median(r[k] for r in complete):.2f}"
                elif k=='wall':
                    value='DNF'
                else:
                    value=f"{statistics.median(r[k] for r in row):.2f}*"
                label(x+220,cy+5,value,16,600,ink if complete else red,'end')
        line(35,y+177,1304,y+177)
    label(35,601,'Numbers are medians of completed batches. DNF means no batch finished. An asterisk marks the median of interrupted windows.',15,500)
    label(35,627,'Red crosses in the first column show time to cancellation. Swap rise is relative to each start and includes other apps.',15,400,muted)
    label(35,653,'The foreground probe launches /usr/bin/true. STOP enables optional preemption when multiple jobs overlap and pressure is high.',15,400,muted)
    doc.append('</g></svg>')
    (out/'comparison.svg').write_text('\n'.join(doc))
