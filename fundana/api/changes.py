"""榜单变化与退出原因：把正式榜进出、配额截取和筛选门槛结果讲清楚。"""
from __future__ import annotations

import json

from . import labels as labels_mod
from ..screen import thresholds as T

FORMAL = set(T.FORMAL_BOARDS)
REASON_TEXT = {
    "formal_target_trim": "通过筛选，受正式榜展示配额限制",
    "company_cap": "通过筛选，受基金公司展示数量上限限制",
    "family_cap": "通过筛选，受同家族份额去重限制",
    "family_rep_lost": "通过筛选，受同家族代表份额规则限制",
}


def _json(value, default):
    try:
        return json.loads(value or "")
    except (TypeError, ValueError):
        return default


def _decision_text(codes: list[str]) -> str:
    if not codes:
        return "未通过筛选门槛"
    first = str(codes[0])
    mapping = {
        "composite:below_min": "综合评分未达门槛",
        "annual_1y:below_min": "近1年收益未达门槛",
        "sharpe:below_min": "夏普比率未达门槛",
        "calmar:below_min": "卡玛比率未达门槛",
        "mdd:above_max": "最大回撤超过上限",
        "non_negative:below_min": "非负日占比未达门槛",
        "scale_below_3.00": "规模低于门槛",
        "buyable_confirmed_no": "当前不可申购",
        "buyable_unknown": "申购状态待确认",
        "holdings_unknown": "持仓证据不足（待核）",
        "holdings_violation": "持仓风险已知超限",
        "manager_tenure_below_365d": "经理任职不足 365 天",
        "manager_career_below_365d": "经理职业年限不足 365 天",
        "locked": "持有期受限",
    }
    txt = mapping.get(first)
    if not txt:
        head = first.split(":", 1)[0]
        txt = mapping.get(head)
    if not txt:
        txt = first.split(":")[0].replace("_", " ")
    return "未通过筛选门槛：" + txt


def ranking_changes(conn, contract: str, board: str | None = None) -> dict:
    """榜单变化。传入 board 时只返回该正式榜的成员/退出/合格未展示。

    不带 board 保留旧行为（双榜汇总）；页面默认按当前榜查询，避免在增强榜
    下方显示稳健榜的“合格未展示 3 只”而被误读为本榜名额截断。
    """
    board = (board or "").strip() or None
    if board is not None and board not in FORMAL:
        raise ValueError("unknown_board")
    pubs = conn.execute(
        "SELECT publication_id, run_id, generation, nav_as_of, metric_as_of, created_at"
        " FROM publication WHERE status='committed' ORDER BY generation DESC LIMIT 2").fetchall()
    if not pubs:
        return {"latest": None, "previous": None, "counts": {}, "current": [],
                "changes": [], "passed_hidden": []}
    latest = dict(pubs[0])
    previous = dict(pubs[1]) if len(pubs) > 1 else None
    run_id = latest["run_id"]

    def formal_picks(run: str | None):
        if not run:
            return {}
        sql = ("SELECT p.board,p.fcode,p.rank,p.formal_score,f.name,s.style_code"
               " FROM screen_pick p JOIN fund f ON f.fcode=p.fcode"
               " LEFT JOIN fund_style s ON s.fcode=p.fcode WHERE p.run_id=?")
        params = [run]
        if board:
            sql += " AND p.board=?"
            params.append(board)
        out = {}
        for r in conn.execute(sql, params):
            if r["board"] in FORMAL:
                out[r["fcode"]] = dict(r)
        return out

    current = formal_picks(run_id)
    prev = formal_picks(previous["run_id"] if previous else None)
    events = {}
    try:
        for r in conn.execute(
                "SELECT fcode,change,board,rank,formal_score,score_delta"
                " FROM screening_tracker_event WHERE publication_id=?", (latest["publication_id"],)):
            events[r["fcode"]] = dict(r)
    except Exception:                                     # noqa: BLE001
        events = {}
    decisions = {}
    for r in conn.execute(
            "SELECT fcode,passed,layer_reached,reason_codes_json,style_code"
            " FROM screen_decision WHERE run_id=?", (run_id,)):
        decisions[r["fcode"]] = dict(r)
    def _board_of_style(style: str | None) -> str | None:
        if style in T.STABLE_STYLES:
            return T.BOARD_STABLE
        if style in T.ENHANCED_STYLES:
            return T.BOARD_ENHANCED
        return None
    trim = {}
    row = conn.execute("SELECT board_trim_json FROM screen_run WHERE run_id=?", (run_id,)).fetchone()
    if row:
        raw = _json(row["board_trim_json"], {})
        for reason, payload in raw.items():
            if not isinstance(payload, dict):
                continue
            items = [it for it in (payload.get("items") or []) if isinstance(it, dict)]
            if items:
                for item in items:
                    if item.get("fcode") and (not board or item.get("board") == board):
                        trim[item["fcode"]] = {"reason": reason, "board": item.get("board")}
                continue
            boards = payload.get("boards") or {}
            if board and boards and board not in boards:
                continue
            for code in payload.get("examples") or []:
                trim[code] = {"reason": reason,
                              "board": (board if board and set(boards) == {board} else None)}

    def decorate(p, change=None):
        out = dict(p)
        out["board_label"] = labels_mod.label_board(p.get("board"))
        if change:
            out["change"] = change
        return out

    current_rows = []
    changes = []
    for code, p in sorted(current.items(), key=lambda kv: (0 if kv[1]["board"] == "bond_stable" else 1,
                                                           kv[1]["rank"] or 9999)):
        ev = events.get(code) or {}
        change = ev.get("change") or ("held" if code in prev else "entered")
        prev_p = prev.get(code)
        rank_delta = None
        if prev_p and prev_p.get("rank") is not None and p.get("rank") is not None \
                and prev_p.get("board") == p.get("board"):
            rank_delta = int(prev_p["rank"]) - int(p["rank"])
        item = decorate(p, change)
        item.update({"prev_rank": prev_p.get("rank") if prev_p else None,
                     "prev_board": prev_p.get("board") if prev_p else None,
                     "rank_delta": rank_delta,
                     "score_delta": ev.get("score_delta")})
        current_rows.append(item)
        changes.append(item)

    exited = []
    for code, p in sorted(prev.items(), key=lambda kv: (0 if kv[1]["board"] == "bond_stable" else 1,
                                                         kv[1]["rank"] or 9999)):
        if code in current:
            continue
        d = decisions.get(code) or {}
        passed = bool(d.get("passed"))
        tr = trim.get(code) or {}
        reason = tr.get("reason") if passed else None
        text = REASON_TEXT.get(reason) if reason else _decision_text(_json(d.get("reason_codes_json"), []))
        item = decorate(p, "exited")
        item.update({"current_passed": passed, "layer_reached": d.get("layer_reached"),
                     "reason_code": reason or "filter_gate", "reason_text": text})
        exited.append(item)
        changes.append(item)

    hidden = []
    for code, d in decisions.items():
        if not d.get("passed") or code in current:
            continue
        code_board = _board_of_style(d.get("style_code"))
        if board and code_board != board:
            continue
        tr = trim.get(code) or {}
        reason = tr.get("reason") or "formal_display_limit"
        hidden.append({
            "fcode": code,
            "board": code_board,
            "name": (conn.execute("SELECT name FROM fund WHERE fcode=?", (code,)).fetchone() or [None])[0],
            "layer_reached": d.get("layer_reached"),
            "reason_code": reason,
            "reason_text": REASON_TEXT.get(reason, "通过筛选，未进入正式展示（同族/公司/榜单约束）"),
        })

    scoped_decisions = [d for d in decisions.values()
                        if not board or _board_of_style(d.get("style_code")) == board]
    counts = {
        "formal": len(current), "stable": sum(1 for p in current.values() if p["board"] == "bond_stable"),
        "enhanced": sum(1 for p in current.values() if p["board"] == "bond_enhanced"),
        "entered": sum(1 for x in current_rows if x["change"] == "entered"),
        "returned": sum(1 for x in current_rows if x["change"] == "returned"),
        "held": sum(1 for x in current_rows if x["change"] == "held"),
        "exited": len(exited),
        "passed_hidden": len(hidden),
        "l9_passed": sum(1 for d in scoped_decisions if d.get("passed")),
    }
    return {"latest": latest, "previous": previous, "board": board, "counts": counts,
            "current": current_rows, "changes": changes, "passed_hidden": hidden}
