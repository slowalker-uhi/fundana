
import json, urllib.request, pathlib, csv, io
BASE='http://127.0.0.1:8091/api/v1'
def get(path, timeout=40):
    with urllib.request.urlopen(BASE+path, timeout=timeout) as r:
        return r.status, r.headers.get('Content-Type'), r.read()
def jd(path):
    st,ct,b=get(path); o=json.loads(b); return st, o.get('data') if isinstance(o,dict) else o
out={}
st,d=jd('/healthz'); out['healthz']={'status':st,'data':d}
st,d=jd('/publications/current')
out['publication_current']={'status':st,'keys':list((d or {}).keys())}
if isinstance(d,dict):
    out['publication_current'].update({k:d.get(k) for k in ['generation','publication_id','run_id','nav_as_of','metric_as_of','coverage_pct','committed_at']})
st,d=jd('/rankings?board=bond_stable&limit=3')
rows = d if isinstance(d, list) else ((d or {}).get('rows') or [])
out['rankings']={'status':st,'count':len(rows),'type':type(d).__name__,'keys':list(d.keys())[:14] if isinstance(d,dict) else None}
if rows:
    x=rows[0]
    out['rankings']['first']={k:x.get(k) for k in ['fcode','name','sharpe','sortino','calmar','annual_1y','mdd_1y','fee_pct_1y']}
    out['rankings']['first']['ratio']=x.get('ratio')
    out['rankings']['first']['flat']={k:v for k,v in x.items() if k.startswith('ratio_')}
st,ct,b=get('/rankings?board=bond_stable&fmt=csv')
rdr=list(csv.reader(io.StringIO(b.decode('utf-8-sig'))))
out['csv']={'status':st,'content_type':ct,'rows':len(rdr)-1,'columns':len(rdr[0]),'header_head':rdr[0][:8]}
st,d=jd('/funds/472007?with=snapshot')
cmp=(d or {}).get('publication_metric_compare') or {}
out['fund_snapshot']={'status':st,'state':cmp.get('state'),'periods':len(cmp.get('periods') or []),'provenance':sorted({(p or {}).get('provenance') for p in (cmp.get('periods') or [])})}
st,d=jd('/funds/472007')
per=(d or {}).get('periods') or (d or {}).get('metrics') or []
out['fund_detail']={'status':st,'keys':list((d or {}).keys())[:14]}
st,d=jd('/health/daily')
b_=(d or {}).get('business') or {}
out['health_daily']={'status':st,'status':(d or {}).get('status'),'status_effective':(d or {}).get('status_effective'),'technical':((d or {}).get('technical') or {}).get('status'),'business':b_.get('status'),'blocked_consecutive':b_.get('consecutive_blocked_windows'),'reasons':b_.get('reasons'),'calendar':(d or {}).get('calendar')}
pathlib.Path('audit/2026-12-api-audit/stage619/api_checks_after1031.json').write_text(json.dumps(out,ensure_ascii=False,indent=1),encoding='utf-8')
print(json.dumps(out,ensure_ascii=False)[:3500])
