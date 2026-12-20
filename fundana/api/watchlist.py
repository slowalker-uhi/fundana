"""自选（收藏）：本项目唯一可写的业务表。

设计取舍：
- 只存 fcode / added_at / source / note，不存净值或评分快照——快照会过期，
  而收藏的用途是"长期观察"，展示时应实时 JOIN 当前库里的最新数据。
- 不做用户体系：本项目是单机/内网只读服务，收藏属于"这台机器的使用者"，
  多用户隔离留到真正需要鉴权时再做（见 docs/decisions.md ADR-032）。
"""
from __future__ import annotations

from typing import Any

from .. import db
from ..fees import holding as holding_mod

# 2026-12-20：自选页成本不再用 SQL 统一一折/把缺档当 0 的旧估算。改为在 Python
# 中复用 fees.holding.effective_purchase_fees + holding_cost，与对比/报价同口径；
# 正式榜仍读各自冻结的 screen_run_input，不回填历史。
# 0080 之前的库没有 group_name/updated_at 列。测试与旧备份里仍会遇到这种 schema，
# 所以列清单按实际表结构拼，而不是让 SELECT 直接报 no such column。
_SELECT_HEAD = "SELECT w.fcode, w.added_at, w.source, w.note, w.group_name, w.updated_at,"
_SELECT_HEAD_LEGACY = ("SELECT w.fcode, w.added_at, w.source, w.note,"
                       " NULL AS group_name, NULL AS updated_at,")

_SELECT_TAIL = (
    " f.name, f.type_text, f.estab_date,"
    " s.style_code, p.asset_scale_billion, p.recurring_fee_pct, p.max_sub_fee_pct,"
    " fm.has_discount,"
    " b.buyable_state, b.business_date,"
    " m.annual_dec AS annual_1y_dec, m.total_return_pct AS ret_1y_pct,"
    " m.sharpe AS sharpe_1y, m.mdd_dec AS mdd_1y_dec,"
    " m.positive_ratio_pct AS positive_1y_pct,"
    " m.end_date AS metric_end_date,"
    " m3.total_return_pct AS ret_3m_pct,"
    # 同一只基金的最新指标日期：来自按日截面 fund_metric_daily，而不是净值日。
    " (SELECT MAX(md.as_of) FROM fund_metric_daily md"
    "   WHERE md.fcode=w.fcode AND md.period_days=365"
    "   AND md.formula_contract=?) AS metric_as_of,"
    # 每个自选基金只做两次索引点查；旧实现对全库 1000 万+ NAV 做 MAX/GROUP BY，
    # 5 条自选也要 1.4–2.0 秒。索引 (fcode, nav_date) 让这里接近常数时间。
    " (SELECT n.nav_date FROM fund_nav_daily n WHERE n.fcode=w.fcode"
    "   AND n.unit_nav IS NOT NULL ORDER BY n.nav_date DESC LIMIT 1) AS nav_date,"
    " (SELECT n.unit_nav FROM fund_nav_daily n WHERE n.fcode=w.fcode"
    "   AND n.unit_nav IS NOT NULL ORDER BY n.nav_date DESC LIMIT 1) AS unit_nav"
    " FROM fund_watchlist w"
    " JOIN fund f ON f.fcode=w.fcode"
    " LEFT JOIN fund_style s ON s.fcode=w.fcode"
    " LEFT JOIN fund_profile p ON p.fcode=w.fcode"
    " LEFT JOIN fund_fee_meta fm ON fm.fcode=w.fcode"
    " LEFT JOIN fund_buyable_daily b ON b.fcode=w.fcode"
    "   AND b.business_date=(SELECT MAX(business_date) FROM fund_buyable_daily)"
    " LEFT JOIN fund_metric m ON m.fcode=w.fcode AND m.period_days=365"
    "   AND m.formula_contract=?"
    " LEFT JOIN fund_metric m3 ON m3.fcode=w.fcode AND m3.period_days=90"
    "   AND m3.formula_contract=?"
)


def _has_table(conn, name: str) -> bool:
    try:
        return conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
        ).fetchone() is not None
    except Exception:                                     # noqa: BLE001
        return False


def _contract_params(conn, formula_contract: str) -> tuple[str, ...]:
    """_SELECT_TAIL 的 formula_contract 占位符（m / m3 / 指标日期子查询）。

    旧库/测试桩没有 fund_metric_daily 时子查询整段换成 NULL，占位符少一个。
    """
    n = 3 if _has_table(conn, "fund_metric_daily") else 2
    return (formula_contract,) * n


def has_group_cols(conn) -> bool:
    """库里有分组列吗（0080 之后为真）。"""
    try:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(fund_watchlist)")}
    except Exception:                                     # noqa: BLE001
        return False
    return {"group_name", "updated_at"} <= cols


def _columns(conn, table: str) -> set[str]:
    try:
        return {r[1] for r in conn.execute("PRAGMA table_info(%s)" % table)}
    except Exception:                                     # noqa: BLE001
        return set()


def _select(conn) -> str:
    """按实际库结构拼 SELECT：老库/测试桩缺列时用 NULL 占位，不整块报错。"""
    tail = _SELECT_TAIL
    fm = _columns(conn, "fund_metric")
    if "total_return_pct" not in fm:
        tail = tail.replace("m.total_return_pct AS ret_1y_pct,", "NULL AS ret_1y_pct,")
        tail = tail.replace("m3.total_return_pct AS ret_3m_pct,", "NULL AS ret_3m_pct,")
    if "end_date" not in fm:
        tail = tail.replace("m.end_date AS metric_end_date,", "NULL AS metric_end_date,")
    if "has_discount" not in _columns(conn, "fund_fee_meta"):
        tail = tail.replace(" fm.has_discount,", " NULL AS has_discount,")
    if not _has_table(conn, "fund_metric_daily"):
        tail = tail.replace(
            " (SELECT MAX(md.as_of) FROM fund_metric_daily md"
            "   WHERE md.fcode=w.fcode AND md.period_days=365"
            "   AND md.formula_contract=?) AS metric_as_of,", " NULL AS metric_as_of,")
    return (_SELECT_HEAD if has_group_cols(conn) else _SELECT_HEAD_LEGACY) + tail


def _enrich_costs(conn, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """为自选行补当前 1 年持有成本与费用依据（与报价/对比同口径）。

    有真实申购档用 effective_purchase_fees；无档但挂牌价明确给出时按挂牌价原价
    （与筛选引擎一致）；两者都没有时成本为 None 并写明 purchase_fee_missing，
    绝不默认一折或 0。成本公式：持续计提费 + 申购费按 1 年摊薄。
    """
    if not rows:
        return rows
    try:
        fee_map = holding_mod.effective_purchase_fees(conn)
    except Exception:                                         # noqa: BLE001
        fee_map = {}
    for row in rows:
        rec = row.get("recurring_fee_pct")
        fee_info = fee_map.get(str(row.get("fcode") or "")) or {}
        purchase = fee_info.get("purchase_fee_pct")
        basis = fee_info.get("basis")
        if purchase is None:
            sub = row.get("max_sub_fee_pct")
            if sub is not None:
                purchase = 0.0 if float(sub) == 0.0 else float(sub)
                basis = ("explicit_zero" if float(sub) == 0.0
                         else "list_fee_no_discount_evidence")
            else:
                basis = "purchase_fee_missing"
        row["purchase_fee_pct"] = purchase
        row["cost_basis"] = basis
        if rec is None or purchase is None:
            row["cost_1y_pct"] = None
            continue
        prof = holding_mod.holding_cost(
            rec, row.get("max_sub_fee_pct"), row.get("has_discount"), 365,
            purchase_fee_pct=purchase)
        row["cost_1y_pct"] = None if prof is None else prof.get("total_pct")
    return rows


class WatchlistError(ValueError):
    """收藏操作失败（代码为空、库里没有这只基金、重复添加）。"""


def list_items(conn, formula_contract: str) -> list[dict[str, Any]]:
    """按加入时间倒序列出收藏，附带当前口径下的关键指标。"""
    # 同一秒内连续添加时 added_at 相同，用 rowid 兜底保证"后加的在前面"
    rows = conn.execute(_select(conn) + " ORDER BY w.added_at DESC, w.rowid DESC",
                        _contract_params(conn, formula_contract)).fetchall()
    return _enrich_costs(conn, [dict(r) for r in rows])


def get(conn, fcode: str, formula_contract: str) -> dict[str, Any] | None:
    row = conn.execute(_select(conn) + " WHERE w.fcode=?",
                       _contract_params(conn, formula_contract) + (fcode,)).fetchone()
    if not row:
        return None
    return _enrich_costs(conn, [dict(row)])[0]


def add(conn, fcode: str, formula_contract: str, source: str = "manual",
        note: str | None = None, group_name: str | None = None) -> dict[str, Any]:
    code = (fcode or "").strip()
    if not code:
        raise WatchlistError("基金代码不能为空")
    if not conn.execute("SELECT 1 FROM fund WHERE fcode=?", (code,)).fetchone():
        raise WatchlistError("库里没有这只基金：%s" % code)
    if conn.execute("SELECT 1 FROM fund_watchlist WHERE fcode=?", (code,)).fetchone():
        raise WatchlistError("已经在收藏里：%s" % code)
    now = db.now_iso()
    cols = ["fcode", "added_at", "source", "note"]
    vals: list[Any] = [code, now, source or "manual", (note or "").strip() or None]
    # 0080 之前的库没有分组列：缺列时按未分组处理，而不是让插入失败。
    if has_group_cols(conn):
        cols += ["group_name", "updated_at"]
        vals += [(group_name or "").strip() or None, now]
    conn.execute("INSERT INTO fund_watchlist(%s) VALUES(%s)"
                 % (",".join(cols), ",".join("?" * len(cols))), tuple(vals))
    conn.commit()
    return get(conn, code, formula_contract) or {}


def remove(conn, fcode: str) -> bool:
    cur = conn.execute("DELETE FROM fund_watchlist WHERE fcode=?", ((fcode or "").strip(),))
    conn.commit()
    return cur.rowcount > 0

def update_item(conn, fcode: str, formula_contract: str, *, note: str | None = None,
                group_name: str | None = None) -> dict[str, Any] | None:
    """改备注/分组。None = 本次不动该字段；空串 = 清空。"""
    code = (fcode or "").strip()
    if not code:
        return None
    sets: list[str] = []
    vals: list[Any] = []
    if note is not None:
        sets.append("note=?")
        vals.append((note or "").strip() or None)
    if group_name is not None:
        sets.append("group_name=?")
        vals.append((group_name or "").strip() or None)
    if not sets:
        return get(conn, code, formula_contract)
    if group_name is not None and not has_group_cols(conn):
        raise WatchlistError("当前数据库结构不支持分组（缺少 0080 迁移）")
    if has_group_cols(conn):
        sets.append("updated_at=?")
        vals.append(db.now_iso())
    conn.execute("UPDATE fund_watchlist SET " + ", ".join(sets) + " WHERE fcode=?",
                 tuple(vals) + (code,))
    conn.commit()
    return get(conn, code, formula_contract)


def groups(conn) -> list[dict[str, Any]]:
    """分组清单（含未分组）；旧库没有 group_name 列时返回空表。"""
    try:
        rows = conn.execute(
            "SELECT COALESCE(group_name, '') AS group_name, COUNT(*) AS n"
            " FROM fund_watchlist GROUP BY 1 ORDER BY n DESC, 1").fetchall()
    except Exception:                                     # noqa: BLE001
        return []
    return [{"group_name": r["group_name"], "count": int(r["n"])} for r in rows]


def rename_group(conn, old_name: str, new_name: str | None) -> int:
    """整组改名（含把组内全部基金移到另一个已有组/未分组）。

    分组不是独立实体表，没有空组：改名后要么并入目标组，要么落到未分组。
    返回受影响的基金行数；旧组不存在返回 0（不删任何基金）。
    """
    if not has_group_cols(conn):
        raise WatchlistError("当前数据库结构不支持分组（缺少 0080 迁移）")
    old = (old_name or "").strip()
    if not old:
        raise WatchlistError("分组名不能为空")
    new = (new_name or "").strip() or None
    cur = conn.execute(
        "UPDATE fund_watchlist SET group_name=?, updated_at=? WHERE group_name=?",
        (new, db.now_iso(), old))
    conn.commit()
    return int(cur.rowcount or 0)


def delete_group(conn, name: str) -> int:
    """删除分组 = 组内基金移到未分组，不删基金。返回受影响的基金行数。"""
    if not has_group_cols(conn):
        raise WatchlistError("当前数据库结构不支持分组（缺少 0080 迁移）")
    old = (name or "").strip()
    if not old:
        raise WatchlistError("分组名不能为空")
    cur = conn.execute(
        "UPDATE fund_watchlist SET group_name=NULL, updated_at=? WHERE group_name=?",
        (db.now_iso(), old))
    conn.commit()
    return int(cur.rowcount or 0)


def list_filtered(conn, formula_contract: str, group_name: str | None = None
                  ) -> list[dict[str, Any]]:
    items = list_items(conn, formula_contract)
    if group_name is None:
        return items
    want = group_name.strip()
    if want == "":
        return [i for i in items if not (i.get("group_name") or "").strip()]
    return [i for i in items if (i.get("group_name") or "").strip() == want]
