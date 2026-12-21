"""Stage 6.30：榜单候选分层（正式入选 / 全部合格候选 / 持仓待核 / 接近门槛）。只读。

背景：Gen104 稳健榜 12 只合格只展示 3 只（9 只被双榜比例截掉）、增强榜 1 只合格；
100 只稳健 + 17 只增强已通过评价与风险门、仅因持仓证据不足停在 L8H；增强准入层
66 只仅差一项。旧实现把这三类研究价值很高的基金埋在诊断里，榜单页看不到。
本模块从已提交 publication 的 run 读 screen_decision / screen_run_input / screen_pick，
按榜单归组返回，不改任何判定与发布。

口径：
* formal            = screen_pick（当前发布实际展示）
* qualified         = formal + 去重(同家族代表/公司上限)后仍合格、仅受展示名额未展示的候选
* qualified_hidden  = 仅因本榜展示上限/名额未展示的合格候选（用户可直接研究）
* dedupe_excluded   = 已通过全部门，但按同家族一只 / 每公司上限折叠掉的份额（单独列示）
* holdings_pending  = 停在 L8H、持仓证据 unknown 的基金（按决策时登记的 risk_json 证据）
* near_miss         = 距当前门槛恰好差一项（增强：L6E 仅一项未通过；稳健：L6C/L7/L8 仅一条原因）
"""
from __future__ import annotations

import json

from . import labels as labels_mod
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
_CONSTRAINT_CN = {
    "convertible": "可转债敞口", "credit_issuer": "信用债发行人集中度",
    "credit_top3": "信用债前三发行人集中度", "top1": "单券集中度", "top10": "前十债券集中度",
}


def _j(raw, default):
    try:
        v = json.loads(raw or "")
        return v if v is not None else default
    except (TypeError, ValueError):
        return default


def _ret_fields(metric_json, pcts_json=None):
    m = _j(metric_json, {})
    m365 = m.get("365") or {}
    m30 = m.get("30") or {}
    m90 = m.get("90") or {}
    m180 = m.get("180") or {}
    m7 = m.get("7") or {}
    return {
        "ret_1y_pct": m365.get("total_return_pct"),
        "annual_1y": m365.get("annual_dec"),
        "annual_1y_pct": (None if m365.get("annual_dec") is None
                          else round(float(m365["annual_dec"]) * 100.0, 4)),
        "mdd_1y": m365.get("mdd_dec"),
        "ret_1w_pct": m7.get("total_return_pct"),
        "ret_1m_pct": m30.get("total_return_pct"),
        "ret_3m_pct": m90.get("total_return_pct"),
        "ret_6m_pct": m180.get("total_return_pct"),
        "sharpe_1y": (m365.get("raw_sharpe") if m365.get("raw_sharpe") is not None
                      else m365.get("sharpe")),
        "sortino_1y": (m365.get("raw_sortino") if m365.get("raw_sortino") is not None
                       else m365.get("sortino")),
        "calmar_1y": (m365.get("raw_calmar") if m365.get("raw_calmar") is not None
                      else m365.get("calmar_dec")),
        "metric_end_date": m365.get("end_date"),
        "metric_state": "publication_snapshot",
    }


def board_layers(conn, board: str, contract: str) -> dict:
    """某正式榜（稳健/增强）的候选分层。只读，不写库。"""
    board = (board or "").strip()
    if board not in FORMAL_BOARDS:
        raise ValueError("unknown_board")
    styles = FORMAL_BOARDS[board]
    out = {"board": board, "board_label": labels_mod.label_board(board),
           "generation": None, "run_id": None, "nav_as_of": None, "metric_as_of": None,
           "counts": {"formal": 0, "formal_families": 0, "qualified": 0,
                      "qualified_families": 0, "qualified_hidden": 0,
                      "dedupe_excluded": 0, "holdings_pending": 0,
                      "holdings_pending_families": 0, "holdings_violation": 0,
                      "near_miss": 0, "research_candidates": 0,
                      "research_families": 0},
           "formal": [], "qualified": [], "qualified_hidden": [], "dedupe_excluded": [],
           "holdings_pending": [], "holdings_violation": [], "near_miss": [],
           "research_candidates": [], "funnel": {},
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
    # 展示配额口径必须取「已发布版本冻结的策略」，不能用今天代码里的政策回填
    # 旧 publication：Gen104 是 coupled 比例配额，页面却显示独立 50 会造成误导。
    quota_mode = T.FORMAL_BOARD_QUOTA_MODE
    try:
        grow = conn.execute(
            "SELECT checks_json FROM publication_gate WHERE publication_id=?",
            (pub["publication_id"],)).fetchone()
        checks = _j(grow["checks_json"] if grow else None, [])
        if isinstance(checks, list):
            for chk in checks:
                if isinstance(chk, dict) and chk.get("code") == "board_ratio":
                    ev = chk.get("evidence") or {}
                    if isinstance(ev, dict):
                        quota_mode = ("independent" if ev.get("mode") == "independent"
                                      else "coupled")
                    break
    except Exception:                                      # noqa: BLE001
        pass
    cap = (T.FORMAL_BOARD_TARGETS.get(board, T.FORMAL_TARGET_MAX)
           if quota_mode == "independent" else None)
    out.update({"generation": pub["generation"], "run_id": run_id,
                "nav_as_of": pub["nav_as_of"], "metric_as_of": pub["metric_as_of"],
                "publication_id": pub["publication_id"],
                "quota_mode": quota_mode, "cap": cap,
                "evidence_scope": {
                    "run_id": run_id, "publication_id": pub["publication_id"],
                    "generation": pub["generation"],
                    "nav_as_of": pub["nav_as_of"], "metric_as_of": pub["metric_as_of"],
                    "source": "committed_publication + frozen screen_decision/risk_json",
                    "holdings_basis": "frozen_decision", "read_only": True,
                    "research_only": False}}) 
    picks = {}
    for r in conn.execute(
            "SELECT p.fcode, p.rank, p.formal_score, f.name FROM screen_pick p"
            " JOIN fund f ON f.fcode=p.fcode WHERE p.run_id=? AND p.board=?", (run_id, board)):
        picks[r["fcode"]] = {"fcode": r["fcode"], "name": r["name"], "rank": r["rank"],
                             "formal_score": r["formal_score"]}

    marks = ",".join("?" * len(styles))
    rows = [dict(r) for r in conn.execute(
        "SELECT d.fcode, d.layer_reached, d.passed, d.reason_codes_json, d.style_code,"
        " d.risk_json, d.thresholds_json, d.scores_json, i.metric_json, i.family_id,"
        " i.company_name, f.name, i.purchase_status, i.buyable_state,"
        " i.asset_scale_billion, i.share_scale_billion, i.recurring_fee_pct,"
        " i.purchase_fee_pct, i.max_sub_fee_pct, i.has_discount, i.redemption_1y_pct,"
        " i.manager_tenure_min_days, i.scale_source, i.pcts_json,"
        " (SELECT p.rank FROM screen_pick p WHERE p.run_id=d.run_id AND p.fcode=d.fcode"
        "   AND p.board IN ('bond_stable','bond_enhanced') LIMIT 1) AS pick_rank"
        " FROM screen_decision d"
        " JOIN screen_run_input i ON i.run_id=d.run_id AND i.fcode=d.fcode"
        " JOIN fund f ON f.fcode=d.fcode"
        " WHERE d.run_id=? AND d.style_code IN (" + marks + ") ORDER BY d.fcode",
        (run_id, *sorted(styles)))]
    for r in rows:
        r.update(_ret_fields(r.get("metric_json"), r.get("pcts_json")))
        sc = _j(r.get("scores_json"), {})
        r["composite"] = sc.get("composite")
        r["rank_score"] = sc.get("rank_score")
        if r.get("pick_rank") is not None:
            r["rank"] = r.get("pick_rank")
        elif r.get("formal_score") is None:
            r["formal_score"] = sc.get("formal_score")
        rec = r.get("recurring_fee_pct")
        if rec is not None:
            if r.get("purchase_fee_pct") is not None:
                sub = float(r["purchase_fee_pct"])
            elif r.get("max_sub_fee_pct") is not None:
                sub = float(r["max_sub_fee_pct"])
            else:
                sub = None
            r["cost_1y_pct"] = None if sub is None else round(float(rec) + sub, 4)
        else:
            r["cost_1y_pct"] = None
        r["style_label"] = labels_mod.label_style(r.get("style_code"))
        r["buyable_label"] = ("限大额" if "限" in str(r.get("purchase_status") or "")
                              else ("暂停申购" if ("暂停" in str(r.get("purchase_status") or "")
                                                   or r.get("buyable_state") == "confirmed_no")
                                    else ("可申购" if r.get("buyable_state") == "confirmed_yes"
                                          else "待确认")))
        r["constraint_evidence"] = {}
        r["holdings_constraints"] = []
        r["risk_summary"] = {}
        try:
            risk = _j(r.get("risk_json"), {})
            hel = risk.get("holdings_eligibility") or {}
            r.update({
                "risk_status": (risk.get("summary") or {}).get("status"),
                "risk_summary": risk.get("summary") or {},
                "holdings_state": hel.get("state"),
                "holdings_label": hel.get("label"),
                "unknown_constraints": hel.get("unknown_constraints") or [],
                "violated_constraints": hel.get("violated_constraints") or [],
                "limited_constraints": hel.get("limited_constraints") or [],
            })
            r["holdings_constraints"] = [
                {k: c.get(k) for k in ("name", "limit", "known_lb", "upper_bound",
                                       "verdict", "reason", "evidence_source",
                                       "report_period", "report_publish_date",
                                       "scope", "basis")}
                for c in (hel.get("constraints") or []) if isinstance(c, dict)
            ]
            r["constraint_evidence"] = {
                "report_period": hel.get("report_period"),
                "scope": hel.get("holdings_scope"),
                "coverage_pct": hel.get("holdings_coverage_pct"),
                "evidence_quality": hel.get("holdings_evidence_quality"),
                "report_evidence": (((hel.get("constraint_evidence") or {})
                                     .get("report_evidence")) or None),
            }
        except Exception:                                    # noqa: BLE001
            r["risk_status"] = None
        try:
            th = _j(r.get("thresholds_json"), {})
            r["failed_checks"] = [k for k, v in (th.get("fixed_or_admission") or {}).items()
                                  if isinstance(v, dict) and not v.get("pass")]
        except Exception:                                    # noqa: BLE001
            r["failed_checks"] = []
        r["reason_codes"] = _j(r.get("reason_codes_json"), [])
    _item_keys = ("fcode", "name", "style_code", "style_label", "family_id", "company_name",
                  "ret_1y_pct", "annual_1y", "annual_1y_pct", "mdd_1y", "ret_1w_pct",
                  "ret_1m_pct", "ret_3m_pct", "ret_6m_pct", "sharpe_1y", "sortino_1y",
                  "calmar_1y", "cost_1y_pct", "purchase_fee_pct", "recurring_fee_pct",
                  "metric_end_date", "metric_state",
                  "asset_scale_billion", "share_scale_billion",
                  "manager_tenure_min_days", "purchase_status", "buyable_state",
                  "buyable_label", "composite", "formal_score", "rank_score",
                  "risk_status", "holdings_state", "holdings_label", "risk_summary",
                  "holdings_constraints", "constraint_evidence", "reason_codes",
                  "failed_checks", "report_period", "scope", "coverage_pct",
                  "representative_fcode", "representative_name", "representative_rank",
                  "company_representatives", "family_members", "family_representative")
    def _row_base(r):
        return {k: r.get(k) for k in _item_keys}
    for r in rows:
        r['report_period'] = (r.get("constraint_evidence") or {}).get("report_period")
        r['scope'] = (r.get("constraint_evidence") or {}).get("scope") or r.get("holdings_scope")
        r['coverage_pct'] = ((r.get("constraint_evidence") or {}).get("coverage_pct")
                             or r.get("holdings_coverage_pct"))
    # 筛选漏斗（仅本榜风格，从全量冻结份额到正式席位）。数字直接来自本轮
    # screen_decision 的互斥停止层，避免把同一只基金同时算进风险与持仓。
    layers = {}
    for lr in rows:
        layers[lr.get("layer_reached")] = layers.get(lr.get("layer_reached"), 0) + 1
    if board == T.BOARD_ENHANCED:
        admission_failed = layers.get("L6E", 0)
    else:
        admission_failed = layers.get("L6C", 0)
    manager_blocked = layers.get("L8", 0)
    risk_blocked_n = layers.get("L8R", 0)
    qualified_n = layers.get("L9", 0)
    admission_passed = (manager_blocked + layers.get("L8H", 0) + risk_blocked_n + qualified_n
                        + layers.get("L7", 0))
    pending_final = sum(1 for r in rows if r.get("layer_reached") == "L8H"
                        and r.get("holdings_state") == "holdings_unknown")
    violation_final = sum(
        1 for r in rows if r.get("layer_reached") in ("L8H", "L8R")
        and r.get("holdings_state") == "holdings_violation")
    risk_other = sum(
        1 for r in rows if r.get("layer_reached") == "L8R"
        and r.get("holdings_state") != "holdings_violation")
    base_layers = ("L1", "L2", "L3", "L4", "L5", "L5.5")
    base_failed = sum(layers.get(x, 0) for x in base_layers)
    out["funnel"] = {
        "universe": len(rows),
        "base_failed": base_failed,
        "base_layers": {x: layers.get(x, 0) for x in base_layers},
        "admission_reached": admission_failed + admission_passed,
        "admission_failed": admission_failed,
        "admission_passed": admission_passed,
        "dynamic_failed": layers.get("L7", 0),
        "manager_blocked": manager_blocked,
        "holdings_pending": pending_final,
        "risk_blocked": risk_blocked_n,
        "holdings_violation": violation_final,
        "risk_blocked_other": risk_other,
        "qualified": qualified_n,
        "formal": len(picks),
        "stage_counts": {k: layers.get(k, 0) for k in (
            "L1", "L2", "L3", "L4", "L5", "L5.5", "L6C", "L6E",
            "L7", "L8", "L8H", "L8R", "L9") if layers.get(k, 0)},
    }
    # 漏斗严格按实际判定状态拆分：L8H 中已证伪超限的不能算作"持仓待核"。
    by_code = {r["fcode"]: r for r in rows}
    passed = [r for r in rows if int(r.get("passed") or 0) == 1]
    out["funnel"]["qualified"] = len(passed)

    # ── 正式入选 ───────────────────────────────────────────
    formal_rows = []
    for code, p in sorted(picks.items(), key=lambda kv: (kv[1]["rank"] or 9999)):
        r = by_code.get(code) or {"fcode": code}
        formal_rows.append({**_row_base(r), "fcode": code,
                            "name": p.get("name") or r.get("name"),
                            "rank": p.get("rank"), "formal_score": p.get("formal_score"),
                            "style_code": r.get("style_code"), "style_label": r.get("style_label"),
                            "family_id": r.get("family_id"), "company_name": r.get("company_name"),
                            "ret_1y_pct": r.get("ret_1y_pct"), "annual_1y": r.get("annual_1y"),
                            "annual_1y_pct": r.get("annual_1y_pct"),
                            "mdd_1y": r.get("mdd_1y"), "state": "formal"})
    out["formal"] = formal_rows

    # ── 全部合格候选：复现「同家族一只 → 每公司上限 → 展示名额」折叠顺序 ──
    # 1) 同家族：已入榜者优先为代表；否则按正式分/排序分高者（引擎用总成本优先，
    #    这里无实时成本列，仅用于“未展示原因”归类，不影响正式榜成员）。
    def _score_key(code):
        sc = _j((by_code.get(code) or {}).get("scores_json"), {})
        return (-(sc.get("formal_score") or 0.0), -(sc.get("rank_score") or 0.0), code)

    fam_dedup, comp_dedup_ex = set(), set()
    _tr = conn.execute("SELECT board_trim_json FROM screen_run WHERE run_id=?", (run_id,)).fetchone()
    _trim = _j(_tr["board_trim_json"] if _tr else None, {}) or {}
    _trim_items = {}
    for _reason, _payload in _trim.items():
        if not isinstance(_payload, dict):
            continue
        _items = [it for it in (_payload.get("items") or [])
                  if isinstance(it, dict) and it.get("board") == board and it.get("fcode")]
        if _items:
            for _it in _items:
                _trim_items[_it["fcode"]] = _reason
            continue
        # 旧 publication 只冻结了 examples + boards 计数；仅在能确定本榜时套用。
        _boards = _payload.get("boards") or {}
        if _boards and board not in _boards:
            continue
        for _c in _payload.get("examples") or []:
            if _reason == "family_rep_lost":
                fam_dedup.add(_c)
            elif _reason == "company_cap":
                comp_dedup_ex.add(_c)
    for _c, _reason in _trim_items.items():
        if _reason == "family_rep_lost":
            fam_dedup.add(_c)
        elif _reason == "company_cap":
            comp_dedup_ex.add(_c)
    fam_groups = {}
    for r in passed:
        fam = r.get("family_id") or r["fcode"]
        fam_groups.setdefault(fam, []).append(r)
    reps, fam_dedup_rows = [], []
    for fam, group in fam_groups.items():
        codes = [g["fcode"] for g in group]
        pick_here = [c for c in codes if c in picks]
        rep = pick_here[0] if pick_here else None
        if rep is None:
            cands = [c for c in codes if c not in fam_dedup] or codes
            ordered = sorted(cands, key=_score_key)
            rep = ordered[0]
        rep_row = next(g for g in group if g["fcode"] == rep)
        reps.append(rep_row)
        for g in group:
            if g["fcode"] != rep:
                fam_dedup_rows.append({
                    **g,
                    "representative_fcode": rep_row["fcode"],
                    "representative_name": rep_row.get("name"),
                    "representative_rank": (picks.get(rep_row["fcode"]) or {}).get("rank"),
                })
    # 2) 公司上限（每榜 COMPANY_CAP）
    reps.sort(key=lambda r: (-( (_j(r.get("scores_json"), {}).get("rank_score")) or 0.0),
                             r["fcode"]))
    comp_kept, comp_dedup_rows, comp_count2 = [], [], {}
    for r in reps:
        comp = r.get("company_name") or ""
        if (comp and comp_count2.get(comp, 0) >= T.COMPANY_CAP) or r["fcode"] in comp_dedup_ex:
            same_company = [p for p in picks.values()
                            if p.get("fcode") in {x["fcode"] for x in comp_kept}
                            and (by_code.get(p["fcode"]) or {}).get("company_name") == comp]
            comp_dedup_rows.append({
                **r,
                "company_representatives": [
                    {"fcode": p["fcode"], "name": p.get("name"), "rank": p.get("rank")}
                    for p in sorted(same_company, key=lambda x: x.get("rank") or 9999)
                ],
            })
        else:
            if comp:
                comp_count2[comp] = comp_count2.get(comp, 0) + 1
            comp_kept.append(r)
    # 3) 展示名额：发给 screen_pick 的其余合格者即未被展示（board_cap）
    picked_set = set(picks)
    hidden_rows, dedupe_rows = [], []
    for r in fam_dedup_rows:
        _rep = r.get("representative_fcode")
        _rep_txt = ("%s（%s%s）" % (
            r.get("representative_name") or _rep, _rep,
            " #%s" % r["representative_rank"] if r.get("representative_rank") else "")) if _rep else ""
        dedupe_rows.append({**_row_base(r),
                "reason_code": "family_rep_lost",
                "reason_text": ("同家族代表份额为 " + _rep_txt + "；同家族仅展示一只") if _rep else
                               "同家族另一份额已入榜（同家族仅展示一只）",
                "state": "dedupe_excluded"})
    for r in comp_dedup_rows:
        _company_reps = r.get("company_representatives") or []
        _rep_txt = "、".join("%s（%s%s）" % (
            x.get("name") or x.get("fcode"), x.get("fcode"),
            " #%s" % x["rank"] if x.get("rank") else "") for x in _company_reps)
        dedupe_rows.append({**_row_base(r),
                            "reason_code": "company_cap",
                            "reason_text": (
                                "%s本榜已有 %d 只：%s（每公司上限 %d 只）"
                                % (r.get("company_name") or "该公司", len(_company_reps), _rep_txt,
                                   T.COMPANY_CAP)) if _company_reps else
                                "同一基金公司展示已达上限（每榜 %d 只）" % T.COMPANY_CAP,
                            "state": "dedupe_excluded"})
    for r in comp_kept:
        if r["fcode"] in picked_set:
            continue
        hidden_rows.append({**_row_base(r),
                            "reason_code": "board_cap",
                            "reason_text": (
                                "通过全部门与折叠，受本榜展示名额限制未展示（上限 %d 只）"
                                % cap if quota_mode == "independent" else
                                "通过全部门与折叠，受当前发布版本的双榜比例配额限制未展示"
                                "（下一版起改为双榜独立名额）"),
                            "state": "qualified_hidden"})
    hidden_rows.sort(key=lambda x: (-(x.get("ret_1y_pct") or -999), x["fcode"]))
    out["qualified_hidden"] = hidden_rows
    out["dedupe_excluded"] = dedupe_rows
    out["qualified"] = list(formal_rows) + hidden_rows

    # ── 持仓待核（L8H，持仓证据 unknown）／持仓超限（已证伪）──
    pending_rows, violation_rows = [], []
    for r in rows:
        if r.get("layer_reached") not in ("L8H", "L8R"):
            continue
        risk = _j(r.get("risk_json"), {})
        if not isinstance(risk, dict):
            risk = {}
        hel = risk.get("holdings_eligibility") if isinstance(risk.get("holdings_eligibility"), dict) else {}
        summ = risk.get("summary") if isinstance(risk.get("summary"), dict) else {}
        viol = hel.get("violated_constraints") or summ.get("holdings_violated_constraints") or []
        state = str(hel.get("state") or summ.get("holdings_constraint_state") or "")
        base = {**_row_base(r),
            "scope": hel.get("holdings_scope") or summ.get("holdings_scope"),
            "coverage_pct": (hel.get("holdings_coverage_pct")
                             if hel.get("holdings_coverage_pct") is not None
                             else summ.get("holdings_coverage_pct")),
            "report_period": hel.get("report_period"),
        }
        if viol or state == "holdings_violation":
            names = "、".join(_CONSTRAINT_CN.get(x, x) for x in (viol or []))
            violation_rows.append({
                **base, "violated_constraints": list(viol or []),
                "reason_code": "holdings_violation",
                "reason_text": ("持仓风险已知超限：" + names) if names else
                               str(hel.get("label") or "持仓风险已知超限"),
                "state": "holdings_violation"})
            continue
        unk = hel.get("unknown_constraints") or summ.get("holdings_unknown_constraints") or []
        if not unk:
            unk = [str(x).split(":", 1)[1] for x in _j(r.get("reason_codes_json"), [])
                   if str(x).startswith("holdings_unknown:")]
        if not unk:
            continue
        unk_txt = "、".join(_CONSTRAINT_CN.get(x, x) for x in unk)
        pending_rows.append({
            **base,
            "unknown_constraints": unk, "reason_code": "holdings_unknown",
            "reason_text": "持仓证据不足，待核：" + unk_txt,
            "state": "holdings_pending"})
    pending_rows.sort(key=lambda x: (-(x.get("ret_1y_pct") or -999), x["fcode"]))
    violation_rows.sort(key=lambda x: (-(x.get("ret_1y_pct") or -999), x["fcode"]))
    out["holdings_pending"] = pending_rows
    out["holdings_violation"] = violation_rows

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
                extra = {}
                if k == "strict_overlay":
                    ov = checks.get(k) or {}
                    strict = th.get("enhanced_strict") or {}
                    strict_total = len(strict) if isinstance(strict, dict) and strict else None
                    extra = {
                        "strict_passed": ov.get("value"),
                        "strict_required": ov.get("min"),
                        "strict_total": strict_total,
                        "strict_scale_removed": bool(ov.get("scale_removed_by_l5")),
                        "strict_legacy_min": ov.get("legacy_min"),
                        "strict_legacy_total": ov.get("legacy_total"),
                    }
                    if ov.get("scale_removed_by_l5"):
                        txt = ("严格口径通过 %s/%s 项（要求 %s 项；L5 已判规模，"
                               "等价旧 %s/%s）"
                               % (ov.get("value"), strict_total or "—", ov.get("min"),
                                  ov.get("legacy_min"), ov.get("legacy_total")))
                    else:
                        txt = ("严格口径通过 %s/%s 项（要求 %s 项）"
                               % (ov.get("value"), strict_total or 7, ov.get("min")))
                else:
                    txt = _ENH_CHECK_CN.get(k, k)
                item = {"reason_code": k, "reason_text": txt, **extra}
        elif board == T.BOARD_STABLE and layer in ("L6C", "L7", "L8"):
            rs = _j(r.get("reason_codes_json"), [])
            if isinstance(rs, list) and len(rs) == 1:
                code = str(rs[0]).split(":", 1)[0]
                if code in _STABLE_REASON_CN:
                    item = {"reason_code": code, "reason_text": _STABLE_REASON_CN[code]}
        if item is None:
            continue
        _failed = list(r.get("failed_checks") or [])
        near_rows.append({**_row_base(r),
                          "reason_code": item["reason_code"], "reason_text": item["reason_text"],
                          "layer_reached": layer, "state": "near_miss",
                          "failed_checks": _failed,
                          **{k: v for k, v in item.items()
                             if k in ("strict_passed", "strict_required", "strict_total",
                                      "strict_scale_removed", "strict_legacy_min",
                                      "strict_legacy_total")}})
    near_rows.sort(key=lambda x: (-(x.get("ret_1y_pct") or -999), x["fcode"]))
    out["near_miss"] = near_rows

    # 研究候选：正式/合格/持仓待核合并（只读研究用途，绝不改变正式成员）。
    research = []
    seen = set()
    for item in list(out["qualified"]) + list(pending_rows):
        if item["fcode"] in seen:
            continue
        seen.add(item["fcode"])
        research.append({**item, "research_only": True})
    out["research_candidates"] = research

    def _family_count(items):
        return len({(x.get("family_id") or x["fcode"]) for x in items})

    # Stage 6.38：给待核/研究候选标注同家族份额数与代表（展示层信息，不改判定）。
    for bucket in (pending_rows, research):
        groups = {}
        for x in bucket:
            groups.setdefault(x.get("family_id") or x["fcode"], []).append(x)
        for fam, group in groups.items():
            rep = min(group, key=lambda y: (
                float(y.get("cost_1y_pct")) if y.get("cost_1y_pct") is not None else 1e9,
                str(y.get("fcode"))))
            for y in group:
                y["family_members"] = len(group)
                y["family_representative"] = (y is rep)
    out["counts"] = {"formal": len(formal_rows), "formal_families": _family_count(formal_rows),
                     "qualified": len(out["qualified"]),
                     "qualified_families": _family_count(out["qualified"]),
                     "qualified_hidden": len(hidden_rows),
                     "dedupe_excluded": len(dedupe_rows),
                     "holdings_pending": len(pending_rows),
                     "holdings_pending_families": _family_count(pending_rows),
                     "holdings_violation": len(violation_rows),
                     "near_miss": len(near_rows),
                     "research_candidates": len(research),
                     "research_families": _family_count(research)}
    return out
