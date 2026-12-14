
"""F-147 复现：原始比率分位 vs 截断比率分位「平均偏移 21.176/19.53 点」的根因。

只读：sqlite mode=ro + uri=True，不写生产库。
运行（宿主）：
  docker exec -i fundana-api python - < audit/2026-12-api-audit/stage621/f147/repro.py \
    > audit/2026-12-api-audit/stage621/f147/f147_result.json
诊断信息走 stderr，stdout 只输出一份 JSON。
"""
from __future__ import annotations

import json
import math
import sqlite3
import sys
from collections import Counter, defaultdict

sys.path.insert(0, "/app")
from fundana.metrics import contract, reliability  # noqa: E402
from fundana.screen import engine, scoring, thresholds as T  # noqa: E402

RUN = "20261212T225733-screen-d8fcf4"
AS_OF = "2026-12-11"
CONTRACT = "fundana-risk-2026.12.1"
CAP = {"sortino": 10.0, "calmar": 20.0}
RAWKEY = {"sortino": "raw_sortino", "calmar": "raw_calmar"}
HITKEY = {"sortino": "sortino_cap_hit", "calmar": "calmar_cap_hit"}
COL = {"sortino": "sortino", "calmar": "calmar_dec"}
# Stage 6.20 ratio_study.py:64 的「可投域」口径（含 L5.5）
INV620 = {"L5.5", "L6C", "L6E", "L7", "L8", "L8R", "L9"}
# 生产真实母体：percentile_pool='investable'
PERIOD = 365


def log(*a):
    print(*a, file=sys.stderr)


def spearman(x, y):
    if len(x) < 3:
        return None

    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
                j += 1
            avg = (i + 1 + j + 1) / 2.0
            for k in range(i, j + 1):
                r[order[k]] = avg
            i = j + 1
        return r

    rx, ry = ranks(x), ranks(y)
    n = len(x)
    mx, my = sum(rx) / n, sum(ry) / n
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    dx = sum((a - mx) ** 2 for a in rx) ** 0.5
    dy = sum((b - my) ** 2 for b in ry) ** 0.5
    return round(num / (dx * dy), 4) if dx and dy else None


def stats(deltas):
    if not deltas:
        return {"n": 0}
    d = sorted(abs(x) for x in deltas)
    n = len(d)
    return {
        "n": n,
        "mean_abs": round(sum(d) / n, 3),
        "p50_abs": round(d[n // 2], 3),
        "p90_abs": round(d[int(0.9 * n)], 3),
        "max_abs": round(d[-1], 3),
        "gt5": sum(1 for x in d if x > 5),
        "gt20": sum(1 for x in d if x > 20),
        "mean_signed": round(sum(deltas) / n, 3),
    }


# ── 载入 ────────────────────────────────────────────────────────────
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row

snap = [dict(r) for r in conn.execute(
    "SELECT fcode, style_code, layer_reached, percentile_pool, metric_json, pcts_json,"
    " metric_flags_json, asset_scale_billion, recurring_fee_pct, max_sub_fee_pct,"
    " has_discount FROM screen_run_input WHERE run_id=?", (RUN,))]
live = defaultdict(dict)
for r in conn.execute("SELECT * FROM fund_metric WHERE formula_contract=?", (CONTRACT,)):
    live[r["fcode"]][r["period_days"]] = dict(r)
run = dict(conn.execute("SELECT * FROM screen_run WHERE run_id=?", (RUN,)).fetchone())

RAW_FIELDS = ("raw_sharpe", "raw_sortino", "raw_calmar", "sharpe_cap_hit", "sortino_cap_hit",
              "calmar_cap_hit", "downside_dev_dec", "freq", "mar_per", "mar_annual",
              "risk_estimable", "risk_estimable_reason", "undefined_reasons_json",
              "obs_freq_days", "median_gap_days", "p75_gap_days", "max_gap_days")


def build(source: str):
    """source='run' 用 run 快照 metric_json；source='live' 用当前 fund_metric（Stage6.20 口径）。"""
    out = []
    for r in snap:
        if source == "run":
            mj = json.loads(r["metric_json"] or "{}")
            metrics = {int(k): dict(v) for k, v in mj.items()}
        else:
            metrics = {p: dict(v) for p, v in live.get(r["fcode"], {}).items()}
        fm = live.get(r["fcode"], {}).get(PERIOD) or {}
        m365 = metrics.setdefault(PERIOD, {})
        for k in RAW_FIELDS:
            m365.setdefault(k, fm.get(k))
        out.append({
            "fcode": r["fcode"],
            "style_code": r["style_code"] or "bond_pure",
            "layer": r["layer_reached"],
            "pool": r["percentile_pool"],
            "metrics": metrics,
            "metric_flags": json.loads(r["metric_flags_json"] or "[]"),
            "recurring_fee_pct": r["recurring_fee_pct"],
            "max_sub_fee_pct": r["max_sub_fee_pct"],
            "has_discount": r["has_discount"],
            "nav_first_date": None, "nav_last_date": None,
            "asset_scale_billion": r["asset_scale_billion"],
        })
    return out


def capped(c, key):
    return (c["metrics"].get(PERIOD) or {}).get(COL[key])


def rawv(c, key):
    return (c["metrics"].get(PERIOD) or {}).get(RAWKEY[key])


def hit(c, key):
    return bool((c["metrics"].get(PERIOD) or {}).get(HITKEY[key]) or 0)


def rel_of(c, key):
    row = dict(c["metrics"].get(PERIOD) or {})
    row["period_days"] = PERIOD
    try:
        return reliability.assess_ratio(key, row, mar=0.0) or {}
    except Exception as exc:  # noqa: BLE001
        return {"state": None, "reliability": "error:%s" % exc}


def rel_ok(c, key):
    return rel_of(c, key).get("reliability") == "ok"


def substitute(cands, fn):
    """把 metrics[365][COL] 换成 fn(c) 的结果，用于在完全相同的母体/掩码上重算分位。"""
    out = []
    for c in cands:
        m = {p: dict(v) for p, v in c["metrics"].items()}
        m.setdefault(PERIOD, {})
        for key in CAP:
            m[PERIOD][COL[key]] = fn(c, key)
        out.append({**c, "metrics": m})
    return out


def global_pct(cands, fn):
    return {key: scoring.percentile_ranks({c["fcode"]: fn(c, key) for c in cands}, True)
            for key in CAP}


def group_n(cands, fn):
    per = defaultdict(Counter)
    for c in cands:
        for key in CAP:
            if fn(c, key) is not None:
                per[key][c["style_code"]] += 1
    return per


# ── 1. 分位口径事实（代码级） ────────────────────────────────────────
facts = {
    "mother": {
        "production_pool": "screen_run_input.percentile_pool='investable'",
        "n_investable": sum(1 for r in snap if r["percentile_pool"] == "investable"),
        "n_l1_pass": sum(1 for r in snap if r["percentile_pool"] == "l1_pass"),
        "n_none": sum(1 for r in snap if r["percentile_pool"] is None),
        "base_pass_count_in_run": run["base_pass_count"],
        "n_stage620_INV620_layers": sum(1 for r in snap if r["layer_reached"] in INV620),
        "l55_rows": sum(1 for r in snap if r["layer_reached"] == "L5.5"),
        "l55_reason_sample": [r["fcode"] for r in snap if r["layer_reached"] == "L5.5"][:5],
        "layers_investable": dict(Counter(r["layer_reached"] for r in snap
                                          if r["percentile_pool"] == "investable")),
    },
    "percentile_fn": "fundana/screen/scoring.py:12 percentile_ranks",
    "percentile_formula": "100*(avg_rank-0.5)/n, avg_rank 为并列平均名次（midrank）",
    "percentile_scale": "0–100（不是 0–1）；higher_is_better=False 时取 100-pct",
    "null_handling": "None 不进入分布也不出结果；调用方按 0 计（weighted 默认）",
    "winsor_in_percentile_path": False,
    "winsor_usage": "仅 dynamic_thresholds()/enhanced_peer_stats() 估 q 线时用（engine.py:773,867,875）",
    "cap_stage": "metrics/risk.py:177 _cap() 在指标落库时截断；sortino→[−10,10]、calmar→[−20,20]",
    "style_fallback": "DYNAMIC_MIN_STYLE_N=%d，风格组样本不足回退整域分布" % T.DYNAMIC_MIN_STYLE_N,
    "caps_contract": contract.CAPS,
    "weights": {"sortino_short_core": T.SHORT_CORE_WEIGHTS["sortino"],
                "sortino_short_formal": T.SHORT_FORMAL_WEIGHTS["sortino"],
                "calmar_long_core": T.LONG_CORE_WEIGHTS["calmar"],
                "calmar_long_formal": T.LONG_FORMAL_WEIGHTS["calmar"],
                "rank_composite": T.RANK_WEIGHTS["composite"]},
}

# ── 2. 复现生产 pcts（验证重建精度） ─────────────────────────────────
cands_run = build("run")
pool_run = [c for c in cands_run if c["pool"] == "investable"]
clean_run = {c["fcode"] for c in pool_run if not c["metric_flags"]}
prod = {r["fcode"]: json.loads(r["pcts_json"] or "{}") for r in snap
        if r["percentile_pool"] == "investable"}
recomp = engine.compute_percentiles(pool_run, use_style=True, dist_codes=clean_run)
mism = 0
cmp_n = 0
maxd = 0.0
for f, pj in prod.items():
    mine = recomp.get(f) or {}
    for k, a in pj.items():
        b = mine.get(k)
        if a is None and b is None:
            continue
        if a is None or b is None:
            continue
        cmp_n += 1
        d = abs(a - b)
        maxd = max(maxd, d)
        if d > 1e-9:
            mism += 1
validation = {"compared": cmp_n, "mismatch": mism, "max_abs_diff": maxd,
              "pool": len(pool_run)}

# ── 3. 复现 Stage 6.20 的 21.176 / 19.53 ─────────────────────────────
def stage620(source: str):
    cands = [c for c in build(source) if c["layer"] in INV620]
    codes = {c["fcode"] for c in cands}
    p = engine.compute_percentiles(cands, use_style=True, pool_codes=codes)
    raw = {"sortino": {}, "calmar": {}}
    for c in cands:
        m = c["metrics"].get(PERIOD) or {}
        if m.get("raw_sortino") is not None and (m.get("downside_dev_dec") or 0) > 0:
            raw["sortino"][c["fcode"]] = m["raw_sortino"]
        if m.get("raw_calmar") is not None and (m.get("mdd_dec") or 0) > 0:
            raw["calmar"][c["fcode"]] = m["raw_calmar"]
    rp = {k: scoring.percentile_ranks(v, True) for k, v in raw.items()}
    out = {"pool": len(cands)}
    for key in CAP:
        a_l, b_l, h = [], [], 0
        for c in cands:
            a = (p.get(c["fcode"]) or {}).get(key)
            b = rp[key].get(c["fcode"])
            if a is None or b is None:
                continue
            a_l.append(a)
            b_l.append(b)
            if hit(c, key):
                h += 1
        st = stats([x - y for x, y in zip(a_l, b_l)])
        out[key] = {"cap_hits": h, "mean_abs_pct_delta": st["mean_abs"],
                    "p90_delta": st["p90_abs"], "gt5pts": st["gt5"],
                    "spearman_capped_vs_raw_pct": spearman(a_l, b_l), "n": st["n"]}
    return out


repro620_live = stage620("live")
repro620_run = stage620("run")
log("stage620 live:", json.dumps(repro620_live))

# ── 4. 同母体分解（3079，生产口径） ──────────────────────────────────
p_raw_style = engine.compute_percentiles(
    substitute(pool_run, lambda c, k: rawv(c, k)), use_style=True, dist_codes=clean_run)
p_raw_global = global_pct(pool_run, lambda c, k: rawv(c, k))
p_cap_global = global_pct(pool_run, lambda c, k: capped(c, k))
gn = group_n(pool_run, lambda c, k: capped(c, k))
gn_raw = group_n(pool_run, lambda c, k: rawv(c, k))


def pct_raw_reliable(key):
    """只在 reliability.ok 的基金上、用原始值算分位（同风格分组 + 同回退规则）。"""
    sub = [c for c in pool_run if rel_ok(c, key)]
    sub = substitute(sub, lambda c, k: rawv(c, k))
    p = engine.compute_percentiles(sub, use_style=True,
                                  dist_codes={c["fcode"] for c in sub})
    return {f: (v or {}).get(key) for f, v in p.items()}, len(sub)


p_raw_rel = {}
n_rel = {}
for _k in CAP:
    p_raw_rel[_k], n_rel[_k] = pct_raw_reliable(_k)
log("reliable n:", n_rel)

decomp = {}
for key in CAP:
    rows_k = []
    for c in pool_run:
        f = c["fcode"]
        a = prod[f].get(key)              # 生产：同风格、截断值
        b = (p_raw_style.get(f) or {}).get(key)   # 同风格、原始值
        g = p_raw_global[key].get(f)      # 整域、原始值
        h = p_cap_global[key].get(f)      # 整域、截断值
        if None in (a, b, g, h):
            continue
        rows_k.append((f, a, b, g, h, hit(c, key)))
    d_conf = [r[1] - r[3] for r in rows_k]      # 生产 vs 整域原始（Stage6.20 的定义）
    d_cap = [r[1] - r[2] for r in rows_k]       # 同风格：截断 vs 原始（纯 cap 效应）
    d_moth = [r[2] - r[3] for r in rows_k]      # 同值：同风格 vs 整域（纯母体效应）
    d_gcap = [r[4] - r[3] for r in rows_k]      # 整域：截断 vs 原始（整域内的 cap 效应）
    d_rel = [r[2] - p_raw_rel[key][r[0]] for r in rows_k
             if p_raw_rel[key].get(r[0]) is not None]
    decomp[key] = {
        "n_reliable_only": n_rel[key],
        "E_reliable_raw_vs_full_raw__reliability_filter": stats(d_rel),
        "n": len(rows_k),
        "A_prod_vs_global_raw__stage620_definition": stats(d_conf),
        "B_same_mother_capped_vs_raw__pure_cap": stats(d_cap),
        "C_same_value_style_vs_global__pure_mother": stats(d_moth),
        "D_global_mother_capped_vs_raw__cap_only": stats(d_gcap),
        "spearman_prod_vs_raw_same_mother": spearman([r[1] for r in rows_k],
                                                     [r[2] for r in rows_k]),
        "spearman_prod_vs_raw_global": spearman([r[1] for r in rows_k],
                                                [r[3] for r in rows_k]),
        "identical_pct_count": sum(1 for r in rows_k if abs(r[1] - r[2]) < 1e-9),
        "B_caphit_only": stats([r[1] - r[2] for r in rows_k if r[5]]),
        "A_gt5_share": round(sum(1 for r in rows_k if abs(r[1] - r[3]) > 5) / len(rows_k), 4),
        "B_gt5_share": round(sum(1 for r in rows_k if abs(r[1] - r[2]) > 5) / len(rows_k), 4),
        "C_gt5_share": round(sum(1 for r in rows_k if abs(r[2] - r[3]) > 5) / len(rows_k), 4),
    }

# ── 5. cap 造成的分位天花板（每个风格母体） ─────────────────────────
ceil = {}
for key in CAP:
    items = []
    for style, n in gn[key].items():
        hits = sum(1 for c in pool_run
                   if c["style_code"] == style and capped(c, key) is not None and hit(c, key))
        pcts = [(prod[c["fcode"]].get(key)) for c in pool_run
                if c["style_code"] == style and prod[c["fcode"]].get(key) is not None]
        if not pcts:
            continue
        analytic = round(100.0 * (n - (hits - 1) / 2.0 - 0.5) / n, 3) if hits else 100.0
        items.append({
            "style": style, "n_pop": n, "cap_hits": hits,
            "hit_rate": round(hits / n, 4),
            "pct_ceiling_analytic": analytic,
            "pct_max_observed": round(max(pcts), 3),
            "n_at_ceiling": sum(1 for v in pcts if abs(round(v, 3) - analytic) < 5e-4),
            "fallback_to_global": n < T.DYNAMIC_MIN_STYLE_N,
        })
    items.sort(key=lambda x: -x["hit_rate"])
    ceil[key] = items

# ── 6. 最小反例（固定数列 + 同 key + 同掩码） ───────────────────────
def midrank_pct(vals: dict):
    return scoring.percentile_ranks(vals, True)


def synth():
    # 单一风格 S：200 只；前 120 只 1.0..12.9，后 80 只 13.0..16.95（全部超 cap=10）
    vals = {}
    for i in range(120):
        vals["S%03d" % i] = round(1.0 + i * 0.1, 4)
    for i in range(80):
        vals["S%03d" % (120 + i)] = round(13.0 + i * 0.05, 4)
    # 另一风格 T：100 只，水平整体更高，用于演示换母体
    vals_t = {"T%03d" % i: round(20.0 + i * 0.1, 4) for i in range(100)}
    return vals, vals_t


def wq(vals, q):
    v = sorted(vals.values())
    pos = q * (len(v) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(v) - 1)
    fr = pos - lo
    return v[lo] * (1 - fr) + v[hi] * fr


def wins(vals, lo=0.05, hi=0.95):
    a, b = wq(vals, lo), wq(vals, hi)
    return {k: min(max(v, a), b) for k, v in vals.items()}


S, Tv = synth()
base = midrank_pct(S)
capped_s = {k: min(v, CAP["sortino"]) for k, v in S.items()}
cap_pct = midrank_pct(capped_s)
win_pct = midrank_pct(wins(S))
capwin_pct = midrank_pct(wins(capped_s))
# 可靠筛选：剔除 S 里最低 20 只（模拟"分母接近报价精度"的不可靠样本）
mask = {k: v for k, v in S.items() if v >= 3.0}
rel_pct = midrank_pct(mask)
# 换母体：S+T 整域
merged = dict(S)
merged.update(Tv)
merged_pct = midrank_pct(merged)
merged_cap_pct = midrank_pct({k: min(v, CAP["sortino"]) for k, v in merged.items()})

cex = {
    "series": {"style_S_n": len(S), "style_T_n": len(Tv), "cap": CAP["sortino"],
               "S_values": [S["S000"], S["S119"], S["S120"], S["S199"]],
               "cap_hit_in_S": sum(1 for v in S.values() if v > CAP["sortino"])},
    "S_only": {
        "raw_vs_cap": stats([base[k] - cap_pct[k] for k in S]),
        "raw_vs_winsor": stats([base[k] - win_pct[k] for k in S]),
        "raw_vs_cap_winsor": stats([base[k] - capwin_pct[k] for k in S]),
        "raw_vs_reliable_filter": stats([base[k] - rel_pct[k] for k in mask]),
        "capped_funds_all_same_pct": sorted({round(cap_pct[k], 6) for k in S
                                             if S[k] > CAP["sortino"]}),
        "capped_funds_raw_pct_range": [round(min(base[k] for k in S if S[k] > CAP["sortino"]), 3),
                                       round(max(base[k] for k in S if S[k] > CAP["sortino"]), 3)],
        "capped_funds_cap_pct": round(cap_pct["S199"], 3),
        "analytic_ceiling": round(100.0 * (len(S) - (80 - 1) / 2.0 - 0.5) / len(S), 3),
    },
    "mother_change": {
        "S_only_vs_S_plus_T_raw": stats([base[k] - merged_pct[k] for k in S]),
        "S_plus_T_capped_vs_raw": stats([merged_pct[k] - merged_cap_pct[k] for k in merged]),
        "sample_S199": {"raw_pct_S_only": round(base["S199"], 3),
                        "raw_pct_S_plus_T": round(merged_pct["S199"], 3),
                        "cap_pct_S_only": round(cap_pct["S199"], 3),
                        "cap_pct_S_plus_T": round(merged_cap_pct["S199"], 3)},
    },
    "note": "S 内 80 只超 cap → 同一分位；仅 winsor 不改名次（单调变换），只把两端压成并列",
}

# ── 7. 榜单逐值对照（period 365） ────────────────────────────────────
picks = defaultdict(dict)
for r in conn.execute("SELECT board, fcode, rank FROM screen_pick WHERE run_id=?", (RUN,)):
    picks[r["board"]][r["fcode"]] = r["rank"]

by_code = {c["fcode"]: c for c in pool_run}
boards = {}
for board in ("bond_stable", "bond_core", "bond_core10", "bond_long", "bond_watch"):
    rows_b = []
    for f in picks.get(board, {}):
        c = by_code.get(f)
        if not c:
            continue
        rec = {"fcode": f, "style": c["style_code"],
               "rank_in_board": picks[board][f]}
        for key in CAP:
            rv = rawv(c, key)
            cv = capped(c, key)
            n_pop = gn[key].get(c["style_code"], 0)
            rec[key] = {
                "raw": None if rv is None else round(rv, 4),
                "capped": None if cv is None else round(cv, 4),
                "cap_hit": hit(c, key),
                "pct_capped_prod": None if prod[f].get(key) is None else round(prod[f][key], 3),
                "pct_raw_same_mother": (None if (p_raw_style.get(f) or {}).get(key) is None
                                        else round(p_raw_style[f][key], 3)),
                "pct_raw_global": (None if p_raw_global[key].get(f) is None
                                   else round(p_raw_global[key][f], 3)),
                "n_pop": n_pop if n_pop >= T.DYNAMIC_MIN_STYLE_N else gn[key].get("__all__", 0),
                "pct_raw_reliable": (None if p_raw_rel[key].get(f) is None
                                     else round(p_raw_rel[key][f], 3)),
                "reliability": rel_of(c, key).get("reliability"),
                "state": rel_of(c, key).get("state"),
            }
            a, b = rec[key]["pct_capped_prod"], rec[key]["pct_raw_same_mother"]
            rec[key]["delta"] = None if (a is None or b is None) else round(a - b, 3)
            rr = rec[key]["pct_raw_reliable"]
            rec[key]["delta_vs_reliable"] = (None if (a is None or rr is None)
                                             else round(a - rr, 3))
        rows_b.append(rec)
    for key in CAP:
        rows_b.sort(key=lambda r: -abs(r[key]["delta"] or 0))
    boards[board] = {"members": len(picks.get(board, {})), "rows": rows_b[:10],
                     "all_deltas": {k: stats([r[k]["delta"] for r in rows_b
                                              if r[k]["delta"] is not None]) for k in CAP}}

# 整域 n_pop（风格组回退时的分母）
for key in CAP:
    gn[key]["__all__"] = sum(gn[key].values())

# ── 8. 动态阈值里的 cap/winsor（证据） ──────────────────────────────
thr = {}
row = conn.execute("SELECT thresholds_json FROM screen_decision WHERE run_id=? AND thresholds_json IS NOT NULL LIMIT 1", (RUN,)).fetchone()
if row:
    tj = json.loads(row["thresholds_json"])
    g = tj.get("global") or tj
    thr = {"top_level_keys": sorted(tj.keys()),
           "global_n": g.get("n"),
           "sortino_min": g.get("sortino_min"), "calmar_min": g.get("calmar_min"),
           "sharpe_min": g.get("sharpe_min"),
           "quantile_raw": g.get("quantile_raw"), "winsor": g.get("winsor"),
           "global_sample": {k: v for k, v in list(g.items())[:20]},
           "by_style_keys": sorted((tj.get("by_style") or {}).keys())[:12],
           "by_style_bond_short": (tj.get("by_style") or {}).get("bond_short")}

# ── 8b. reliability 取值分布（证据） ──
rel_dist = {}
for key in CAP:
    cnt = Counter(rel_of(c, key).get("reliability") for c in pool_run)
    st = Counter(rel_of(c, key).get("state") for c in pool_run)
    rel_dist[key] = {"reliability": dict(cnt), "state": dict(st)}

# ── 8c. 动态阈值母体与 cap 退化（证据） ──
DIMS = ("sortino", "calmar_dec", "sharpe", "annual_dec", "non_negative_ratio_pct")


def has_all_dims(c):
    m = c["metrics"].get(PERIOD) or {}
    return all(m.get(k) is not None for k in DIMS)


def q50(vals):
    v = sorted(x for x in vals if x is not None)
    return round(scoring.quantile(v, 0.5), 6) if v else None


def qw(vals, qq):
    """engine.dynamic_thresholds.estimate.q 的同口径：先 winsor(5%,95%) 再 quantile。"""
    v = [x for x in vals if x is not None]
    if not v:
        return None
    return round(scoring.quantile(scoring.winsorize(v, T.WINSOR_LOW, T.WINSOR_HIGH), qq), 6)


all_dims = [c for c in pool_run if has_all_dims(c)]
dyn_mother = [c for c in pool_run if c["style_code"] not in T.ENHANCED_STYLES]
thr_meta = {}
for r in conn.execute("SELECT scope, key, value_json FROM screen_threshold_meta"
                      " WHERE batch_id=?", (run["batch_id"],)):
    if r["key"] in ("quantile_raw", "mother_n", "n", "winsor", "dynamic_inactive"):
        try:
            thr_meta.setdefault(r["scope"], {})[r["key"]] = json.loads(r["value_json"])
        except Exception:  # noqa: BLE001
            thr_meta.setdefault(r["scope"], {})[r["key"]] = r["value_json"]

thr_check = {"n_pool": len(pool_run), "n_all_dims": len(all_dims),
             "n_dyn_mother_excl_enhanced": len(dyn_mother),
             "recorded_mother_n_global": (thr_meta.get("global") or {}).get("mother_n"),
             "enhanced_styles": sorted(T.ENHANCED_STYLES),
             "q70_composite_dyn_mother": qw([ (c.get("_composite")) for c in dyn_mother],
                                            T.DYNAMIC_QUANTILES["composite"]),
             "by_style": {}}
for key in CAP:
    thr_check[key] = {
        "q50_capped_pool3079": q50(capped(c, key) for c in pool_run),
        "q50_capped_all_dims": q50(capped(c, key) for c in all_dims),
        "q50_raw_pool3079": q50(rawv(c, key) for c in pool_run),
        "q50_capped_winsor_dyn_mother2200": qw((capped(c, key) for c in dyn_mother),
                                                 T.DYNAMIC_QUANTILES[key + "_1y"]),
        "recorded_global_quantile_raw": ((thr_meta.get("global") or {})
                                         .get("quantile_raw") or {}).get(key + "_1y"
                                                                        if key == "sortino" else "calmar_1y"),
    }
for style in gn["sortino"]:
    sc = [c for c in pool_run if c["style_code"] == style]
    thr_check["by_style"][style] = {
        "n": len(sc),
        "q50_capped": q50(capped(c, "sortino") for c in sc),
        "q50_raw": q50(rawv(c, "sortino") for c in sc),
        "recorded_sortino_1y": (((thr_meta.get(style) or {}).get("quantile_raw")) or {}).get("sortino_1y"),
        "recorded_mother_n": (thr_meta.get(style) or {}).get("mother_n"),
        "dynamic_inactive": (thr_meta.get(style) or {}).get("dynamic_inactive"),
    }

# ── 9. 结论 ────────────────────────────────────────────────────────
def verdict():
    out = {}
    for key in CAP:
        d = decomp[key]
        conf = d["A_prod_vs_global_raw__stage620_definition"]["mean_abs"]
        cap_only = d["B_same_mother_capped_vs_raw__pure_cap"]["mean_abs"]
        mother = d["C_same_value_style_vs_global__pure_mother"]["mean_abs"]
        out[key] = {
            "stage620_mean_abs": conf,
            "pure_cap_mean_abs": cap_only,
            "pure_mother_mean_abs": mother,
            "cap_share_of_stage620_number": round(cap_only / conf, 4) if conf else None,
        }
    return out


result = {
    "meta": {"run": RUN, "as_of": AS_OF, "contract": CONTRACT,
             "run_code_version": run["code_version"],
             "container_code_version": __import__("fundana").__version__
             if hasattr(__import__("fundana"), "__version__") else None,
             "generated_by": "audit/2026-12-api-audit/stage621/f147/repro.py"},
    "facts": facts,
    "validation": validation,
    "stage620_repro": {"live_fund_metric": repro620_live, "run_snapshot": repro620_run},
    "decomposition_3079": decomp,
    "tie_ceiling": ceil,
    "counterexample": cex,
    "boards": boards,
    "dynamic_thresholds": thr,
    "reliability_distribution": rel_dist,
    "threshold_mother_check": thr_check,
    "verdict": verdict(),
}

print(json.dumps(result, ensure_ascii=False, indent=1))
