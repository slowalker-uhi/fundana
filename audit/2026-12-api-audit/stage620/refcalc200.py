"""Stage 6.20 — refcalc 200 只分层复算与归因（只读）。

用法（容器内）：
    docker exec -i fundana-api python - < audit/2026-12-api-audit/stage620/refcalc200.py

只读连接；不 import 生产 engine（不写库）。refcalc 仅审计侧使用。
stdout = 单个 JSON；stderr = 诊断日志。
"""
from __future__ import annotations

import json
import math
import random
import sqlite3
import sys
from datetime import date, timedelta

sys.path.insert(0, "/app")

from fundana.metrics import refcalc  # 独立参考实现（生产禁止 import，审计允许）

DB = "file:/app/var/db/fundana.db?mode=ro"
AO = "2026-12-11"
PERIOD = 365
START = (date.fromisoformat(AO) - timedelta(days=PERIOD)).isoformat()
CONTRACT = "fundana-risk-2026.12.1"
RF = 0.0164
MAR = 0.0
TD = 252
BASIS = 365.25
CAPS = {"sharpe": 5.0, "sortino": 10.0, "calmar": 20.0}
GAP_CAP = 14
TOL = 1e-9
METRICS = ("total", "annual", "vol", "mdd", "sharpe", "sortino", "calmar")
# 相对差分母地板：低于此量级只报绝对差
FLOOR = {"total": 1e-6, "annual": 1e-9, "vol": 1e-9, "mdd": 1e-9,
         "sharpe": 1e-6, "sortino": 1e-6, "calmar": 1e-6}


def log(*a):
    print(*a, file=sys.stderr)


# ---------------------------------------------------------------- 数据读取
def load_rows(conn, fcode, ao=AO):
    return [dict(r) for r in conn.execute(
        "SELECT nav_date AS d, unit_nav AS u, acc_nav AS a, growth_pct AS g,"
        " date_evidence AS ev FROM fund_nav_daily WHERE fcode=? AND nav_date<=?"
        " ORDER BY nav_date", (fcode, ao))]


def prod_series(rows):
    """engine.load_series 同口径：剔除未证实日期证据行（全部日期，不只末日）。"""
    return [r for r in rows
            if (r["ev"] or "") not in ("flat_unproven", "unproven_no_reference")]


def ref_series(rows, start=START):
    """refcalc.build_series 同口径：>= start，含未证实行。"""
    return [r for r in rows if r["d"] >= start]


# ---------------------------------------------------------------- 生产公式
def _stdev(xs):
    n = len(xs)
    if n < 2:
        return 0.0
    mu = sum(xs) / n
    return math.sqrt(sum((x - mu) ** 2 for x in xs) / (n - 1))


def _cap(v, cap):
    if v > cap:
        return cap
    if v < -cap:
        return -cap
    return v


def calc(returns, span_days, *, freq_mode="prod", rf=RF, mar=MAR):
    """按 contract.py CONTRACT_NOTES 的公式算 7 个指标。freq_mode=prod 用 n/years。"""
    out = {k: None for k in METRICS}
    n = len(returns)
    if n == 0 or span_days <= 0:
        return out
    years = span_days / BASIS
    w = 1.0
    for r in returns:
        w *= (1.0 + r)
    total = w - 1.0
    out["total"] = total * 100.0
    annual = w ** (1.0 / years) - 1.0 if w > 0 else None
    out["annual"] = annual
    freq = max(1.0, min(float(TD), n / years)) if freq_mode == "prod" else float(TD)
    std = _stdev(returns)
    vol = std * math.sqrt(freq)
    out["vol"] = vol
    # 回撤：生产为 1 - w/peak（正数），参考实现为负；比较一律取绝对值
    peak = 1.0
    eq = 1.0
    mdd = 0.0
    for r in returns:
        eq *= (1.0 + r)
        peak = max(peak, eq)
        mdd = max(mdd, 1.0 - eq / peak)
    out["mdd"] = abs(mdd)
    if annual is not None and vol > 0:
        out["sharpe"] = _cap((annual - rf) / vol, CAPS["sharpe"])
    mar_per = ((1.0 + mar) ** (1.0 / freq) - 1.0) if mar > -1.0 else mar / freq
    dd = math.sqrt(sum(min(r - mar_per, 0.0) ** 2 for r in returns) / n) * math.sqrt(freq)
    if dd > 0 and annual is not None:
        out["sortino"] = _cap((annual - mar) / dd, CAPS["sortino"])
    if mdd > 0 and annual is not None:
        out["calmar"] = _cap(annual / mdd, CAPS["calmar"])
    return out


# ---------------------------------------------------------------- 生产窗口/收益链复刻
def prod_window(series, period=PERIOD, ao=AO, gap_cap=GAP_CAP):
    start = (date.fromisoformat(ao) - timedelta(days=period)).isoformat()
    win = [r for r in series if r["d"] > start]
    anchor = None
    for r in series:
        if r["d"] <= start:
            anchor = r
        else:
            break
    fatal = []
    if not win:
        return {"rows": [], "anchor": anchor, "start": start, "fatal": ["empty_window"]}
    gaps = []
    prev = date.fromisoformat(anchor["d"]) if anchor else date.fromisoformat(win[0]["d"])
    for r in win:
        cur = date.fromisoformat(r["d"])
        gaps.append((cur - prev).days)
        prev = cur
    worst = max(gaps) if gaps else 0
    if anchor is None:
        lag = (date.fromisoformat(win[0]["d"]) - date.fromisoformat(start)).days
        if lag > gap_cap:
            fatal.append("coverage_gap:%dd" % lag)
    if worst > gap_cap:
        fatal.append("gap_exceeded:%dd>%dd" % (worst, gap_cap))
    ordered = sorted(gaps)
    p75 = float(ordered[max(0, min(len(ordered) - 1, -(-len(ordered) * 3 // 4) - 1))]) if gaps else None
    need = max(10, -(-int(round(period * TD / 365) * 0.8 * 100) // 100))
    if p75 and p75 > 3:
        need = min(need, max(10, -(-int((period / p75) * 0.8 * 100) // 100)))
    if len(win) < need:
        fatal.append("insufficient_points:%d<%d" % (len(win), need))
    return {"rows": win, "anchor": anchor, "start": start, "fatal": fatal,
            "p75": p75, "need": need, "max_gap": worst}


def _split_ratio(cur, prev):
    if not prev or not cur["u"] or not prev["u"] or not cur["a"] or not prev["a"]:
        return None
    su = cur["u"] / prev["u"]
    sa = cur["a"] / prev["a"]
    if abs(su - sa) <= 1e-6 * max(1.0, abs(sa)):
        return su
    return None


CLEAN = (0.1, 0.2, 0.25, 0.4, 0.5, 1.5, 2.0, 3.0, 4.0, 5.0, 10.0)


def _split_kind(r):
    if r is None or r <= 0:
        return None
    if abs(r - 1.0) <= 0.005:
        return None
    for f in CLEAN:
        if abs(r - f) <= 0.005 * max(1.0, f):
            return "clean"
    inv = 1.0 / r
    for k in range(1, 11):
        if abs(inv - k) <= 0.01 * k:
            return "clean"
    return "unproven"


def _reconstruct(cur, prev):
    if prev is None or cur is None:
        return None
    if not cur["u"] or not prev["u"]:
        if cur["a"] and prev["a"]:
            return cur["a"] / prev["a"] - 1.0
        return None
    sp = _split_ratio(cur, prev)
    if sp is not None and abs(sp - 1.0) > 0.05:
        if _split_kind(sp) != "clean":
            return None
        return 0.0
    d_nav = cur["u"] - prev["u"]
    if cur["a"] is not None and prev["a"] is not None:
        d_acc = cur["a"] - prev["a"]
        if (d_acc - d_nav) > 1e-4:
            return d_acc / prev["u"]
    return d_nav / prev["u"]


def _event_window(events, s, e):
    div, split, hit = 0.0, 1.0, False
    for day, (d, sp) in events.items():
        if s < day <= e:
            div += d
            split *= sp
            hit = True
    return div, split, hit


def prod_returns(win, events):
    """window._return_series 同口径。返回 (returns, dates, base, recon, dropped, event_rows, drop_detail)。"""
    rows = win["rows"]
    anchor = win["anchor"]
    out, dates, drop_detail, recon_detail = [], [], [], []
    prev = anchor
    base = anchor["d"] if anchor else None
    recon = dropped = evrows = 0
    for r in rows:
        g = r["g"]
        if events and prev is not None and prev["u"] and r["u"]:
            div, split, hit = _event_window(events, prev["d"], r["d"])
            if hit:
                out.append((r["u"] * split + div) / prev["u"] - 1.0)
                dates.append(r["d"])
                evrows += 1
                if base is None:
                    base = prev["d"]
                prev = r
                continue
        pseudo_zero = False
        if prev is not None and r["u"] and prev["u"]:
            sp = _split_ratio(r, prev)
            if sp is not None and abs(sp - 1.0) > 0.05 and _split_kind(sp) != "clean":
                dropped += 1
                drop_detail.append({"d": r["d"], "u": r["u"], "a": r["a"], "g": g,
                                    "prev_u": prev["u"], "prev_d": prev["d"],
                                    "ratio": round(sp, 6), "kind": "split_unproven"})
                prev = r
                continue
        if g is not None and abs(g) < 1e-12 and prev is not None and r["u"] and prev["u"]:
            sp = _split_ratio(r, prev)
            is_split = sp is not None and abs(sp - 1.0) > 0.05
            pseudo_zero = (not is_split) and abs(r["u"] / prev["u"] - 1.0) > 1e-6
        if g is None or pseudo_zero:
            rec = _reconstruct(r, prev)
            if rec is None:
                dropped += 1
                drop_detail.append({"d": r["d"], "u": r["u"], "a": r["a"], "g": g,
                                    "prev_u": prev["u"] if prev else None,
                                    "prev_d": prev["d"] if prev else None,
                                    "ratio": None, "kind": "unreconstructable"})
                if prev is None:
                    prev = r
                continue
            if base is None and prev is not None:
                base = prev["d"]
            out.append(rec)
            dates.append(r["d"])
            recon += 1
            recon_detail.append({"d": r["d"], "g": g, "u": r["u"], "a": r["a"],
                                 "prev_u": prev["u"] if prev else None,
                                 "prev_d": prev["d"] if prev else None,
                                 "rec_pct": round(rec * 100, 6),
                                 "gap_days": (date.fromisoformat(r["d"]) - date.fromisoformat(prev["d"])).days
                                 if prev else None})
            prev = r
            continue
        if prev is None:
            dropped += 1
            drop_detail.append({"d": r["d"], "u": r["u"], "a": r["a"], "g": g,
                                "prev_u": None, "prev_d": None, "ratio": None,
                                "kind": "no_prev"})
            prev = r
            continue
        if base is None:
            base = prev["d"]
        out.append(g / 100.0)
        dates.append(r["d"])
        prev = r
    return out, dates, base, recon, dropped, evrows, drop_detail, recon_detail


def nav_scale(conn, fcode, n=60):
    rows = conn.execute(
        "SELECT unit_nav, acc_nav FROM fund_nav_daily WHERE fcode=?"
        " AND unit_nav>0 AND acc_nav>0 ORDER BY nav_date DESC LIMIT ?", (fcode, n)).fetchall()
    vals = sorted(float(r[0]) / float(r[1]) for r in rows if r[1])
    return round(vals[len(vals) // 2], 4) if vals else None


def prod_events(conn, fcode, start, end):
    """totalreturn.load_events 同口径（含两道交付闸）。"""
    scale = nav_scale(conn, fcode)
    scaled = scale is not None and not (0.45 <= scale <= 2.2)
    raw = {}
    for r in conn.execute(
            "SELECT event_type, ex_date, cash_per_unit, split_factor, verification_status"
            " FROM fund_corporate_action WHERE fcode=? AND ex_date>=? AND ex_date<=?",
            (fcode, start, end)):
        raw.setdefault(str(r[1]), []).append(
            (str(r[0]), float(r[2] or 0.0), float(r[3] or 1.0), str(r[4] or "")))
    hist = None
    out = {}
    for day, items in raw.items():
        div = sum(d for t, d, _s, _st in items if t == "dividend" and d)
        split = 1.0
        derived_split = False
        for t, _d, s, st in items:
            if t in ("split", "convert") and s:
                split *= s
                if st == "DERIVED_SERIES":
                    derived_split = True
        derived_div = div > 0 and all(st == "DERIVED_SERIES" for t, d, _s, st in items if t == "dividend" and d)
        if derived_div:
            if hist is None:
                hist = [(str(x[0]), float(x[1]), float(x[2])) for x in conn.execute(
                    "SELECT nav_date, unit_nav, acc_nav FROM fund_nav_daily"
                    " WHERE fcode=? AND unit_nav>0 AND acc_nav>0 ORDER BY nav_date", (fcode,))]
            p = c = None
            for d, u, a in hist:
                if d < day:
                    p = (d, u, a)
                elif d >= day:
                    c = (d, u, a)
                    break
            ok = False
            if p and c:
                ident = (c[2] - p[2]) - (c[1] - p[1])
                ok = abs(ident - div) <= max(0.0005, 0.02 * div)
            if not ok:
                div = 0.0
        if div > 0 and scaled:
            div = 0.0
        elif div > 0 and derived_split:
            split = 1.0
            for t, _d, s, st in items:
                if t in ("split", "convert") and s and st != "DERIVED_SERIES":
                    split *= s
        out[day] = (div, split)
    return {k: v for k, v in out.items() if v[0] > 0 or abs(v[1] - 1.0) > 1e-9}


# ---------------------------------------------------------------- 比较
def diffset(ref, prod):
    d = {}
    for k in METRICS:
        a, b = ref.get(k), prod.get(k)
        if a is None or b is None:
            d[k] = None
            continue
        if k == "mdd":
            a, b = abs(a), abs(b)
        d[k] = float(a) - float(b)
    return d


def max_abs(d):
    vals = [abs(v) for v in d.values() if v is not None]
    return max(vals) if vals else 0.0


def from_refcalc(d):
    """refcalc.compute 的字段名 -> 本脚本的指标键。"""
    if not d or not d.get("ok"):
        return {k: None for k in METRICS}
    return {"total": d.get("total_return_pct"), "annual": d.get("annual_dec"),
            "vol": d.get("vol_dec"), "mdd": None if d.get("mdd_dec") is None else abs(d["mdd_dec"]),
            "sharpe": d.get("sharpe"), "sortino": d.get("sortino"), "calmar": d.get("calmar")}


def rel(a, b, k):
    den = max(abs(a), abs(b))
    if den < FLOOR[k]:
        return 0.0 if abs(a - b) <= TOL else float("inf")
    return abs(a - b) / den


# ---------------------------------------------------------------- 主流程
def main():
    conn = sqlite3.connect(DB, uri=True)
    conn.row_factory = sqlite3.Row
    q = lambda s, *p: conn.execute(s, p).fetchall()

    valid = {r["fcode"]: r for r in q(
        "SELECT * FROM fund_metric_daily WHERE as_of=? AND period_days=? AND formula_contract=?"
        " AND undefined=0 AND total_return_pct IS NOT NULL", AO, PERIOD, CONTRACT)}
    log("valid 365d rows:", len(valid))
    prim = sorted([f for f, r in valid.items() if r["basis_quality"] in ("primary", "proxy_accum")])
    caps = [r["fcode"] for r in q(
        "SELECT fcode FROM fund_metric WHERE period_days=? AND formula_contract=?"
        " AND sortino_cap_hit=1", PERIOD, CONTRACT)]
    caps = sorted(set(caps) & set(valid))
    short = sorted({r["fcode"] for r in q(
        "SELECT fcode FROM fund_style WHERE style_code LIKE '%short%'")} & set(valid))
    log("pool primary/proxy_accum:", len(prim), "sortino_cap_hit:", len(caps), "short:", len(short))

    rnd = random.Random(620)
    used, sample = set(), []

    def pick(pool, k, stratum):
        pool = [f for f in pool if f not in used]
        got = rnd.sample(pool, min(k, len(pool)))
        for f in got:
            used.add(f)
            sample.append((stratum, f))
        log("stratum", stratum, "picked", len(got), "of", len(pool))

    pick(prim, 120, "primary_365")
    pick(caps, 40, "sortino_cap")
    pick(short, 40, "short_debt")
    # 补足到 200（重叠导致的缺口用 primary 池按种子续抽）
    if len(sample) < 200:
        pick(prim, 200 - len(sample), "primary_365_topup")

    rows_out, attr_count, mech_count, detail_count = [], {}, {}, {}
    per_metric_diffs = {m: {"v0": [], "v4": []} for m in METRICS}
    ungoverned, unexplained, top_pool = [], [], []

    for stratum, fcode in sample:
        rows = load_rows(conn, fcode)
        if not rows:
            rows_out.append({"fcode": fcode, "stratum": stratum, "status": "no_nav"})
            continue
        prod = dict(valid[fcode])
        prow = {"total": prod["total_return_pct"], "annual": prod["annual_dec"],
                "vol": prod["vol_dec"], "mdd": prod["mdd_dec"], "sharpe": prod["sharpe"],
                "sortino": prod["sortino"], "calmar": prod["calmar_dec"]}
        # --- 生产复刻
        ps = prod_series(rows)
        win = prod_window(ps)
        events = prod_events(conn, fcode, ps[0]["d"], AO)
        pret, pdates, pbase, recon, dropped, evrows, drop_detail, recon_detail = prod_returns(win, events)
        pspan = (date.fromisoformat(pdates[-1]) - date.fromisoformat(pbase)).days if pret else 0
        replay = calc(pret, pspan, freq_mode="prod")
        # --- refcalc 官方（模块默认 rf=0，task 口径）
        rser = refcalc.build_series(conn, fcode, START, AO)
        r0 = from_refcalc(refcalc.compute(rser, rf=0.0, mar=0.0))
        r0_aligned = from_refcalc(refcalc.compute(rser, rf=RF, mar=MAR))
        # --- 阶梯
        rets_ref = refcalc._returns(rser)
        span_ref = (date.fromisoformat(rser.last) - date.fromisoformat(rser.first)).days if rser.points else 0
        v1 = calc(rets_ref, span_ref, freq_mode="prod")          # 公式参数对齐（rf/freq/caps/|mdd|）
        # v2: 生产窗口边界（锚点基期 + 跨起点那一步收益），仍用 ref 的 unit+event 链
        rpts = ref_series(rows)
        if win["anchor"] is not None:
            pts2 = [win["anchor"]] + win["rows"]
        else:
            pts2 = win["rows"]
        ev_ref = {}
        for day, (d, sp) in events.items():
            ev_ref[day] = (d, sp)
        rets2, dates2 = [], []
        for i in range(1, len(pts2)):
            p, c = pts2[i - 1], pts2[i]
            if not p["u"] or not c["u"]:
                continue
            div, split = 0.0, 1.0
            for day, (d, sp) in ev_ref.items():
                if p["d"] < day <= c["d"]:
                    div += d
                    split *= sp
            rets2.append((c["u"] * split + div) / p["u"] - 1.0)
            dates2.append(c["d"])
        span2 = (date.fromisoformat(dates2[-1]) - date.fromisoformat(pts2[0]["d"])).days if rets2 else 0
        v2 = calc(rets2, span2, freq_mode="prod")
        # v3: + date_evidence 过滤
        rets3, dates3 = [], []
        pts3 = [r for r in pts2 if (r["ev"] or "") not in ("flat_unproven", "unproven_no_reference")]
        for i in range(1, len(pts3)):
            p, c = pts3[i - 1], pts3[i]
            if not p["u"] or not c["u"]:
                continue
            div, split = 0.0, 1.0
            for day, (d, sp) in ev_ref.items():
                if p["d"] < day <= c["d"]:
                    div += d
                    split *= sp
            rets3.append((c["u"] * split + div) / p["u"] - 1.0)
            dates3.append(c["d"])
        span3 = (date.fromisoformat(dates3[-1]) - date.fromisoformat(pts3[0]["d"])).days if rets3 else 0
        v3 = calc(rets3, span3, freq_mode="prod")
        v4 = replay

        d0 = diffset(r0_aligned, prow)
        d1 = diffset(v1, prow)
        d2 = diffset(v2, prow)
        d3 = diffset(v3, prow)
        d4 = diffset(v4, prow)
        for m in METRICS:
            if d0[m] is not None:
                per_metric_diffs[m]["v0"].append((abs(d0[m]), rel(r0_aligned[m], prow[m], m)))
            if d4[m] is not None:
                per_metric_diffs[m]["v4"].append((abs(d4[m]), rel(v4[m], prow[m], m)))

        # 归因：先做机制定位（谁造成了差异），再做材料性判定
        deltas = {
            "formula_params": abs((v1["total"] or 0) - (r0_aligned["total"] or 0)),
            "sample_edges": abs((v2["total"] or 0) - (v1["total"] or 0)),
            "date_evidence_filter": abs((v3["total"] or 0) - (v2["total"] or 0)),
            "basis_chain_vs_accnav": abs((v4["total"] or 0) - (v3["total"] or 0)),
        }
        resid = max_abs(d4)
        # 经济口径对照（NAV / acc / growth 三条链的总收益）
        aw = uw = gw = 1.0
        for i in range(1, len(pts2)):
            p, c = pts2[i - 1], pts2[i]
            if p["a"] and c["a"]:
                aw *= c["a"] / p["a"]
            if p["u"] and c["u"]:
                uw *= c["u"] / p["u"]
            if c["g"] is not None:
                gw *= (1 + c["g"] / 100.0)
        acc_gap = abs((prod["total_return_pct"] / 100.0) - (aw - 1.0))
        prod_total = prow["total"] or 0.0
        unit_total = (uw - 1.0) * 100
        acc_total = (aw - 1.0) * 100
        d_unit = prod_total - unit_total
        d_acc = prod_total - acc_total
        # 被 split 启发式丢弃的观测：区分“真实涨跌被误删”与“真拆分”
        split_days = [x for x in drop_detail if x["kind"] == "split_unproven"]
        real_moves, genuine_splits = [], []
        for x in split_days:
            if not x["u"] or not x["prev_u"]:
                continue
            lvl = (x["u"] / x["prev_u"] - 1.0) * 100
            g = x["g"]
            rec_x = dict(x)
            rec_x["level_pct"] = round(lvl, 4)
            # 供应商 growth 与净值水平变化一致 => 数据源把它记成真实涨跌，不是拆分
            if g is not None and abs(g - lvl) <= max(0.15, 0.1 * abs(lvl)):
                real_moves.append(rec_x)
            else:
                genuine_splits.append(rec_x)
        # growth 到底跟 unit 走还是跟 acc 走：逐日比对（分布/折算会让 unit 与 acc 分叉）
        div_days = []
        for i in range(1, len(pts2)):
            pv, cv = pts2[i - 1], pts2[i]
            g = cv["g"]
            if g is None or not pv["u"] or not cv["u"] or not pv["a"] or not cv["a"]:
                continue
            ru = (cv["u"] / pv["u"] - 1.0) * 100
            ra = (cv["a"] / pv["a"] - 1.0) * 100
            if abs(ru - g) > 0.3 and abs(ra - g) <= 0.1:
                div_days.append({"d": cv["d"], "unit_ret_pct": round(ru, 4),
                                 "acc_ret_pct": round(ra, 4), "growth": g,
                                 "div_implied": round((ru - g) / 100.0 * pv["u"], 6)})
        base_d = win["anchor"]["d"] if win["anchor"] else (win["rows"][0]["d"] if win["rows"] else None)
        edge_gap = None
        if rpts and base_d:
            edge_gap = (date.fromisoformat(rpts[0]["d"]) - date.fromisoformat(base_d)).days
        basis_part = (gw - 1.0) * 100 - unit_total      # growth 链 - unit 链
        recon_part = prod_total - (gw - 1.0) * 100      # prod - growth 链（重构日贡献）
        material = (abs(prod_total - (v1["total"] or 0)) > 0.05
                    or abs((prow["annual"] or 0) - (v1["annual"] or 0)) > 0.0005
                    or abs((prow["vol"] or 0) - (v1["vol"] or 0)) > 0.0002
                    or abs(abs(prow["mdd"] or 0) - abs(v1["mdd"] or 0)) > 0.0002
                    or any((rel(v1[m], prow[m], m) > 0.02) for m in ("sharpe", "sortino", "calmar")
                           if v1[m] is not None and prow[m] is not None))
        if resid > TOL:
            label, detail = "unexplained", "replay_mismatch"
        elif real_moves:
            label, detail = "gap_splice", "split_drop_real_move"
        elif genuine_splits and abs(d_unit) > 0.05:
            label, detail = "gap_splice", "split_drop_genuine"
        elif abs(d_unit) > 0.05:
            # 把 dU 拆成两段：growth 链 vs 净值链（口径差） + prod vs growth 链（重构图）
            if abs(basis_part) >= abs(recon_part):
                label = "basis_chain_vs_accnav"
                detail = ("ref_unit_chain_missing_distribution" if div_days
                          else "growth_rounding_vs_nav")
            elif abs(recon_part) > 0.05:
                label, detail = "gap_splice", "reconstructed_from_level"
            elif div_days:
                label, detail = "basis_chain_vs_accnav", "ref_unit_chain_missing_distribution"
            else:
                label, detail = "unexplained", "no_mechanism_matched"
        elif edge_gap is not None and edge_gap > 5:
            label, detail = "sample_edges", "ref_window_starts_earlier"
        elif material:
            label, detail = "basis_chain_vs_accnav", "growth_rounding_vs_nav"
        else:
            label, detail = "aligned", "within_rounding_floor"
        attr_count[label] = attr_count.get(label, 0) + 1
        detail_count[detail] = detail_count.get(detail, 0) + 1
        for k, v in deltas.items():
            if v > 1e-9:
                mech_count[k] = mech_count.get(k, 0) + 1

        rec = {
            "fcode": fcode, "stratum": stratum, "status": "ok",
            "prod": {k: (None if v is None else round(float(v), 12)) for k, v in prow.items()},
            "ref": {k: (None if v is None else round(float(v), 12)) for k, v in v1.items()},
            "ref_raw_rf0_sqrt252": {k: (None if r0.get(k) is None else round(float(r0[k]), 12)) for k in METRICS},
            "diff_ref": {k: (None if v is None else float(v)) for k, v in d1.items()},
            "diff_ref_raw": {k: (None if v is None else float(v)) for k, v in d0.items()},
            "diff_replay": {k: (None if v is None else float(v)) for k, v in d4.items()},
            "max_abs_replay": resid,
            "attribution": label,
            "mechanism_delta_pct": {k: round(v * 100, 9) for k, v in deltas.items()},
            "n_obs": len(pret), "prod_n_obs": prod["n_obs"],
            "span_days": pspan, "ref_span_days": span_ref,
            "recon": recon, "dropped": dropped, "event_rows": evrows,
            "dropped_days": drop_detail,
            "split_drop_real_move_pp": round(sum(x["level_pct"] for x in real_moves), 6),
            "recon_days": recon_detail,
            "n_unit_acc_divergence_days": len(div_days),
            "unit_acc_divergence_days": div_days[:8],
            "d_growth_pp": round(recon_part, 6),
            "basis_part_pp": round(basis_part, 6),
            "attribution_detail": detail,
            "prod_basis": prod["return_basis"], "prod_basis_quality": prod["basis_quality"],
            "caps": {k: int(prod.get(k + "_cap_hit") or 0) for k in ("sharpe", "sortino", "calmar")},
            "acc_chain_total_pct": round((aw - 1.0) * 100, 9),
            "growth_chain_total_pct": round((gw - 1.0) * 100, 9),
            "unit_chain_total_pct": round((uw - 1.0) * 100, 9),
            "acc_identity_gap_pp": round(acc_gap * 100, 9),
            "edge": {"anchor": win["anchor"]["d"] if win["anchor"] else None,
                     "first_row": win["rows"][0]["d"] if win["rows"] else None,
                     "ref_first": rpts[0]["d"] if rpts else None,
                     "prod_start": prod["start_date"], "prod_end": prod["end_date"]},
        }
        rows_out.append(rec)
        top_pool.append((abs((v1["total"] or 0) - (prow["total"] or 0)), fcode, rec))
        if label == "unexplained":
            unexplained.append({"fcode": fcode, "resid": resid,
                                "diff_replay": rec["diff_replay"], "prod": rec["prod"],
                                "ref": rec["ref"]})
        if real_moves:
            ungoverned.append({"fcode": fcode, "kind": "split_drop_real_move",
                               "days": real_moves,
                               "impact_pp_sum": round(sum(x["level_pct"] for x in real_moves), 4),
                               "prod_total_pct": prod["total_return_pct"],
                               "unit_chain_total_pct": round(unit_total, 4)})
        if acc_gap * 100 > 0.5:
            ungoverned.append({"fcode": fcode, "kind": "acc_identity_gap",
                               "gap_pp": round(acc_gap * 100, 4),
                               "prod_total_pct": prod["total_return_pct"],
                               "acc_chain_total_pct": round((aw - 1.0) * 100, 4),
                               "basis": prod["return_basis"]})
        if any(rec["caps"].values()):
            ungoverned.append({"fcode": fcode, "kind": "cap_hit", "caps": rec["caps"],
                               "raw_vs_capped": {k: prod.get(k) for k in ("sharpe", "sortino", "calmar")}})

    # ---------------- 逐日对齐：差异最大 10 只
    top_pool.sort(key=lambda x: -x[0])
    top10 = []
    for _, fcode, rec in top_pool[:10]:
        rows = load_rows(conn, fcode)
        ps = prod_series(rows)
        win = prod_window(ps)
        events = prod_events(conn, fcode, ps[0]["d"], AO)
        pret, pdates, pbase, recon, dropped, evrows, drop_detail, recon_detail = prod_returns(win, events)
        pts2 = ([win["anchor"]] if win["anchor"] is not None else []) + win["rows"]
        rmap = {}
        for i in range(1, len(pts2)):
            p, c = pts2[i - 1], pts2[i]
            if not p["u"] or not c["u"]:
                continue
            div, split = 0.0, 1.0
            for day, (d, sp) in events.items():
                if p["d"] < day <= c["d"]:
                    div += d
                    split *= sp
            rmap[c["d"]] = (c["u"] * split + div) / p["u"] - 1.0
        pmap = dict(zip(pdates, pret))
        crow = {r["d"]: r for r in ps}
        cr = cp = 1.0
        first = None
        divdays = []
        for d in sorted(pmap):
            rv = rmap.get(d)
            if rv is None:
                continue
            cr *= (1 + rv)
            cp *= (1 + pmap[d])
            if abs(cr - cp) > 1e-6 and first is None:
                first = d
            if abs(rv - pmap[d]) > 1e-9:
                r = crow.get(d, {})
                divdays.append({
                    "d": d, "unit": r.get("u"), "acc": r.get("a"), "growth": r.get("g"),
                    "ev": r.get("ev"), "ref_ret_pct": round(rv * 100, 9),
                    "prod_ret_pct": round(pmap[d] * 100, 9),
                    "delta_pct": round((rv - pmap[d]) * 100, 9),
                    "event": events.get(d),
                })
        top10.append({"fcode": fcode, "prod_total": rec["prod"]["total"],
                      "ref_total": rec["ref"]["total"],
                      "diff_pct": round((rec["ref"]["total"] or 0) - (rec["prod"]["total"] or 0), 9),
                      "first_divergence": first,
                      "n_divergent_days": len(divdays),
                      "first_day_detail": next((x for x in divdays if x["d"] == first), None),
                      "top_divergent_days": sorted(divdays, key=lambda x: -abs(x["delta_pct"]))[:5],
                      "cum_ref_end": round((cr - 1) * 100, 9), "cum_prod_end": round((cp - 1) * 100, 9)})

    # ---------------- 跨基金同日验证（同日同向大幅移动 = 市场行情，非拆分）
    from collections import defaultdict
    by_day = defaultdict(list)
    for r0_ in rows_out:
        if r0_.get("status") != "ok":
            continue
        for x in (r0_.get("dropped_days") or []):
            if x.get("kind") == "split_unproven" and x.get("prev_u") and x.get("u"):
                by_day[x["d"]].append((r0_["fcode"], round((x["u"] / x["prev_u"] - 1.0) * 100, 4)))
    corroborated = {d: v for d, v in by_day.items() if len(v) >= 2}
    for r0_ in rows_out:
        if r0_.get("status") != "ok":
            continue
        marks = []
        for x in (r0_.get("dropped_days") or []):
            if x["d"] in corroborated:
                marks.append({"d": x["d"], "n_funds_same_day": len(corroborated[x["d"]])})
        r0_["split_drop_corroborated"] = marks

    # ---------------- 统计
    def stats(pairs):
        if not pairs:
            return {"n": 0}
        ab = sorted(p[0] for p in pairs)
        rl = sorted(p[1] for p in pairs if p[1] != float("inf"))
        pickq = lambda xs, q: xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))] if xs else None
        return {"n": len(pairs), "abs_p50": pickq(ab, .5), "abs_p90": pickq(ab, .9),
                "abs_max": ab[-1], "rel_p50": pickq(rl, .5), "rel_p90": pickq(rl, .9),
                "rel_max": rl[-1] if rl else None, "n_inf_rel": len(pairs) - len(rl)}

    n_ok = sum(1 for r in rows_out if r.get("status") == "ok")
    n_match = sum(1 for r in rows_out if r.get("max_abs_replay", 1) <= TOL)
    out = {
        "meta": {"as_of": AO, "period_days": PERIOD, "contract": CONTRACT,
                 "rf": RF, "mar": MAR, "trading_days": TD, "annual_basis": BASIS,
                 "caps": CAPS, "gap_cap": GAP_CAP, "tolerance": TOL,
                 "seed": 620, "start": START,
                 "db": "fundana.db (mode=ro)", "ref_module": "fundana/metrics/refcalc.py"},
        "strata": {"primary_365_pool": len(prim), "sortino_cap_pool": len(caps),
                   "short_pool": len(short),
                   "picked": {s: sum(1 for x in sample if x[0] == s) for s in
                              ("primary_365", "sortino_cap", "short_debt", "primary_365_topup")},
                   "short_style_codes": [r["style_code"] for r in q(
                       "SELECT DISTINCT style_code FROM fund_style WHERE style_code LIKE '%short%'")],
                   "type_group_note": "fund.type_group 全库只有 'bond'，无 'short_bond'；短债用 fund_style.style_code LIKE '%short%'"},
        "summary": {"n_sampled": len(sample), "n_ok": n_ok,
                    "n_replay_match_1e-9": n_match,
                    "n_replay_mismatch": n_ok - n_match,
                    "n_unexplained": len(unexplained),
                    "n_ungoverned": len(ungoverned)},
        "metrics": {
            "note": "rel = |a-b| / max(|a|,|b|)；分母低于地板只报 abs；mdd 一律取 |x|",
            "ref_aligned_vs_prod": {m: stats(per_metric_diffs[m]["v0"]) for m in METRICS},
            "replay_vs_prod": {m: stats(per_metric_diffs[m]["v4"]) for m in METRICS},
        },
        "attribution": attr_count,
        "attribution_detail": detail_count,
        "mechanism_hits": mech_count,
        "split_drop_days": {"n_days": sum(len(v) for v in by_day.values()),
                            "n_days_corroborated_market": sum(len(v) for v in corroborated.values()),
                            "corroborated": {d: v for d, v in sorted(corroborated.items())}},
        "unexplained": unexplained,
        "ungoverned": ungoverned,
        "top10_divergence": top10,
        "funds": rows_out,
    }
    json.dump(out, sys.stdout, ensure_ascii=True, sort_keys=False)
    log("done", len(rows_out))


if __name__ == "__main__":
    main()
