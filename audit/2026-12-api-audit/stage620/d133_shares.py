# -*- coding: utf-8 -*-
"""D-133 第一轮证据核验：份额族（fund_share_class.family_id）能否当作"同一只基金"合并。

只读：file:/app/var/db/fundana.db?mode=ro
运行：docker exec -i fundana-api python - < d133_shares.py > d133_raw.json
（输出 ensure_ascii=True：Windows 下 docker exec 管道按 GBK 转码会毁中文，落盘后转 UTF-8）

三个口径：
  r_unit   : unit_nav 逐日 pct_change（任务书判据口径；分红/拆分日会断）
  r_growth : fund_nav_daily.growth_pct 日增长率（复权口径，项目收益链用这个）
  gap_pp   : 共同窗口内两条复权收益链的累计差（百分点）
  r_clean  : 剔除"净值序列有缺陷"的成员后重算的 r_growth —— 用来区分
             "合并错了" 与 "数据坏了"（冻结净值 / 单日跳变 / 长期无更新）
"""
import sys, json, sqlite3, random, math, time, re, datetime

DB = "file:/app/var/db/fundana.db?mode=ro"
T0 = time.time()
BUDGET = 140.0
MIN_DAYS = 60
WINDOW = 250
RNG = random.Random(20261214)
GAP_PP = 1.5
SPIKE_PP = 3.0
FROZEN_DAYS = 5
STALE_DAYS = 15

conn = sqlite3.connect(DB, uri=True)
conn.row_factory = sqlite3.Row

def q(sql, args=()):
    return conn.execute(sql, args).fetchall()

def log(*a):
    print(*a, file=sys.stderr)

as_of = q("SELECT MAX(nav_date) d FROM fund_nav_daily")[0]["d"]
as_of_dt = datetime.date(*map(int, as_of.split("-")))

# ---------------------------------------------------------------- 1. 现状
fund_total = q("SELECT COUNT(*) c FROM fund")[0]["c"]
sc_total = q("SELECT COUNT(*) c FROM fund_share_class")[0]["c"]
fam_total = q("SELECT COUNT(*) c FROM fund_family")[0]["c"]
sc_fam = q("SELECT COUNT(DISTINCT family_id) c FROM fund_share_class WHERE family_id IS NOT NULL")[0]["c"]
missing_sc = q("SELECT COUNT(*) c FROM fund f WHERE NOT EXISTS"
               " (SELECT 1 FROM fund_share_class s WHERE s.fcode=f.fcode)")[0]["c"]
orphan_sc = q("SELECT COUNT(*) c FROM fund_share_class s WHERE NOT EXISTS"
              " (SELECT 1 FROM fund f WHERE f.fcode=s.fcode)")[0]["c"]
sizes = {int(r["n"]): int(r["c"]) for r in q(
    "SELECT member_count n, COUNT(*) c FROM fund_family GROUP BY member_count")}
singleton = sizes.get(1, 0)
mismatch = q("SELECT COUNT(*) c FROM (SELECT f.family_id, f.member_count,"
             " (SELECT COUNT(*) FROM fund_share_class s WHERE s.family_id=f.family_id) real_n"
             " FROM fund_family f) WHERE member_count<>real_n")[0]["c"]

_all_fams = q("SELECT family_id, canonical_name FROM fund_family")
name_defects = {}
for label, pat in (("base_trailing_letter", r"[A-Z]$"), ("contains_slash", r"/"),
                   ("contains_houduan", r"后端"), ("contains_month", r"\d+\s*个月"),
                   ("contains_legal_tail", r"证券投资基金"), ("contains_fenji", r"分级")):
    hit = [r["family_id"] for r in _all_fams if re.search(pat, r["canonical_name"] or "")]
    name_defects[label] = {"families": len(hit), "examples": hit[:4]}

letters = {str(r["k"] if r["k"] is not None else "NULL"): int(r["c"]) for r in q(
    "SELECT class_letter k, COUNT(*) c FROM fund_share_class GROUP BY class_letter ORDER BY c DESC")}
numeric_letter = q("SELECT s.fcode, s.class_letter, f.name FROM fund_share_class s"
                   " JOIN fund f ON f.fcode=s.fcode"
                   " WHERE s.class_letter GLOB '[0-9]' LIMIT 4")
fam_keyed_by_code = q("SELECT COUNT(*) c FROM fund_family f WHERE EXISTS"
                      " (SELECT 1 FROM fund x WHERE x.fcode=f.family_id)")[0]["c"]
dup_names = q("SELECT family_id, name, COUNT(*) c FROM fund f JOIN fund_share_class s"
              " ON s.fcode=f.fcode GROUP BY family_id, name HAVING c>1 LIMIT 4")
mix_type = q("SELECT s.family_id, COUNT(DISTINCT f.type_group) g FROM fund_share_class s"
             " JOIN fund f ON f.fcode=s.fcode GROUP BY s.family_id HAVING g>1 LIMIT 4")
bad_primary = q("SELECT family_id, SUM(is_primary) p, COUNT(*) n FROM fund_share_class"
                " GROUP BY family_id HAVING p<>1 LIMIT 4")

inventory = {
    "as_of_nav": as_of, "fund_rows": fund_total, "share_class_rows": sc_total,
    "fund_family_rows": fam_total, "distinct_family_in_share_class": sc_fam,
    "funds_without_share_class": missing_sc, "share_class_orphans": orphan_sc,
    "singleton_families": singleton,
    "singleton_share_pct": round(100.0 * singleton / fam_total, 2) if fam_total else None,
    "multi_member_families": fam_total - singleton,
    "size_distribution": {str(k): v for k, v in sorted(sizes.items())},
    "member_count_mismatch_families": mismatch,
    "class_letter_counts": letters,
    "numeric_class_letter_examples": [dict(r) for r in numeric_letter],
    "families_keyed_by_fcode": fam_keyed_by_code,
    "name_rule_defects": name_defects,
    "dup_full_names_in_family": [dict(r) for r in dup_names],
    "mixed_type_group_families": [dict(r) for r in mix_type],
    "bad_primary_families": [dict(r) for r in bad_primary],
}

# ---------------------------------------------------------------- 序列缓存
_cache = {}
def load_series(fcode):
    if fcode in _cache:
        return _cache[fcode]
    rows = q("SELECT nav_date, unit_nav, growth_pct FROM fund_nav_daily WHERE fcode=?"
             " AND unit_nav IS NOT NULL AND unit_nav>0 ORDER BY nav_date DESC LIMIT 420", (fcode,))
    u, g, prev, last = {}, {}, None, None
    for r in reversed(rows):
        v = float(r["unit_nav"])
        last = r["nav_date"]
        if prev and prev > 0:
            u[r["nav_date"]] = v / prev - 1.0
            if r["growth_pct"] is not None:
                g[r["nav_date"]] = float(r["growth_pct"]) / 100.0
        prev = v
    _cache[fcode] = (u, g, last)
    return _cache[fcode]

def pearson(xs, ys):
    n = len(xs)
    if n < MIN_DAYS:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = syy = sxy = 0.0
    for x, y in zip(xs, ys):
        dx, dy = x - mx, y - my
        sxx += dx * dx; syy += dy * dy; sxy += dx * dy
    if sxx <= 0 or syy <= 0:
        return None
    return sxy / math.sqrt(sxx * syy)

def chain(xs):
    p = 1.0
    for x in xs:
        p *= (1.0 + x)
    return p

def pair_stats(a, b):
    ua, ga, _ = load_series(a)
    ub, gb, _ = load_series(b)
    cu = sorted(set(ua) & set(ub))[-WINDOW:]
    cg = sorted(set(ga) & set(gb))[-WINDOW:]
    if len(cu) < MIN_DAYS:
        return None
    ru = pearson([ua[d] for d in cu], [ub[d] for d in cu])
    rg = pearson([ga[d] for d in cg], [gb[d] for d in cg]) if len(cg) >= MIN_DAYS else None
    gap = None
    if len(cg) >= MIN_DAYS:
        gap = round((chain([ga[d] for d in cg]) - chain([gb[d] for d in cg])) * 100.0, 3)
    return {"a": a, "b": b, "days": len(cu), "days_growth": len(cg),
            "r_unit": None if ru is None else round(ru, 6),
            "r_growth": None if rg is None else round(rg, 6),
            "gap_pp": gap}

def family_pairs(codes):
    out = []
    for i in range(len(codes)):
        for j in range(i + 1, len(codes)):
            s = pair_stats(codes[i], codes[j])
            if s is not None:
                out.append(s)
    return out

def summarize_pairs(pairs):
    ru = [p["r_unit"] for p in pairs if p["r_unit"] is not None]
    rg = [p["r_growth"] for p in pairs if p["r_growth"] is not None]
    gaps = [abs(p["gap_pp"]) for p in pairs if p["gap_pp"] is not None]
    return {
        "n_pairs": len(pairs),
        "min_r_unit": None if not ru else round(min(ru), 6),
        "min_r_growth": None if not rg else round(min(rg), 6),
        "max_abs_gap_pp": None if not gaps else round(max(gaps), 3),
        "fail_unit": sum(1 for x in ru if x < 0.98),
        "fail_growth": sum(1 for x in rg if x < 0.98),
        "fail_growth_and_gap": sum(1 for p in pairs if p["r_growth"] is not None
                                   and p["r_growth"] < 0.98
                                   and p["gap_pp"] is not None and abs(p["gap_pp"]) > GAP_PP),
    }

def member_quality(fcode, sibling_growth, dates):
    """返回 (flags, detail)。sibling_growth: {date: [growth...]} 用于判"同一天别人在动、它在0"。"""
    u, g, last = load_series(fcode)
    flags = []
    frozen = 0
    for d in dates:
        gv = g.get(d)
        if gv is None:
            continue
        if abs(gv) < 1e-9:
            others = sibling_growth.get(d) or []
            if any(abs(o) > 0.0002 for o in others):
                frozen += 1
    if frozen >= FROZEN_DAYS:
        flags.append("frozen_nav")
    spikes = [d for d, v in g.items() if abs(v) > SPIKE_PP / 100.0]
    if spikes:
        flags.append("growth_spike")
    stale = None
    if last:
        stale = (as_of_dt - datetime.date(*map(int, last.split("-")))).days
        if stale > STALE_DAYS:
            flags.append("stale_nav")
    return flags, {"frozen_days": frozen, "spike_days": len(spikes),
                   "spike_examples": spikes[:3], "stale_days": stale}

def family_detail(fid):
    mem = q("SELECT s.fcode, s.class_letter, s.is_primary, f.name, f.type_group, f.estab_date,"
            " f.company_name, p.mgr_fee_pct, p.trust_fee_pct, p.sales_fee_pct,"
            " p.recurring_fee_pct, p.asset_scale_billion, p.share_scale_billion"
            " FROM fund_share_class s JOIN fund f ON f.fcode=s.fcode"
            " LEFT JOIN fund_profile p ON p.fcode=s.fcode"
            " WHERE s.family_id=? ORDER BY s.fcode", (fid,))
    members = [dict(r) for r in mem]
    codes = [m["fcode"] for m in members]
    pairs = family_pairs(codes) if len(codes) > 1 else []
    # 成员质量
    gmap = {}
    for c in codes:
        _, g, _ = load_series(c)
        gmap[c] = g
    common = sorted(set.intersection(*[set(g) for g in gmap.values()]))[-WINDOW:] if gmap else []
    sibling = {}
    for d in common:
        sibling[d] = [gmap[c][d] for c in codes if d in gmap[c]]
    bad = {}
    for m in members:
        flags, det = member_quality(m["fcode"], sibling, common)
        m["quality_flags"] = flags
        m["quality"] = det
        if flags:
            bad[m["fcode"]] = flags
    clean_codes = [c for c in codes if c not in bad]
    clean_pairs = family_pairs(clean_codes) if len(clean_codes) > 1 else []
    fees = sorted({m["recurring_fee_pct"] for m in members if m["recurring_fee_pct"] is not None})
    mgrs = sorted({m["mgr_fee_pct"] for m in members if m["mgr_fee_pct"] is not None})
    letters_ = [m["class_letter"] for m in members]
    out = {"family_id": fid, "n": len(members), "members": members,
           "pairs": pairs, "clean_pairs": clean_pairs,
           "clean_codes": clean_codes,
           "recurring_fees": fees, "mgr_fees": mgrs,
           "mgr_fee_conflict": len(mgrs) > 1,
           "same_fee_diff_letter": (len(fees) == 1 and len({l for l in letters_ if l}) > 1),
           "type_groups": sorted({m["type_group"] for m in members if m["type_group"]})}
    out.update(summarize_pairs(pairs))
    out.update({"clean_" + k: v for k, v in summarize_pairs(clean_pairs).items()})
    return out

# ---------------------------------------------------------------- 2. 抽样 30 族
multi_ids = [r["family_id"] for r in q(
    "SELECT family_id FROM fund_family WHERE member_count>1 ORDER BY family_id")]
top10 = [r["family_id"] for r in q(
    "SELECT family_id FROM fund_family WHERE member_count>1 ORDER BY member_count DESC, family_id LIMIT 10")]
rest = [f for f in multi_ids if f not in set(top10)]
rnd20 = sorted(RNG.sample(rest, min(20, len(rest))))
sample_ids = top10 + rnd20
log("sample", len(sample_ids), "multi", len(multi_ids))

sample = []
for fid in sample_ids:
    if time.time() - T0 > BUDGET - 30:
        log("budget stop sample"); break
    d = family_detail(fid)
    d["pick"] = "top10" if fid in set(top10) else "random"
    sample.append(d)

# ---------------------------------------------------------------- 3. 全量扫描
full = {"scanned_families": 0, "scanned_members": 0, "pairs": 0,
        "families_assessed": 0, "families_no_data": 0,
        "fam_fail_unit": 0, "fam_fail_growth": 0, "fam_fail_both_gap": 0,
        "fam_fail_growth_fixed_by_clean": 0, "fam_fail_growth_still_after_clean": 0,
        "pairs_fail_unit": 0, "pairs_fail_growth": 0, "pairs_fail_growth_and_gap": 0,
        "families_with_quality_flag": 0, "members_with_quality_flag": 0,
        "flag_counts": {}, "mgr_fee_conflict_families": 0, "fenji_families": 0,
        "fam_divergent": 0, "fam_same_fee_diff_letter": 0,
        "min_r_growth_hist": {}, "examples": [], "clean_examples": [], "complete": False}
fam_rows = q("SELECT family_id FROM fund_family WHERE member_count>1"
             " ORDER BY member_count DESC, family_id")
scanned_codes = 0
for r in fam_rows:
    fid = r["family_id"]
    if scanned_codes > 9000 or time.time() - T0 > BUDGET - 12:
        break
    d = family_detail(fid)
    scanned_codes += d["n"]
    full["scanned_families"] += 1
    full["scanned_members"] += d["n"]
    full["pairs"] += d["n_pairs"]
    full["pairs_fail_unit"] += d["fail_unit"]
    full["pairs_fail_growth"] += d["fail_growth"]
    full["pairs_fail_growth_and_gap"] += d["fail_growth_and_gap"]
    if d["mgr_fee_conflict"]:
        full["mgr_fee_conflict_families"] += 1
    if re.search(r"分级", d["family_id"]):
        full["fenji_families"] += 1
    flagged = [m for m in d["members"] if m["quality_flags"]]
    if flagged:
        full["families_with_quality_flag"] += 1
        full["members_with_quality_flag"] += len(flagged)
        for m in flagged:
            for fl in m["quality_flags"]:
                full["flag_counts"][fl] = full["flag_counts"].get(fl, 0) + 1
    if d["n_pairs"] == 0:
        full["families_no_data"] += 1
        continue
    full["families_assessed"] += 1
    if d["min_r_unit"] is not None and d["min_r_unit"] < 0.98:
        full["fam_fail_unit"] += 1
    if d["min_r_growth"] is not None and d["min_r_growth"] < 0.98:
        full["fam_fail_growth"] += 1
        if d["clean_min_r_growth"] is not None and d["clean_min_r_growth"] >= 0.98:
            full["fam_fail_growth_fixed_by_clean"] += 1
        else:
            full["fam_fail_growth_still_after_clean"] += 1
            if len(full["clean_examples"]) < 12:
                full["clean_examples"].append({
                    "family_id": fid, "n": d["n"], "min_r_growth": d["min_r_growth"],
                    "clean_min_r_growth": d["clean_min_r_growth"],
                    "clean_codes": d["clean_codes"],
                    "max_abs_gap_pp": d["max_abs_gap_pp"],
                    "members": [{"fcode": m["fcode"], "name": m["name"],
                                 "letter": m["class_letter"], "mgr": m["mgr_fee_pct"],
                                 "rec": m["recurring_fee_pct"],
                                 "flags": m["quality_flags"]} for m in d["members"]]})
    if d["fail_growth_and_gap"]:
        full["fam_divergent"] += 1
    if d["same_fee_diff_letter"]:
        full["fam_same_fee_diff_letter"] += 1
    if d["fail_growth_and_gap"] and len(full["examples"]) < 12:
        full["examples"].append({
            "family_id": fid, "n": d["n"], "min_r_growth": d["min_r_growth"],
            "min_r_unit": d["min_r_unit"], "max_abs_gap_pp": d["max_abs_gap_pp"],
            "clean_min_r_growth": d["clean_min_r_growth"],
            "worst": sorted([p for p in d["pairs"] if p["r_growth"] is not None],
                            key=lambda p: p["r_growth"])[:3],
            "members": [{"fcode": m["fcode"], "name": m["name"], "letter": m["class_letter"],
                         "mgr": m["mgr_fee_pct"], "rec": m["recurring_fee_pct"],
                         "flags": m["quality_flags"]} for m in d["members"]]})
    if d["min_r_growth"] is not None:
        k = "%.1f" % round(min(d["min_r_growth"], 0.999), 1)
        full["min_r_growth_hist"][k] = full["min_r_growth_hist"].get(k, 0) + 1
full["complete"] = full["scanned_families"] >= len(fam_rows)

# ---------------------------------------------------------------- 4. 漏合并
def norm_base(name):
    s = (name or "").strip()
    s = re.sub(r"[（(]\s*后端(收费)?\s*[)）]", "", s)
    s = re.sub(r"(?:A/B|A/C|A/E)$", "", s)
    s = re.sub(r"[A-Z]$", "", s)
    s = re.sub(r"类$", "", s)
    return re.sub(r"\s+", "", s)

buckets = {}
for f in q("SELECT family_id, canonical_name, company_name, member_count FROM fund_family"):
    buckets.setdefault(((f["company_name"] or ""), norm_base(f["canonical_name"])), []).append(f)
split_candidates = []
for key, group in buckets.items():
    if len(group) > 1:
        split_candidates.append({"company": key[0], "norm_base": key[1],
                                 "families": [{"family_id": g["family_id"],
                                               "canonical_name": g["canonical_name"],
                                               "n": g["member_count"]} for g in group]})
split_candidates.sort(key=lambda x: -sum(f["n"] for f in x["families"]))
for cand in split_candidates[:8]:
    if time.time() - T0 > BUDGET - 6:
        break
    reps = [q("SELECT fcode FROM fund_share_class WHERE family_id=? ORDER BY fcode LIMIT 1",
              (g["family_id"],))[0]["fcode"] for g in cand["families"]]
    cand["cross_pairs"] = family_pairs(reps)

# ---------------------------------------------------------------- 5. 影响面
impact = {}
try:
    run = q("SELECT run_id FROM screen_run ORDER BY rowid DESC LIMIT 1")
    if run:
        rid = run[0]["run_id"]
        impact["run_id"] = rid
        impact["decisions_total"] = q(
            "SELECT COUNT(*) c FROM screen_decision WHERE run_id=?", (rid,))[0]["c"]
        impact["picks_total"] = q(
            "SELECT COUNT(*) c FROM screen_pick WHERE run_id=?", (rid,))[0]["c"]
        impact["pick_families_multi"] = q(
            "SELECT COUNT(*) c FROM (SELECT sc.family_id FROM screen_pick p"
            " JOIN fund_share_class sc ON sc.fcode=p.fcode WHERE p.run_id=?"
            " GROUP BY sc.family_id HAVING COUNT(*)>1)", (rid,))[0]["c"]
        impact["picks_family_dup_rows"] = q(
            "SELECT COALESCE(SUM(n),0) c FROM (SELECT COUNT(*) n FROM screen_pick p"
            " JOIN fund_share_class sc ON sc.fcode=p.fcode WHERE p.run_id=?"
            " GROUP BY sc.family_id HAVING COUNT(*)>1)", (rid,))[0]["c"]
        impact["decisions_reason_family"] = q(
            "SELECT COUNT(*) c FROM screen_decision WHERE run_id=?"
            " AND (reason_codes_json LIKE '%family_rep_lost%'"
            " OR reason_codes_json LIKE '%family_cap%')", (rid,))[0]["c"]
except Exception as e:
    impact["error"] = str(e)

# ---------------------------------------------------------------- 6. 结论
assessed = full["families_assessed"] or 1
div_ratio = full["fam_divergent"] / assessed
if div_ratio <= 0.02:
    choice = "可以合并（family rep 单列）"
elif div_ratio <= 0.10:
    choice = "只能用于去重展示，不得合并评分"
else:
    choice = "推断不可靠，需人工"
verdict = {
    "choice": choice,
    "divergent_family_ratio": round(div_ratio, 4),
    "numbers": {
        "families_total": fam_total,
        "multi_member_families": fam_total - singleton,
        "families_assessed": full["families_assessed"],
        "families_no_nav_overlap": full["families_no_data"],
        "families_r_growth_ge_098": full["families_assessed"] - full["fam_fail_growth"],
        "families_fail_unit_criterion": full["fam_fail_unit"],
        "families_fail_growth_criterion": full["fam_fail_growth"],
        "families_real_divergence": full["fam_divergent"],
        "pairs_fail_growth": full["pairs_fail_growth"],
        "pairs_fail_growth_with_gap_gt_1.5pp": full["pairs_fail_growth_and_gap"],
    },
    "conditions": [
        "代表份额必须先过净值质量闸门（frozen_nav / growth_spike / stale_nav 排除后取最低费率），"
        "否则该族不参与评分",
        "合并前修 family_id 三类缺陷：A/B 只剥 B（41 族含 '/'）、'(后端)' 独立成族（32 族）、"
        "清盘回填把 family_id 写成 fcode（445 族）",
        "T/I 等机构份额 mgmt fee 更低（0.09/0.18 vs 0.15/0.30），属可解释差异；"
        "但若按最低费率选代表，需先确认其可申购状态，不可让机构份额代表零售榜",
    ],
}

result = {
    "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
    "verdict": verdict,
    "db": DB, "elapsed_s": round(time.time() - T0, 1),
    "criteria": {"window_days": WINDOW, "min_days": MIN_DAYS, "gap_pp_threshold": GAP_PP,
                 "r_threshold": 0.98, "spike_pp": SPIKE_PP, "frozen_days": FROZEN_DAYS},
    "inventory": inventory,
    "sample": {"count": len(sample), "top10": top10, "random20": rnd20, "families": sample},
    "full_scan": full,
    "split_candidates": split_candidates[:8],
    "split_candidate_total": len(split_candidates),
    "impact": impact,
}
print(json.dumps(result, ensure_ascii=True, indent=1, default=str))
