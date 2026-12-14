import sqlite3, json
from collections import Counter
import sys
sys.path.insert(0,'/app')
from fundana import holdings_evidence as H

c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
rid='20261214T170125-screen-cd02fc'
fc=[r[0] for r in c.execute("SELECT fcode FROM screen_decision WHERE run_id=? AND layer_reached='L8H'",(rid,))]
print('L8H funds',len(fc))
cov=[]; reasons=Counter(); scope=Counter(); ident=Counter(); combo=Counter()
qual=0
for f in fc:
    e=H.eligibility(c,f,'2026-12-11')
    scope[e['holdings_scope']]+=1; ident[e['holdings_identity_state']]+=1
    cp=e['holdings_coverage_pct']
    cov.append(cp if cp is not None else -1)
    for r in e['reasons']: reasons[r]+=1
    combo[tuple(sorted(e['reasons']))]+=1
print('scope',dict(scope)); print('ident',dict(ident)); print('reasons',dict(reasons))
print('combos',combo.most_common(6))
cov2=[x for x in cov if x>=0]
cov2.sort()
import statistics
print('cov n',len(cov2),'min',cov2[0] if cov2 else None,'p50',statistics.median(cov2) if cov2 else None,'max',cov2[-1] if cov2 else None)
print('cov>=80',sum(1 for x in cov2 if x>=80),'cov>=95',sum(1 for x in cov2 if x>=95))
# 假设：scope 限制不淘汰、仅 identity 翻转淘汰
only_ident=[e for e in (H.eligibility(c,f,'2026-12-11') for f in fc) if e['reasons']==['insufficient_identity']]
print('only_identity',len(only_ident))
noid=[f for f in fc if H.eligibility(c,f,'2026-12-11')['reasons'] and 'insufficient_identity' not in H.eligibility(c,f,'2026-12-11')['reasons']]
print('no_identity_flip_blocked',len(noid))
