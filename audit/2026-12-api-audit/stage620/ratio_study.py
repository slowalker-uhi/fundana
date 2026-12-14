
"""Stage 6.20 §4 比率实证：cap 截断对排序的影响与 A/B/C/D 候选对比。

只读运行，不改生产。用生产模块（screen.engine / screen.scoring / metrics.contract）
保证口径一致：pcts 用 engine.compute_percentiles，评分用 engine.score_candidate。
"""
import json, random, sqlite3, sys
from collections import defaultdict
sys.path.insert(0, "/app")
from fundana.screen import engine, scoring, thresholds as T

RUN = "20261212T225733-screen-d8fcf4"
AS_OF = "2026-12-11"
PERIODS = (7, 30, 90, 180, 365, 730, 1095, 1460, 1825)
FIELDS = ("annual_dec","vol_dec","mdd_dec","sharpe","sortino","calmar_dec",
          "total_return_pct","positive_ratio_pct","non_negative_ratio_pct",
          "n_obs","years","raw_sortino","raw_calmar","raw_sharpe",
          "sortino_cap_hit","calmar_cap_hit","sharpe_cap_hit","downside_dev_dec",
          "freq","mar_per","mar_annual","end_date")

def spearman(x, y):
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0]*len(v); i = 0
        while i < len(order):
            j = i
            while j+1 < len(order) and v[order[j+1]] == v[order[i]]:
                j += 1
            avg = (i + 1 + j + 1) / 2.0
            for k in range(i, j+1): r[order[k]] = avg
            i = j + 1
        return r
    if len(x) < 3: return None
    rx, ry = ranks(x), ranks(y)
    n = len(x); mx = sum(rx)/n; my = sum(ry)/n
    num = sum((a-mx)*(b-my) for a, b in zip(rx, ry))
    dx = sum((a-mx)**2 for a in rx) ** 0.5
    dy = sum((b-my)**2 for b in ry) ** 0.5
    return round(num/(dx*dy), 4) if dx and dy else None

conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
dec = [dict(r) for r in conn.execute(
    "SELECT fcode, style_code, passed, layer_reached FROM screen_decision WHERE run_id=?", (RUN,))]
prof = {r["fcode"]: dict(r) for r in conn.execute(
    "SELECT fcode, recurring_fee_pct, max_sub_fee_pct FROM fund_profile")}
disc = {r["fcode"]: r["has_discount"] for r in conn.execute("SELECT fcode, has_discount FROM fund_fee_meta")}
met = defaultdict(dict)
for r in conn.execute(
        "SELECT * FROM fund_metric WHERE formula_contract='fundana-risk-2026.12.1'"):
    met[r["fcode"]][r["period_days"]] = {k: r[k] for k in ("annual_dec","vol_dec","mdd_dec","sharpe","sortino","calmar_dec","total_return_pct","positive_ratio_pct","non_negative_ratio_pct","n_obs","years","raw_sortino","raw_calmar","raw_sharpe","sortino_cap_hit","calmar_cap_hit","sharpe_cap_hit","downside_dev_dec","freq","mar_per","mar_annual","end_date")}

cands = []
for d in dec:
    m = met.get(d["fcode"])
    if not m: continue
    p = prof.get(d["fcode"]) or {}
    c = {"fcode": d["fcode"], "style_code": d["style_code"] or "bond_pure",
         "metrics": m, "recurring_fee_pct": p.get("recurring_fee_pct"),
         "max_sub_fee_pct": p.get("max_sub_fee_pct"), "has_discount": disc.get(d["fcode"]),
         "nav_first_date": None, "nav_last_date": None,
         "asset_scale_billion": None, "metric_flags": []}
    cands.append(c)
INVESTABLE_LAYERS = {"L5.5", "L6C", "L6E", "L7", "L8", "L8R", "L9"}
investable = {d["fcode"] for d in dec if d.get("layer_reached") in INVESTABLE_LAYERS}
cands = [c for c in cands if c["fcode"] in investable]
print("pool", len(cands), "with365", sum(1 for c in cands if 365 in c["metrics"]))

# 分位母体 = 可投域（与生产 PERCENTILE_POOL=investable 同口径）
pcts = engine.compute_percentiles(cands, use_style=True, pool_codes=investable)
print("pcts done", len(pcts))

# ── 变体 ──────────────────────────────────────────────
def scores_for(pmap, cand_list):
    out = {}
    for c in cand_list:
        s = engine.score_candidate(c, pmap.get(c["fcode"]) or {})
        out[c["fcode"]] = s
    return out

A = scores_for(pcts, cands)

NEUTRAL_KEYS = ("sortino", "calmar", "sortino_3y", "calmar_3y", "calmar_5y")
B_pcts = {k: {**v} for k, v in pcts.items()}
for f, mp in B_pcts.items():
    for key in NEUTRAL_KEYS:
        if key in mp: mp[key] = 50.0
B = scores_for(B_pcts, cands)

# 未截断分位（raw_*）替换 1 年期 sortino/calmar
raw_dist = {"sortino": {}, "calmar": {}}
for c in cands:
    m365 = c["metrics"].get(365) or {}
    if m365.get("raw_sortino") is not None and (m365.get("downside_dev_dec") or 0) > 0:
        raw_dist["sortino"][c["fcode"]] = m365["raw_sortino"]
    if m365.get("raw_calmar") is not None and (m365.get("mdd_dec") or 0) > 0:
        raw_dist["calmar"][c["fcode"]] = m365["raw_calmar"]
raw_pct = {k: scoring.percentile_ranks(v, True) for k, v in raw_dist.items()}
D_pcts = {k: {**v} for k, v in pcts.items()}
replaced = {"sortino": 0, "calmar": 0}
for f, mp in D_pcts.items():
    for key, src in (("sortino", "sortino"), ("calmar", "calmar")):
        if f in raw_pct[src]:
            mp[key] = raw_pct[src][f]; replaced[src] += 1
D = scores_for(D_pcts, cands)

# C：直接风险排序（不做收益质量合成）
risk_pct = {}
md = {}
dd = {}
loss = {}
for c in cands:
    m365 = c["metrics"].get(365) or {}
    if m365.get("mdd_dec") is not None: md[c["fcode"]] = m365["mdd_dec"]
    if m365.get("downside_dev_dec") is not None: dd[c["fcode"]] = m365["downside_dev_dec"]
    if m365.get("positive_ratio_pct") is not None: loss[c["fcode"]] = 100.0 - m365["positive_ratio_pct"]
p_md = scoring.percentile_ranks(md, False)   # 回撤越小越好
p_dd = scoring.percentile_ranks(dd, False)   # 下行偏差越小越好
p_loss = scoring.percentile_ranks(loss, False)
C = {}
for c in cands:
    f = c["fcode"]
    if f not in p_md or f not in p_dd or f not in p_loss: continue
    C[f] = {"risk_score": round(0.45*p_md[f] + 0.35*p_dd[f] + 0.20*p_loss[f], 4)}

# ── 保真度：A 是否复现生产 rank_score ────────────────
stored = {r["fcode"]: json.loads(r["scores_json"]) for r in conn.execute(
    "SELECT fcode, scores_json FROM screen_decision WHERE run_id=? AND passed=1 AND scores_json IS NOT NULL", (RUN,))}
common = [f for f in stored if f in A]
fa = [A[f]["rank_score"] for f in common]; fs = [stored[f]["rank_score"] for f in common]
fid = {"n": len(common), "spearman": spearman(fa, fs),
       "max_abs_diff": round(max(abs(a-b) for a, b in zip(fa, fs)), 4),
       "within_0.5": sum(1 for a, b in zip(fa, fs) if abs(a-b) <= 0.5)}

# ── 排序影响 ─────────────────────────────────────────
def rankmap(smap, key="rank_score"):
    items = [(f, v[key]) for f, v in smap.items() if v.get(key) is not None]
    items.sort(key=lambda kv: (-kv[1], kv[0]))
    return items

rkA, rkB, rkD = rankmap(A), rankmap(B), rankmap(D)
rkC = rankmap(C, "risk_score")
setA = {f for f, _ in rkA}
commonAB = [f for f, _ in rkA if f in dict(rkB)]
impact = {
  "n_ranked": len(rkA),
  "spearman_A_B": spearman([A[f]["rank_score"] for f in commonAB], [B[f]["rank_score"] for f in commonAB]),
  "spearman_A_D": spearman([A[f]["rank_score"] for f in commonAB if f in D], [D[f]["rank_score"] for f in commonAB if f in D]),
  "spearman_A_C": spearman([A[f]["rank_score"] for f in dict(rkC)], [C[f]["risk_score"] for f in dict(rkC)]),
}
for n in (10, 20, 50, 100):
    topA = [f for f, _ in rkA[:n]]
    impact["overlap_top%d" % n] = {
        "B": round(len(set(topA) & {f for f, _ in rkB[:n]})/n, 3),
        "D": round(len(set(topA) & {f for f, _ in rkD[:n]})/n, 3),
        "C": round(len(set(topA) & {f for f, _ in rkC[:n]})/n, 3)}

# ── cap 截断对分位的影响 ─────────────────────────────
capstat = {}
for key, rawkey, hitkey, cap in (("sortino","raw_sortino","sortino_cap_hit",10.0),
                                 ("calmar","raw_calmar","calmar_cap_hit",20.0)):
    p_cap, p_raw, hits = [], [], 0
    for c in cands:
        m365 = c["metrics"].get(365) or {}
        f = c["fcode"]
        a = (pcts.get(f) or {}).get(key); b = raw_pct[key].get(f)
        if a is None or b is None: continue
        p_cap.append(a); p_raw.append(b)
        if m365.get(hitkey) == 1: hits += 1
    d = [abs(a-b) for a, b in zip(p_cap, p_raw)]
    capstat[key] = {"n": len(d), "cap_hits": hits,
                    "mean_abs_pct_delta": round(sum(d)/len(d), 3) if d else None,
                    "p90_delta": round(sorted(d)[int(0.9*len(d))], 3) if d else None,
                    "gt5pts": sum(1 for x in d if x > 5),
                    "spearman_capped_vs_raw_pct": spearman(p_cap, p_raw)}
# 短债子集：cap 命中率
short_hits = {"n": 0, "sortino_hit": 0, "calmar_hit": 0}
for c in cands:
    if c["style_code"] != "bond_short": continue
    m365 = c["metrics"].get(365) or {}
    if not m365: continue
    short_hits["n"] += 1
    short_hits["sortino_hit"] += 1 if m365.get("sortino_cap_hit") == 1 else 0
    short_hits["calmar_hit"] += 1 if m365.get("calmar_cap_hit") == 1 else 0

# 分位并列（cap 造成同分）
ties = {}
for key in ("sortino", "calmar"):
    vals = [ (pcts.get(c["fcode"]) or {}).get(key) for c in cands ]
    vals = [v for v in vals if v is not None]
    top = [v for v in vals if v >= 99.0]
    ties[key] = {"pct99_plus": len(top), "distinct_pct99_plus": len(set(top))}

# ── 逐榜影响（生产 screen_pick 成员）──────────────────
boards = defaultdict(dict)
for r in conn.execute("SELECT board, fcode, rank FROM screen_pick WHERE run_id=?", (RUN,)):
    boards[r["board"]][r["fcode"]] = r["rank"]
def board_impact(board, n=10):
    members = [f for f in boards[board] if f in A]
    orderA = sorted(members, key=lambda f: (-A[f]["rank_score"], f))[:n]
    orderB = sorted(members, key=lambda f: (-B[f]["rank_score"], f))[:n]
    orderD = sorted([f for f in members if f in D], key=lambda f: (-D[f]["rank_score"], f))[:n]
    sp = spearman([A[f]["rank_score"] for f in members], [B[f]["rank_score"] for f in members]) if len(members) > 2 else None
    return {"members": len(boards[board]), "scored": len(members),
            "spearman_A_B": sp,
            "top%d_overlap_B" % n: round(len(set(orderA) & set(orderB)) / max(1, n), 3),
            "top%d_overlap_D" % n: round(len(set(orderA) & set(orderD)) / max(1, n), 3),
            "left_B": [f for f in orderA if f not in orderB],
            "entered_B": [f for f in orderB if f not in orderA]}
board_out = {b: board_impact(b) for b in ("bond_stable", "bond_core", "bond_core10")}

print(json.dumps({"study": {"run": RUN, "as_of": AS_OF, "pool": len(cands)},
                  "boards": board_out,
                  "fidelity": fid, "impact": impact, "cap_effect": capstat,
                  "short_style": short_hits, "pct_ties_at_top": ties,
                  "raw_replace": replaced,
                  "coverage": {"with_risk_score": len(C), "with_rank": len(rkA)}},
                 ensure_ascii=False, indent=1))
