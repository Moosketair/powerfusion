"""Repeatable synthetic and actual-observation benchmark (standard library)."""
import argparse,csv,json,math,random,statistics,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'custom_components'/'powerfusion'))
from estimator import Estimator
MODES=('derivative','fixed','multiscale','adaptive','regime')

def synthetic(name,seed):
    rng=random.Random(seed)
    t=0.; e=rng.random(); out=[]
    for i in range(721):
        if name=='stable_low': s,pf=250.,.63
        elif name=='resistive_steps': s,pf=(800.,.65) if i%120<60 else (3200.,.92)
        elif name=='inverter': s,pf=600+450*math.sin(i/23),.72+.16*math.sin(i/23+.4)
        elif name=='hidden_pf': s,pf=900.,(.55 if i%120<60 else .90)
        elif name=='mixed':
            s=700+200*math.sin(i/12)+(2200 if i%170<40 else 0)+(600 if i%47<6 else 0)
            pf=.68+.12*math.sin(i/12)+(0.16 if i%170<40 else 0)
        elif name=='outages': s,pf=500+1800*(i%160<35),.78
        elif name=='brief_steps': s,pf=(350+1800*(i%23<3),.65+.25*(i%23<3))
        elif name=='reactive': s,pf=450+260*math.sin(i/15),.53+.22*math.cos(i/17)
        else: raise ValueError(name)
        if i:
            # Random transition time within the interval; fixed seed.
            mix=rng.random()
            e+=(truth*mix+s*pf*(1-mix))*dt/3600
        truth=s*pf
        if name!='outages' or i%110 not in range(40,52):
            out.append((t,math.floor(e),round(s),truth))
        dt=5+rng.uniform(-.35,.35);t+=dt
    return out

def evaluate(rows, mode, quantum_wh=1.):
    est=Estimator(mode,quantum_wh);errors=[]; actual=estimated=0.;prev=None;blocks=[]
    start=None;last_segment=None
    for t,e,s,truth,*segment in rows:
        if segment!=last_segment:
            est.reset()
            prev=start=None
            last_segment=segment
        result=est.add(t,e,s)
        if prev is not None:
            pt,pe,pr=prev
            dt=t-pt
            if 0<dt<=30 and e>=pe and pr is not None and result is not None:
                # Sample-and-hold on the row timeline (pair midpoints in a
                # replay), not a reconstruction of actual HA publication times.
                if start is None: start=(pt,pe);estimated=0.
                estimated+=pr.watts*dt/3600
                if t-start[0]>=300:
                    actual=e-start[1]
                    blocks.append((actual,estimated));start=(t,e);estimated=0.
            else: start=None
        prev=t,e,result
        if result is not None and truth is not None and t>=300:
            errors.append(abs(result.watts-truth))
    total=sum(x for x,y in blocks)
    return {'mae_w':round(statistics.mean(errors),1) if errors else None,
            'p95_w':round(sorted(errors)[math.ceil(.95*len(errors))-1],1) if errors else None,
            'block_error_pct':round(100*sum(abs(x-y) for x,y in blocks)/total,2) if total>0 else None,
            'blocks':len(blocks)}

def main():
    p=argparse.ArgumentParser(
        description=__doc__,
        epilog='Replay block error uses pair midpoints, not actual Home Assistant publication times.',
    )
    p.add_argument('--csv',type=Path);p.add_argument('--diagnostics',type=Path);p.add_argument('--seed',type=int,default=701);args=p.parse_args()
    quantum=1.
    if args.diagnostics:
        data=json.loads(args.diagnostics.read_text())
        if 'data' in data: data=data['data']
        quantum=float(data.get('quantum_wh',1.))
        v2=data.get('format')=='powerfusion-observations-v2'
        if v2 and any(type(r.get('segment')) is not int or r['segment']<0 for r in data['samples']):
            p.error('v2 diagnostics require a non-negative integer segment for each sample')
        rows=[(float(r['timestamp']),float(r['east_wh']),float(r['sinsts_va']),None,r['segment'] if v2 else None)
              for r in data['samples']]
        if len(rows)<2: p.error('not enough matched reports')
        datasets=[('real',rows)]
    elif args.csv:
        with args.csv.open(newline='') as f: rows=[(float(r['timestamp']),float(r['east_wh']),float(r['sinsts_va']),None) for r in csv.DictReader(f)]
        datasets=[('real',rows)]
    else:
        datasets=[(name,synthetic(name,args.seed)) for name in ('stable_low','resistive_steps','inverter','hidden_pf','mixed','outages','brief_steps','reactive')]
    writer=csv.writer(sys.stdout);writer.writerow(['scenario','mode','mae_w','p95_w','block_error_pct','blocks'])
    for name,rows in datasets:
        for mode in MODES:
            r=evaluate(rows,mode,quantum);writer.writerow([name,mode,*r.values()])
if __name__=='__main__':main()
