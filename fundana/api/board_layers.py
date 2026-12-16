"""Stage 6.30：榜单候选分层（正式入选 / 全部合格候选 / 持仓待核 / 接近门槛）。只读。

背景：Gen104 稳健榜 12 只合格只展示 3 只（9 只被双榜比例截掉）、增强榜 1 只合格；
100 只稳健 + 17 只增强已通过评价与风险门、仅因持仓证据不足停在 L8H；增强准入层
66 只仅差一项。旧实现把这三类研究价值很高的基金埋在诊断里，榜单页看不到。
本模块从已提交 publication 的 run 读 screen_decision / screen_run_input / screen_pick
与持仓待核重算结果，按榜单归组返回，不改任何判定与发布。
"""
from __future__ import annotations

import json

from . import labels as labels_mod
from . import insights as insights_mod
from ..screen import thresholds as T

FORMAL_BOARDS = {T.BOARD_STABLE: set(T.STABLE_STYLES),
                 T.BOARD_ENHANCED: set(T.ENHANCED_STYLES)}

_ENH_CHECK_CN = {
    "annual_1y": "评价年化未达门槛", "sharpe": "夏普比率未达门槛", "calmar": "卡玛比率未达门槛",
    "mdd": "最大回撤超过上限", "positive": "日胜率未达门槛", "fee": "持有成本超过上限",
    "scale": "规模不足", "formal_score": "正式分未达门槛", "history_3y": "三年历史不足",
    "scale_pit": "规模口径不可用",
}
_STABLE_REASON_CN = {
    "composite": "综合分未达门槛", "annual_1y": "近1年收益未达门槛", "sharpe": "夏普比率未达门槛",
    "calmar": "卡玛比率未达门槛", "mdd": "最大回撤超过上限", "non_negative": "非负日占比未达门槛",
    "fee": "持有成本超过上限", "scale": "规模不足", "scale_pit": "规模口径不可用",
    "buyable_confirmed_no": "当前不可申购", "buyable_unknown": "申购状态待确认",
}


def _j(raw, default):
    try:
        v = json.loads(raw or "")
        return v if v is not None else default
    except (TypeError, ValueError):
        return default


def _ret_fields(metric_json):
    m = _j(metric_json, {})
    m365 = m.get("365") or {}
    return {
        "ret_1y_pct": m365.get("total_return_pct"),
        "annual_1y": m365.get("annual_dec"),
        "mdd_1y": m365.get("mdd_dec"),
        "metric_end_date": m365.get("end_date"),
    }


def board_layers(conn, board: str, contract: str) -> dict:
    """某正式榜（稳健/增强）的候选分层。只读，不写库。"""
    board = (board or "").strip()
    if board not in FORMAL_BOARDS:
        raise ValueError("unknown_board")
    styles = FORMAL_BOARDS[board]
    out = {"board": board, "board_label": labels_mod.label_board(board),
           "generation": None, "run_id": None, "nav_as_of": None, "metric_as_of": None,
           "counts": {"formal": 0, "qualified": 0, "qualified_hidden": 0,
                      "holdings_pending": 0, "near_miss": 0},
           "formal": [], "qualified": [], "qualified_hidden": [],
           "holdings_pending": [], "near_miss": [],
           "cap": T.FORMAL_BOARD_TARGETS.get(board, T.FORMAL_TARGET_MAX),
           "quota_mode": T.FORMAL_BOARD_QUOTA_MODE}
    pub = conn.execute(
        "SELECT p.generation, p.publication_id, p.run_id, p.nav_as_of, p.metric_as_of"
        " FROM publication p WHERE p.status='committed' ORDER BY p.generation DESC LIMIT 1"
    ).fetchone()
    if pub is None:
        out["empty_reason"] = "no_publication"
        return out
    run_id = pub["run_id"]
    out.update({"generation": pub["generation"], "run_id": run_id,
                "nav_as_of": pub["nav_as_of"], "metric_as_of": pub["metric_as_of"]})
    picks = {}
    for r in conn.execute(
            "SELECT p.fcode, p.rank, p.formal_score, f.name FROM screen_pick p"
            " JOIN fund f ON f.fcode=p.fcode WHERE p.run_id=? AND p.board=?", (run_id, board)):
        picks[r["fcode"]] = {"fcode": r["fcode"], "name": r["name"], "rank": r["rank"],
                             "formal_score": r["formal_score"]}

    marks = ",".join("?" * len(styles))
    rows = [dict(r) for r in conn.execute(
        "SELECT d.fcode, d.layer_reached, d.passed, d.reason_codes_json, d.style_code,"
        " d.risk_json, d.thresholds_json, i.metric_json, i.family_id, i.company_name,"
        " f.name"
        " FROM screen_decision d"
        " JOIN screen_run_input i ON i.run_id=d.run_id AND i.fcode=d.fcode"
        " JOIN fund f ON f.fcode=d.fcode"
        " WHERE d.run_id=? AND d.style_code IN (" + marks + ") ORDER BY d.fcode",
        (run_id, *sorted(styles)))]
    # 截止日反弹：若 screen_run_input.metric_json 是冻结快照，优先用它；否则用 fund_metric
    for r in rows:
        f = _ret_fields(r.get("metric_json"))
        r.update(f)
        r["style_label"] = labels_mod.label_style(r.get("style_code"))
    passed = [r for r in rows if int(r.get("passed") or 0) == 1]

    # ── 正式入选 ───────────────────────────────────────────
    formal_rows = []
    for code, p in sorted(picks.items(), key=lambda kv: (kv[1]["rank"] or 9999)):
        r = next((x for x in rows if x["fcode"] == code), None) or {"fcode": code}
        formal_rows.append({**{k: p.get(k) for k in ("fcode", "name", "rank", "formal_score")},
                            "style_code": r.get("style_code"), "style_label": r.get("style_label"),
                            "ret_1y_pct": r.get("ret_1y_pct"), "annual_1y": r.get("annual_1y"),
                            "mdd_1y": r.get("mdd_1y"), "state": "formal"})
    out["formal"] = formal_rows

    # ── 全部合格候选（含正式）+ 未展示原因 ────────────────────
    by_family = {}
    company_count = {}
    for code, p in picks.items():
        r = next((x for x in rows if x["fcode"] == code), None)
        if r is None:
            continue
        fam = r.get("family_id") or code
        by_family[fam] = code
        comp = r.get("company_name") or ""
        if comp:
            company_count[comp] = company_count.get(comp, 0) + 1
    hidden_reason = {}
    for r in sorted(passed, key=lambda x: x["fcode"]):
        if r["fcode"] in picks:
            continue
        fam = r.get("family_id") or r["fcode"]
        comp = r.get("company_name") or ""
        if fam in by_family:
            hidden_reason[r["fcode"]] = ("family_rep_lost",
                                         "同家族另一份额已入榜（同家族只展示一只）")
        elif comp and company_count.get(comp, 0) >= T.COMPANY_CAP:
            hidden_reason[r["fcode"]] = ("company_cap",
                                         "同一基金公司展示已达上限（每榜 %d 只）" % T.COMPANY_CAP)
        else:
            hidden_reason[r["fcode"]] = ("board_cap",
                                         "受本榜展示上限约束（上限 %d 只）"
                                         % T.FORMAL_BOARD_TARGETS.get(board, T.FORMAL_TARGET_MAX))

    qualified = list(formal_rows)
    hidden_rows = []
    for r in sorted(passed, key=lambda x: (-(x.get("ret_1y_pct") or -999), x["fcode"])):
        if r["fcode"] in picks:
            continue
        rc, rt = hidden_reason[r["fcode"]]
        item = {"fcode": r["fcode"], "name": r.get("name"), "style_code": r.get("style_code"),
                "style_label": r.get("style_label"), "ret_1y_pct": r.get("ret_1y_pct"),
                "annual_1y": r.get("annual_1y"), "mdd_1y": r.get("mdd_1y"),
                "reason_code": rc, "reason_text": rt, "state": "qualified_hidden"}
        hidden_rows.append(item)
        qualified.append(item)
    out["qualified_hidden"] = hidden_rows
    out["qualified"] = qualified

    # ── 持仓待核（L8H，持仓证据 unknown） ─────────────────────
    pending_rows = []
    try:
        from ..screen import holdings_review
        pend = holdings_review.pending(conn, run_id, limit=600)
        meta = {r["fcode"]: r for r in rows}
        for it in pend.get("items") or []:
            if it.get("layer_reached") != "L8H":
                continue
            if it.get("style") not in styles:
                continue
            r = meta.get(it["fcode"]) or {}
            unk = it.get("unknown_constraints") or []
            names = {"convertible": "可转债敞口", "credit_issuer": "信用债发行人集中度",
                     "credit_top3": "信用债前三发行人集中度", "top1": "单券集中度",
                     "top10": "前十债券集中度"}
            unk_txt = "、".join(names.get(x, x) for x in unk) or "持仓风险约束"
            pending_rows.append({
                "fcode": it["fcode"], "name": it.get("name"), "style_code": it.get("style"),
                "style_label": labels_mod.label_style(it.get("style")),
                "ret_1y_pct": r.get("ret_1y_pct"), "annual_1y": r.get("annual_1y"),
                "mdd_1y": r.get("mdd_1y"),
                "scope": it.get("scope"), "coverage_pct": it.get("coverage_pct"),
                "report_period": it.get("report_period"),
                "unknown_constraints": unk,
                "reason_code": "holdings_unknown",
                "reason_text": "持仓证据不足，待核：" + unk_txt,
                "state": "holdings_pending"})
    except Exception:                                         # noqa: BLE001 - 待核重算失败不影响其余层
        pending_rows = []
    pending_rows.sort(key=lambda x: (-(x.get("ret_1y_pct") or -999), x["fcode"]))
    out["holdings_pending"] = pending_rows

    # ── 接近门槛（恰好差一项） ────────────────────────────────
    near_rows = []
    for r in rows:
        layer = r.get("layer_reached")
        item = None
        if board == T.BOARD_ENHANCED and layer == "L6E":
            th = _j(r.get("thresholds_json"), {})
            checks = th.get("fixed_or_admission") or {}
            failed = [k for k, v in checks.items() if isinstance(v, dict) and not v.get("pass")]
            if len(failed) == 1:
                k = failed[0]
                if k == "strict_overlay":
                    ov = checks.get(k) or {}
                    txt = "严格七项仅通过 %s 项（要求 %s 项）" % (ov.get("value"), ov.get("min"))
                else:
                    txt = _ENH_CHECK_CN.get(k, k)
                item = {"reason_code": k, "reason_text": txt}
        elif board == T.BOARD_STABLE and layer in ("L6C", "L7", "L8"):
            rs = _j(r.get("reason_codes_json"), [])
            if isinstance(rs, list) and len(rs) == 1:
                code = str(rs[0]).split(":", 1)[0]
                if code in _STABLE_REASON_CN:
                    item = {"reason_code": code, "reason_text": _STABLE_REASON_CN[code]}
        if item is None:
            continue
        near_rows.append({"fcode": r["fcode"], "name": r.get("name"),
                          "style_code": r.get("style_code"), "style_label": r.get("style_label"),
                          "ret_1y_pct": r.get("ret_1y_pct"), "annual_1y": r.get("annual_1y"),
                          "mdd_1y": r.get("mdd_1y"), "layer_reached": layer,
                          **item, "state": "near_miss"})
    near_rows.sort(key=lambda x: (-(x.get("ret_1y_pct") or -999), x["fcode"]))
    out["near_miss"] = near_rows

    out["counts"] = {"formal": len(formal_rows), "qualified": len(qualified),
                     "qualified_hidden": len(hidden_rows),
                     "holdings_pending": len(pending_rows), "near_miss": len(near_rows)}
    return out
