"""债券基金表现榜（Stage 6.40，唯一正式名单）。

规则只使用可从公开净值稳定获得的数据：
* 同一截止日、完整三年窗口的复权总收益与最大回撤；
* API 分类字段 + 可核实基金合同基准 + 报告中的风格证据；
* 同一基金只保留一个按固定规则选出的代表份额；
* 入选 = 三年年化为正、达到同类中位数、且三年最大回撤不超过本类上限。
不再使用规模分档、固定费率线、经理任职、持仓披露深度、多项计票、动态分位、
公司配额、Top10/核心榜或候选分层。历史规则仍保留在 legacy 路径，不重写历史发布。

本模块只写当前 run 的 screen_decision/screen_pick/screen_run_input/screen_run。
"""
from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from .. import db, freshness, fundtypes, labels
from . import thresholds as T

STRATEGY = "performance_v1"
SCREEN_CONTRACT = "screen-bond-v13-performance-2026.12.22"
SCREEN_PROFILE = "bond_performance_v1"
FORMAL_BOARD = T.BOARD_STABLE  # 单一名单在既有发布结构中占正式榜位，UI/API 不再显示旧八榜

# 2025-12-31 季度快照（fund_metric_snapshot，1095 日、历史契约）按现行风格分组的
# 三年最大回撤回撤 p75，预先冻结。不是按当前入选人数反推。
MDD_CAP_DEC = {
    "bond_convertible": 0.1391,
    "bond_credit": 0.01838,
    "bond_index": 0.01383,
    "bond_primary_enhanced": 0.01660,
    "bond_pure": 0.01382,
    "bond_rate": 0.02301,
    "bond_secondary_enhanced": 0.06635,
    "bond_short": 0.00579,
    # 2025-12-31 快照无现金增强样本；按其风险位置预先取 2.00%（不放宽到高波动类）。
    "bond_cash_enhanced": 0.02000,
}
CALIBRATION_ASOF = "2025-12-31"
MIN_CATEGORY_N = 20
MIN_EFFECTIVE_YEARS_3Y = 2.90
# 0 = 仅保留有 3 年有效窗口者；这里仍要求窗口末期等于筛选截止日。
METRIC_END_MUST_EQUAL_ASOF = True

REASON_LABELS = {
    "performance_identity_quarantined": "基金身份隔离，不能进入比较",
    "performance_no_3y_metric": "没有可用的三年收益/回撤数值",
    "performance_window_incomplete": "三年窗口有效年数不足 2.9 年",
    "performance_metric_end_mismatch": "三年指标窗口截止日与筛选日不同",
    "performance_metric_flags": "净值曲线存在不可比旗标",
    "performance_return_not_primary": "三年收益不是主口径复权总收益",
    "performance_return_unconfirmed": "三年收益链存在未确认步骤",
    "performance_not_open_end": "定开/封闭产品不进入首版日常开放名单",
    "performance_exchange_traded": "场内交易产品不进入场外开放名单",
    "performance_institution_share": "机构专属份额不作为个人代表",
    "performance_style_unknown": "基金类型无法确认",
    "performance_category_too_small": "同类可评估样本不足 20 只",
    "performance_annual_non_positive": "三年年化不为正",
    "performance_annual_below_median": "三年年化低于同类中位数",
    "performance_mdd_above_cap": "三年最大回撤超过本类上限",
    "performance_family_representative_only": "同基金已有固定规则选出的代表份额",
    "selected": "入选",
    "not_selected": "未入选",
}


def _pct(value: Any) -> float | None:
    try:
        return None if value is None else round(float(value) * 100.0, 4)
    except (TypeError, ValueError):
        return None


def _dec(value: Any) -> float | None:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def _rows(conn, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    except Exception:                                        # noqa: BLE001
        return []


def _style_asof(conn, as_of: str) -> dict[str, str]:
    rows = _rows(conn,
        "SELECT h.fcode, h.style_code FROM fund_style_history h"
        " JOIN (SELECT fcode, MAX(as_of_date) AS d FROM fund_style_history"
        "       WHERE as_of_date<=? GROUP BY fcode) x"
        " ON x.fcode=h.fcode AND x.d=h.as_of_date", (as_of,))
    return {r["fcode"]: r["style_code"] for r in rows if r.get("style_code")}


def _share_letter(conn) -> dict[str, dict[str, Any]]:
    return {r["fcode"]: r for r in _rows(
        conn, "SELECT fcode, family_id, class_letter, is_primary FROM fund_share_class")}


def _is_open_end(c: dict[str, Any]) -> tuple[bool, str | None]:
    lock = str(c.get("lockup_type") or "").lower()
    if lock in ("periodic_open", "closed"):
        return False, "performance_not_open_end"
    ps = str(c.get("purchase_status") or "")
    name = str(c.get("name") or "").upper()
    code = str(c.get("fcode") or "")
    if ("场内" in ps or "ETF" in name or "LOF" in name
            or code.startswith(("15", "16", "18", "50", "51", "52", "56", "58"))):
        return False, "performance_exchange_traded"
    return True, None


def _metric_view(c: dict[str, Any], as_of: str) -> tuple[dict[str, Any] | None, list[str]]:
    m = (c.get("metrics") or {}).get(1095) or {}
    reasons: list[str] = []
    annual = _dec(m.get("annual_dec"))
    mdd = _dec(m.get("mdd_dec"))
    if annual is None or mdd is None:
        return None, ["performance_no_3y_metric"]
    years = _dec(m.get("years"))
    if years is None:
        n = _dec(m.get("n_obs"))
        years = (n / 252.0) if n else None
    if years is None or years < MIN_EFFECTIVE_YEARS_3Y:
        reasons.append("performance_window_incomplete")
    if METRIC_END_MUST_EQUAL_ASOF and str(m.get("end_date") or "")[:10] != as_of[:10]:
        reasons.append("performance_metric_end_mismatch")
    if c.get("metric_flags"):
        reasons.append("performance_metric_flags")
    basis_quality = str(m.get("basis_quality") or "")
    if basis_quality and basis_quality != "primary":
        reasons.append("performance_return_not_primary")
    try:
        unconfirmed = int(m.get("unconfirmed_steps") or 0)
    except (TypeError, ValueError):
        unconfirmed = 0
    if unconfirmed:
        reasons.append("performance_return_unconfirmed")
    if annual <= 0:
        # 负收益不当作数据不可用，保留数值进入规则比较；仅记录在规则失败。
        pass
    return {"annual": annual, "mdd": mdd, "years": years,
            "total_return_pct": _dec(m.get("total_return_pct")),
            "end_date": str(m.get("end_date") or "")[:10],
            "start_date": str(m.get("start_date") or "")[:10],
            "computed_at": m.get("computed_at"), "n_obs": m.get("n_obs"),
            "basis_quality": basis_quality, "unconfirmed_steps": unconfirmed}, reasons


def _preliminary(c: dict[str, Any], style: str, as_of: str, cls: dict[str, Any]) -> dict[str, Any]:
    reasons: list[str] = []
    if c.get("identity_status") != "ok":
        reasons.append("performance_identity_quarantined")
    letter = str((cls.get(c["fcode"]) or {}).get("class_letter") or "").upper()
    if letter in ("T", "I"):
        reasons.append("performance_institution_share")
    ok_open, reason_open = _is_open_end(c)
    if not ok_open and reason_open:
        reasons.append(reason_open)
    if style not in MDD_CAP_DEC:
        reasons.append("performance_style_unknown")
    mv, mreasons = _metric_view(c, as_of)
    reasons.extend(mreasons)
    return {"fcode": c["fcode"], "style": style, "reasons": list(dict.fromkeys(reasons)),
            "metric": mv, "class_letter": letter,
            "recurring_fee": c.get("recurring_fee_pct"),
            "family": c.get("family_id") or c["fcode"]}


def _rep_key(p: dict[str, Any]) -> tuple:
    """同基金代表规则：先看非机构、再看持续费可核验与更低者，最后代码。不看收益。"""
    rec = p.get("recurring_fee")
    try:
        fee = float(rec) if rec is not None else None
    except (TypeError, ValueError):
        fee = None
    return (p.get("class_letter") in ("T", "I"), fee is None, fee if fee is not None else 0.0,
            p["fcode"])


def evaluate_candidates(conn, cands: list[dict[str, Any]], as_of: str) -> dict[str, Any]:
    """对已载入候选做纯计算，返回逐只决策与汇总；不写数据库。"""
    hist_style = _style_asof(conn, as_of)
    cls = _share_letter(conn)
    prelim: dict[str, dict[str, Any]] = {}
    cby: dict[str, dict[str, Any]] = {}
    for c in cands:
        code = c["fcode"]
        cby[code] = c
        style = hist_style.get(code) or c.get("style_code") or "unknown"
        # 用 as-of 风格覆盖候选，供落库与冻结证据一致。
        c["style_code"] = style
        prelim[code] = _preliminary(c, style, as_of, cls)
    # 1) 同基金固定代表份额（先只看资料/窗口/类型资格，不按收益排序）
    by_family: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in prelim.values():
        if not p["reasons"]:
            by_family[p["family"]].append(p)
    for fam, members in by_family.items():
        if len(members) <= 1:
            continue
        keep = min(members, key=_rep_key)
        for p in members:
            if p is not keep:
                p["reasons"].append("performance_family_representative_only")
    reps = [p for p in prelim.values() if not p["reasons"]]
    evaluated_n = len(reps)
    # 2) 同类统计（所有通过数据的代表份额，含未入选者；不截断）
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in reps:
        groups[p["style"]].append(p)
    category_stats: dict[str, dict[str, Any]] = {}
    for style, members in groups.items():
        anns = sorted(float(p["metric"]["annual"]) for p in members)
        mdd = sorted(float(p["metric"]["mdd"]) for p in members)
        median = statistics.median(anns) if anns else None
        category_stats[style] = {
            "style_code": style, "style_label": labels.label_style(style),
            "n": len(members), "median_annual_3y": median,
            "median_annual_3y_pct": _pct(median),
            "mdd_cap": MDD_CAP_DEC.get(style), "mdd_cap_pct": _pct(MDD_CAP_DEC.get(style)),
            "eligible": len(members) >= MIN_CATEGORY_N,
        }
    # 3) 规则判定
    for p in reps:
        st = category_stats.get(p["style"]) or {}
        if not st.get("eligible") or st.get("median_annual_3y") is None:
            p["reasons"].append("performance_category_too_small")
            continue
        annual, mdd = float(p["metric"]["annual"]), float(p["metric"]["mdd"])
        med = float(st["median_annual_3y"])
        cap = float(MDD_CAP_DEC[p["style"]])
        if annual <= 0:
            p["reasons"].append("performance_annual_non_positive")
        if annual + 1e-15 < med:
            p["reasons"].append("performance_annual_below_median")
        if mdd > cap + 1e-15:
            p["reasons"].append("performance_mdd_above_cap")
    selected_pre = [p for p in reps if not p["reasons"]]
    selected_pre.sort(key=lambda p: (-float(p["metric"]["annual"]),
                                     float(p["metric"]["mdd"]), p["fcode"]))
    # 同类名次只在入选者中给出；列表由 API 显示同类名次，不用跨类名次作比较。
    cat_rank: Counter[str] = Counter()
    for p in selected_pre:
        cat_rank[p["style"]] += 1
        p["category_rank"] = cat_rank[p["style"]]
    selected_codes = {p["fcode"] for p in selected_pre}
    decisions: dict[str, dict[str, Any]] = {}
    for c in cands:
        code = c["fcode"]
        p = prelim[code]
        mv = p["metric"]
        st = category_stats.get(p["style"], {})
        reasons = list(p["reasons"])
        if mv is not None:
            annual, mdd = float(mv["annual"]), float(mv["mdd"])
            sc = {
                "strategy": STRATEGY,
                "screen_contract": SCREEN_CONTRACT,
                "annual_3y_pct": _pct(annual),
                "mdd_3y_pct": _pct(mdd),
                "annual_1y_pct": _pct((c.get("metrics") or {}).get(365, {}).get("annual_dec")),
                "total_return_3y_pct": (None if mv.get("total_return_pct") is None
                                        else round(float(mv["total_return_pct"]), 4)),
                "category_code": p["style"],
                "category_label": labels.label_style(p["style"]),
                "category_n": st.get("n"),
                "category_median_annual_3y_pct": st.get("median_annual_3y_pct"),
                "category_mdd_cap_pct": st.get("mdd_cap_pct"),
                "mdd_calibration_asof": CALIBRATION_ASOF,
                "category_rank": p.get("category_rank"),
                "eligible": not bool(p["reasons"]),
                "rank_score": round(annual * 100.0, 6),
                "formal_score": round(annual * 100.0, 6),
                "coverage": {
                    "is_full_3y": bool(mv["years"] >= MIN_EFFECTIVE_YEARS_3Y),
                    "effective_years_3y": round(float(mv["years"]), 4),
                    "coverage_ratio_3y": round(min(1.0, float(mv["years"]) / 3.0), 4),
                    "metric_end_date": mv["end_date"],
                    "metric_start_date": mv["start_date"],
                },
            }
            thresholds = {"performance": {
                "annual_3y": {"value": _pct(annual), "min": st.get("median_annual_3y_pct"),
                              "unit": "pct", "window": "3y", "pass": annual > 0 and annual + 1e-15 >= float(st.get("median_annual_3y") or 1e9),
                              "reason": None if annual > 0 and annual + 1e-15 >= float(st.get("median_annual_3y") or 1e9) else "below_min"},
                "annual_3y_positive": {"value": _pct(annual), "min": 0.0, "unit": "pct",
                                        "pass": annual > 0, "reason": None if annual > 0 else "below_min"},
                "mdd_3y": {"value": _pct(mdd), "max": st.get("mdd_cap_pct"), "unit": "pct",
                           "window": "3y", "pass": mdd <= float(MDD_CAP_DEC.get(p["style"], -1)) + 1e-15,
                           "reason": None if mdd <= float(MDD_CAP_DEC.get(p["style"], -1)) + 1e-15 else "above_max"},
                "_meta": {"rule": "performance_v1: positive annual, >= category median, mdd <= frozen p75",
                          "category_n": st.get("n"), "category_median_annual_3y_pct": st.get("median_annual_3y_pct"),
                          "mdd_cap_pct": st.get("mdd_cap_pct"), "calibration_asof": CALIBRATION_ASOF},
            }}
        else:
            sc = {"strategy": STRATEGY, "screen_contract": SCREEN_CONTRACT,
                  "eligible": False, "category_code": p["style"],
                  "category_label": labels.label_style(p["style"])}
            thresholds = {}
        decisions[code] = {
            "style_code": p["style"],
            "passed": 1 if code in selected_codes else 0,
            "layer_reached": "selected" if code in selected_codes else
                             ("not_selected" if not p["reasons"] else "excluded"),
            "reasons": reasons,
            "scores": sc, "thresholds": thresholds,
            "confidence": 100.0 if not p["reasons"] else None,
            "confidence_scope": "data_quality_score" if not p["reasons"] else None,
            "confidence_available": 1 if not p["reasons"] else 0,
            "confidence_unavailable_reason": None if not p["reasons"] else "excluded_before_scoring",
            "data_flags": {"metric_end_date": mv.get("end_date") if mv else None,
                           "metric_as_of": as_of, "window_years": mv.get("years") if mv else None},
        }
    picks = [dict(decisions[code], fcode=code,
                  scores=decisions[code]["scores"]) for code in
             [p["fcode"] for p in selected_pre]]
    return {"decisions": decisions, "picks": picks, "category_stats": category_stats,
            "preliminary": prelim, "selected_codes": selected_codes,
            "reps_n": len(reps), "evaluated_n": evaluated_n}


def _diff_doc(conn, run_id: str, prev_run: str | None, selected: list[str]) -> dict[str, Any]:
    prev: list[str] = []
    if prev_run:
        try:
            prev = [r["fcode"] for r in conn.execute(
                "SELECT fcode FROM screen_pick WHERE run_id=? AND board=? ORDER BY rank",
                (prev_run, FORMAL_BOARD)).fetchall()]
        except Exception:                                    # noqa: BLE001
            prev = []
    cur = set(selected); old = set(prev)
    return {"run_id": run_id, "prev_run_id": prev_run,
            "boards": {FORMAL_BOARD: {"n": len(cur), "prev_n": len(old),
                                       "kept": len(cur & old),
                                       "added": sorted(cur - old),
                                       "removed": sorted(old - cur)}},
            "dropped": []}


def run_performance_screen(conn, cfg, run_id: str, business_date: str,
                           formula_contract: str, batch_id: str | None = None,
                           ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    # 延迟导入：engine 的调度入口会导入本模块，避免循环初始化。
    from . import engine as eng

    types = fundtypes.resolve(cfg=cfg)
    universe = set(ctx["included"]) if ctx and ctx.get("included") else None
    freeze_as_of = ctx.get("nav_as_of") if ctx else None
    fresh = freshness.assess(conn, business_date=business_date, types=types,
                             formula_contract=formula_contract,
                             universe=universe, freeze_as_of=freeze_as_of)
    as_of = fresh.get("as_of") or business_date
    fresh["universe_source"] = "run_context" if ctx else "fund_table"
    fresh["frozen_as_of"] = freeze_as_of
    pit_meta: dict[str, Any] = {}
    pit_mode = str(cfg.get("screen", "pit_mode", default="auto") or "auto")
    cands = eng._load_candidates(conn, business_date, formula_contract, types, as_of=as_of,
                                 universe=universe, pit_mode=pit_mode, pit_out=pit_meta)
    calc = evaluate_candidates(conn, cands, as_of)
    decisions = calc["decisions"]
    picks = calc["picks"]
    # 单一名单：先按年化收益降序赋总序号；category_rank 已在 scores 中保留。
    pick_items = []
    for idx, item in enumerate(picks, start=1):
        d = decisions[item["fcode"]]
        pick_items.append({"fcode": item["fcode"], "rank": idx, **d})
    picks_doc = {FORMAL_BOARD: pick_items, "_dropped": [],
                 "_meta": {"strategy": STRATEGY, "screen_contract": SCREEN_CONTRACT}}
    # 与 legacy 共用落库/输入快照路径，然后纠正 screen_run 身份与计数。
    prev_run = None
    try:
        pub = conn.execute("SELECT run_id FROM publication WHERE status='committed'"
                           " ORDER BY generation DESC LIMIT 1").fetchone()
        prev_run = pub["run_id"] if pub and pub["run_id"] != run_id else None
    except Exception:                                        # noqa: BLE001
        prev_run = None
    diff = _diff_doc(conn, run_id, prev_run, [p["fcode"] for p in pick_items])
    diff_path = None
    try:
        out_dir = Path(cfg.report_root) / "screen" / run_id
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / "board_diff.json"
        path.write_text(json.dumps(diff, ensure_ascii=False, indent=2), encoding="utf-8")
        diff_path = str(path)
    except OSError:
        diff_path = None
    eng._persist(conn, cfg, run_id, decisions, picks_doc, cands, as_of, formula_contract,
                 base_pass=int(calc["reps_n"]), business_date=business_date,
                 batch_id=None, diff_path=diff_path, pcts={}, pcts_all={},
                 freshness_info=fresh)
    n_selected = len(pick_items)
    conn.execute(
        "UPDATE screen_run SET screen_contract=?, profile=?, formal_count=?,"
        " l9_pass_count=?, published_count=?, board_trim_json=?, locked_count=0,"
        " status='done' WHERE run_id=?",
        (SCREEN_CONTRACT, SCREEN_PROFILE, n_selected, n_selected, n_selected, "{}", run_id))
    conn.commit()
    return {
        "run_id": run_id, "as_of": as_of, "universe": len(cands),
        "base_pass": int(calc["reps_n"]), "evaluated": int(calc["evaluated_n"]),
        "formal": n_selected, "l9_pass": n_selected, "published": n_selected,
        "strategy": STRATEGY, "screen_contract": SCREEN_CONTRACT,
        "categories": calc["category_stats"],
        "category_count": len(calc["category_stats"]),
        "selected": [{"fcode": p["fcode"],
                      "category_code": p["scores"].get("category_code"),
                      "category_rank": p["scores"].get("category_rank"),
                      "annual_3y_pct": p["scores"].get("annual_3y_pct"),
                      "mdd_3y_pct": p["scores"].get("mdd_3y_pct")} for p in picks],
        "reason_counts": dict(Counter(r for d in decisions.values() for r in d["reasons"])),
        "board_diff": diff_path, "batch_id": None, "pit": pit_meta,
        "freshness_status": fresh.get("status"), "nav_as_of": as_of,
        "metric_as_of": (fresh.get("metric") or {}).get("metric_as_of"),
    }
