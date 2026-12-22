"""Write a self-contained vector comparison from the same verified data as the tables."""
from html import escape
from report import pair

def render(out,groups,cases,names):
    ink='#152c40'
    muted='#4b6276'
    red='#af382a'
    teal='#006f62'
    colors=['#67788b','#405d9d','#8356a5',teal]
    doc=['<svg xmlns="http://www.w3.org/2000/svg" width="1440" height="894" viewBox="0 0 1440 894" role="img" aria-labelledby="title desc">',
         '<title id="title">Admission control on an 18 GiB Mac</title>',
         '<desc id="desc">Uniform zlib jobs and mixed TypeScript builds and checks. Bars show medians and thin extensions show p90 across trials. Historical cancellations have no makespan.</desc>',
         '<rect width="1440" height="894" rx="14" fill="#f9fafb"/>',
         '<g font-family="Helvetica Neue, Arial, sans-serif" style="font-variant-numeric:tabular-nums">']
    def rect(x,y,w,h,color,r=0):
        doc.append(f'<rect x="{x:.2f}" y="{y}" width="{w:.2f}" height="{h}" rx="{r}" fill="{color}"/>')
    def line(x,y,x2,y2,c='#d6dfe6',w=1):
        doc.append(f'<path d="M{x:.2f} {y} L{x2:.2f} {y2}" stroke="{c}" stroke-width="{w}"/>')
    def text(x,y,s,size=16,weight=400,c=ink,align='start'):
        doc.append(f'<text x="{x}" y="{y}" fill="{c}" text-anchor="{align}" font-size="{size}" font-weight="{weight}">{escape(str(s))}</text>')
    text(36,49,'Does accounting for live RSS improve scheduling?',31,700)
    text(36,80,'Apple M3 Pro   /   11 cores   /   18 GiB     •     Lower times and smaller memory footprints are better.',17,400,muted)
    rect(1085,40,43,11,teal,2)
    line(1128,45,1148,45,teal,2)
    line(1148,40,1148,51,teal,2)
    text(1160,51,'Median  /  p90 tick',16,500)
    text(1085,80,'Each metric has its own scale.',15,400,muted)
    cols=[('wall','Makespan · s'),('p99','Probe p99 · ms'),('growth','Swap rise · GiB'),
          ('rss','Peak RSS · GiB'),('light99','Check p99 · s')]
    starts=[277,504,731,958,1185]
    for x,(_,title) in zip(starts,cols): text(x,125,title,17,600)
    text(36,125,'Policy',17,600)
    text(217,125,'Done',16,600,ink,'middle')
    line(36,140,1404,140)
    def values(g,k):
        ok=[r for r in g if not r['stop']]
        if not ok and k=='wall': return []
        return [r[k] for r in (ok or g) if k in r]
    scales={k:max([.001]+[pair(values(g,k))[1] for g in groups.values() if values(g,k)]) for k,_ in cols}
    for group,(case,desc) in enumerate(zip(cases,[
            '6 UNIFORM JOBS    /    zlib regression tests',
            '8 UNIFORM JOBS    /    zlib regression tests',
            '8 MIXED JOBS    /    4 TypeScript builds + 4 checks with HTTP binds'])):
        y=167+group*206
        text(36,y,desc,15,650,muted)
        for i,(m,name) in enumerate(names.items()):
            g=groups[case,m]
            if not g: continue
            done=sum(not r['stop'] for r in g)
            c=colors[i] if done else red
            cy=y+31+i*39
            if m=='adaptive': rect(25,cy-16,1390,33,'#e7f3f0',5)
            text(36,cy+5,name+(' †' if g[0].get('historical') else ''),16,650,c)
            text(217,cy+5,f'{done}/{len(g)}',16,500,c,'middle')
            for x,(key,_) in zip(starts,cols):
                vs=values(g,key)
                if not vs:
                    if key=='wall': text(x,cy+5,'Stopped',16,600,red)
                    else: text(x+100,cy+5,'—',15,400,muted,'middle')
                    continue
                mid,tail=pair(vs)
                w=128*mid/scales[key]
                end=x+128*tail/scales[key]
                line(x,cy,x+128,cy,'#dce3e9',2)
                rect(x,cy-6,w,12,c,2)
                line(x+w,cy,end,cy,c,1.8)
                line(end,cy-5,end,cy+5,c,1.8)
                text(x+200,cy+5,f'{mid:.2f}',16,600,c if not done else ink,'end')
        line(36,y+176,1404,y+176)
    # The highlighted example is one historical run, distinct from the row medians.
    ex=next(r for r in groups['u6','parallel'] if r['tag']=='1-6-parallel')
    text(36,794,'†  Historical, cancelled at critical pressure.',16,650,red)
    text(381,794,f"First six-job cancellation recorded +{ex['growth']:.2f} GiB swap and a {ex['maxprobe']:.0f} ms probe spike.",16,500)
    text(36,826,'Red values cover interrupted windows. Other values use completed trials. Check latency includes queue time. Peak RSS sums sampled job processes.',15,400,muted)
    text(36,855,'Swap rise is relative to each start. The foreground probe launches /usr/bin/true. The mixed unscheduled batches were run separately from the historical tests.',15,400,muted)
    doc.append('</g></svg>')
    (out/'comparison.svg').write_text('\n'.join(doc))
