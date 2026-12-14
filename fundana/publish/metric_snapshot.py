"""发布时的指标值快照（Stage 6.18 §5.3：新数配旧分 / 已发布快照 vs 最新修订）。

问题：`fund_metric` 的主键是 (fcode, period_days, formula_contract)，**没有 as_of**。
一次事后重算（repair / basis reset / 契约升级）会原地改写同一 end_date 的数值；
而榜单行的 formal_score / rank_score / layer_reached 是发布当时算出来的。
`ROW_SQL` 只按 `m.end_date <= metric_as_of` 取值 —— 两件事对不上：发布后重算一次，
页面立刻变成"新数配旧分"，而且没有任何字段能说明它变过。`metrics/pit.py` 早已
记录同一事实：end_date 是窗口末日，不是计算日。

做法：
* `commit()` 把入榜基金 7 个周期的指标值冻结进 `publication_metric_snapshot`；
* 读端优先用快照值，并逐行写 `metric_state`：

    publication_snapshot   值来自发布快照，且与库内实时值一致
    snapshot_live_revised  值来自发布快照，库内实时值已被改写（发布后修订）
    live_unnsnapshotted    该次发布没有快照（历史发布），只能用实时值，明确标降级

* 历史发布用 `reconstruct()`：从 `fund_metric_invalid` 归档里按

      computed_at <= 发布时刻 < invalid_at

  取当时真实可见的值 —— 是真实归档行，不是重算、不是补造。
"""
from __future__ import annotations

import json
from typing import Any, Iterable

from .. import db

SNAPSHOT_TABLE = "publication_metric_snapshot"
PERIODS = (7, 30, 90, 180, 365, 1095, 1825)

# 参与比较与回放的指标列（存在才取；不同契约版本列集合不同）
VALUE_COLUMNS = (
    "start_date", "end_date", "n_obs", "years", "total_return_pct", "annual_dec",
    "vol_dec", "mdd_dec", "sharpe", "sortino", "calmar_dec", "positive_ratio_pct",
    "flat_ratio_pct", "non_negative_ratio_pct", "return_basis", "basis_quality",
    "mdd_observed_only", "risk_estimable", "min_points_used", "median_gap_days",
    # D-124 / RATIO-01（Stage 6.19）：截断证据必须一起冻结。少了这三对
    # (raw_*, *_cap_hit)，快照里就只剩显示值，"10.00" 到底是真实 10.00 还是
    # 32.61 被截断到 10 无从分辨 —— 正是 F-131 报的那个问题。
    "raw_sharpe", "raw_sortino", "raw_calmar",
    "sharpe_cap_hit", "sortino_cap_hit", "calmar_cap_hit",
    # F-148 / D-146（Stage 6.21）：证据状态与计算身份也必须一起冻结。
    # 只冻结数值的话，事后无法判断"当年这条 9.8 的 Sortino 是不是来自一段
    # 被隔离过跳变的序列"，也无法用 calc_sha 定位实现/配置/输入哪一层变了。
    "return_evidence", "unconfirmed_steps", "calc_sha",
)

STATE_SNAPSHOT = "publication_snapshot"
STATE_REVISED = "snapshot_live_revised"
STATE_LIVE = "live_unnsnapshotted"
STATE_PARTIAL = "snapshot_partial"

# 榜单行字段 ← fund_metric 列（与 api/rankings.py::ROW_SQL 的别名一一对应）
RANK_FIELDS: dict[int, dict[str, str]] = {
    7: {"ret_1w_pct": "total_return_pct", "annual_1w_dec": "annual_dec"},
    30: {"ret_1m_pct": "total_return_pct", "annual_1m_dec": "annual_dec"},
    90: {"ret_3m_pct": "total_return_pct", "annual_3m_dec": "annual_dec"},
    180: {"ret_6m_pct": "total_return_pct", "annual_6m_dec": "annual_dec"},
    365: {"ret_1y_pct": "total_return_pct", "annual_1y": "annual_dec",
          "sharpe_1y": "sharpe", "sortino": "sortino", "calmar": "calmar_dec",
          "positive": "positive_ratio_pct", "flat": "flat_ratio_pct",
          "non_negative": "non_negative_ratio_pct", "mdd_1y": "mdd_dec",
          "metric_end_date": "end_date"},
    1095: {"annual_3y": "annual_dec", "fund_mdd_3y": "mdd_dec", "vol_3y": "vol_dec",
           "sharpe_3y": "sharpe", "calmar_3y": "calmar_dec",
           "effective_years_3y": "years", "n_obs_3y": "n_obs"},
    1825: {"annual_5y": "annual_dec", "fund_mdd_5y": "mdd_dec", "vol_5y": "vol_dec",
           "sharpe_5y": "sharpe", "calmar_5y": "calmar_dec",
           "effective_years_5y": "years", "n_obs_5y": "n_obs"},
}


def _table_exists(conn, name: str) -> bool:
    try:
        return conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None
    except Exception:                                    # noqa: BLE001 - 旧库/只读
        return False


def _cols(conn, table: str) -> set:
    try:
        return {r[1] for r in conn.execute("PRAGMA table_info(%s)" % table)}
    except Exception:                                    # noqa: BLE001
        return set()


def available(conn) -> bool:
    """快照表是否存在（旧库没跑 0073 时读端要能优雅降级）。"""
    return _table_exists(conn, SNAPSHOT_TABLE)


def _codes_for_run(conn, run_id: str) -> list[str]:
    try:
        return [str(r[0]) for r in conn.execute(
            "SELECT DISTINCT fcode FROM screen_pick WHERE run_id=?", (run_id,))]
    except Exception:                                    # noqa: BLE001
        return []


def _values(row, cols: set) -> dict[str, Any]:
    return {c: row[c] for c in VALUE_COLUMNS if c in cols}


def content_sha(values_json: str) -> str:
    """规范化 JSON 的 sha256 —— 键序无关、空白无关，只对内容敏感。"""
    import hashlib
    try:
        obj = json.loads(values_json)
    except (TypeError, ValueError):
        obj = {"_raw": values_json}
    canon = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                       default=str)
    return hashlib.sha256(canon.encode()).hexdigest()


def _record_assessment(conn, run_id: str, fcode: str, period: int, contract: str,
                       *, kind: str, live_sha: str | None, new_sha: str | None,
                       live_written_at: str | None, detail: dict, at: str) -> None:
    if not _table_exists(conn, "publication_metric_assessment"):
        return
    conn.execute(
        "INSERT INTO publication_metric_assessment"
        "(run_id, fcode, period_days, formula_contract, kind, live_content_sha,"
        " new_content_sha, live_written_at, detail_json, created_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,?)",
        (run_id, fcode, int(period), contract, kind, live_sha, new_sha,
         live_written_at, json.dumps(detail, ensure_ascii=False, default=str), at))


def _upsert(conn, run_id: str, fcode: str, period: int, contract: str,
            values: dict[str, Any], at: str, *, provenance: str = "live",
            source_row_id: str | None = None,
            source_computed_at: str | None = None) -> str:
    """写一条冻结快照 —— 只插入，绝不覆盖（D-152）。

    旧实现按 (run_id, fcode, period_days, formula_contract) ON CONFLICT DO UPDATE：
    同一 run 重跑指标或事后回填，会把已经冻结的值静默改成新值，发布后的"快照"
    于是等价于 live 值。现在：

      * 已有行且内容 sha 相同  → 幂等，什么都不做（返回 unchanged）；
      * 已有行但内容不同      → 保留 live 原行，追加 publication_metric_assessment
                                （kind=content_mismatch，记两版 sha 与差异），返回 conflict；
      * 没有行                → 插入，带 written_at/source_row_id/content_sha/calc_sha。

    这样"快照被改过"这种事故在数据层就不可能发生：它要么是同一内容，要么是
    一条显式的冲突记录。
    """
    cols = _cols(conn, "publication_metric_snapshot")
    values_json = json.dumps(values, ensure_ascii=False, default=str)
    csha = content_sha(values_json)
    existing = conn.execute(
        "SELECT values_json, snapshot_at,"
        + (" written_at" if "written_at" in cols else ", NULL AS written_at")
        + " FROM publication_metric_snapshot WHERE run_id=? AND fcode=?"
          " AND period_days=? AND formula_contract=?",
        (run_id, fcode, int(period), contract)).fetchone()
    if existing is not None:
        live_sha = content_sha(existing["values_json"] or "")
        if live_sha == csha:
            return "unchanged"
        _record_assessment(
            conn, run_id, fcode, period, contract, kind="content_mismatch",
            live_sha=live_sha, new_sha=csha,
            live_written_at=existing["written_at"] or existing["snapshot_at"],
            detail={"source": provenance, "source_row_id": source_row_id,
                    "live_end_date": (json.loads(existing["values_json"] or "{}")
                                      .get("end_date")),
                    "new_end_date": values.get("end_date")},
            at=at)
        return "conflict"
    names = ["run_id", "fcode", "period_days", "formula_contract", "end_date",
             "values_json", "snapshot_at"]
    vals: list[Any] = [run_id, fcode, int(period), contract, values.get("end_date"),
                       values_json, at]
    for name, val in (("provenance", provenance), ("written_at", at),
                      ("source_computed_at", source_computed_at),
                      ("source_row_id", source_row_id), ("content_sha", csha),
                      ("calc_sha", values.get("calc_sha"))):
        if name in cols:
            names.append(name)
            vals.append(val)
    conn.execute("INSERT INTO publication_metric_snapshot(%s) VALUES(%s)"
                 % (",".join(names), ",".join("?" * len(names))), tuple(vals))
    return "inserted"


def write_snapshot(conn, run_id: str, *, formula_contract: str,
                   metric_as_of: str | None = None, codes: Iterable[str] | None = None,
                   at: str | None = None, source: str = "live") -> dict[str, Any]:
    """把入榜基金的指标值冻结成快照（commit 时调用，与发布同事务）。

    `metric_as_of` 给出时只收 end_date <= 该日的行 —— 与 ROW_SQL 同一条口径，
    否则快照会带进发布日之后才可见的指标（前视）。
    """
    out: dict[str, Any] = {"status": "ok", "source": source, "rows": 0, "codes": 0}
    if not available(conn):
        out["status"] = "no_table"
        return out
    fcodes = [str(c) for c in codes] if codes is not None else _codes_for_run(conn, run_id)
    at = at or db.now_iso()
    mcols = _cols(conn, "fund_metric")
    if not mcols:
        out["status"] = "no_metric_table"
        return out
    written: dict[str, int] = {}
    counts: dict[str, int] = {}
    conflicts = 0
    for fcode in fcodes:
        for period in PERIODS:
            sql = ("SELECT * FROM fund_metric WHERE fcode=? AND period_days=?"
                   " AND formula_contract=?")
            args: list = [fcode, int(period), formula_contract]
            if metric_as_of:
                sql += " AND (end_date IS NULL OR end_date<=?)"
                args.append(metric_as_of)
            row = conn.execute(sql, args).fetchone()
            if row is None:
                continue
            values = _values(row, mcols)
            computed_at = row["computed_at"] if "computed_at" in mcols else None
            result = _upsert(conn, run_id, fcode, period, formula_contract, values, at,
                             provenance=source,
                             source_row_id="%s|%s|%s|%s" % (fcode, int(period), formula_contract,
                                                           computed_at or ""),
                             source_computed_at=computed_at)
            counts[result] = counts.get(result, 0) + 1
            if result in ("inserted", "unchanged"):
                written[fcode] = written.get(fcode, 0) + 1
            else:
                conflicts += 1
    out["rows"] = sum(written.values())
    out["codes"] = len(written)
    out["snapshot_at"] = at
    out["missing_codes"] = len(fcodes) - len(written)
    out["immutability"] = {"inserted": counts.get("inserted", 0),
                           "unchanged": counts.get("unchanged", 0),
                           "conflict": counts.get("conflict", 0)}
    out["conflicts"] = conflicts
    return out


def read_snapshot(conn, run_id: str, *, period: int | None = None) -> dict[tuple, dict]:
    """{(fcode, period): values}；表不存在或没有行时返回空 dict。"""
    if not available(conn):
        return {}
    has_prov = "provenance" in _cols(conn, "publication_metric_snapshot")
    sql = ("SELECT fcode, period_days, values_json, snapshot_at, end_date"
           + (", provenance" if has_prov else "") +
           " FROM publication_metric_snapshot WHERE run_id=?")
    args: list = [run_id]
    if period is not None:
        sql += " AND period_days=?"
        args.append(int(period))
    out: dict[tuple, dict] = {}
    for r in conn.execute(sql, args):
        try:
            values = json.loads(r["values_json"] or "{}")
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
        if not isinstance(values, dict):
            continue
        values.setdefault("end_date", r["end_date"])
        values["_snapshot_at"] = r["snapshot_at"]
        if has_prov:
            values["_provenance"] = r["provenance"]
        out[(str(r["fcode"]), int(r["period_days"]))] = values
    return out


def _live_map(conn, codes: list[str], contract: str, metric_as_of: str | None) -> dict[tuple, dict]:
    if not codes:
        return {}
    mcols = _cols(conn, "fund_metric")
    marks = ",".join("?" for _ in codes)
    sql = ("SELECT * FROM fund_metric WHERE formula_contract=? AND fcode IN (%s)" % marks)
    args: list = [contract] + codes
    if metric_as_of:
        sql += " AND (end_date IS NULL OR end_date<=?)"
        args.append(metric_as_of)
    out: dict[tuple, dict] = {}
    for r in conn.execute(sql, args):
        out[(str(r["fcode"]), int(r["period_days"]))] = _values(r, mcols)
    return out


def _same(a, b) -> bool:
    if a is None and b is None:
        return True
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= max(1e-9, abs(float(a)) * 1e-9)
    return str(a) == str(b)


def apply_ranking_rows(conn, run_id: str, rows: list[dict], *,
                       formula_contract: str,
                       metric_as_of: str | None = None) -> dict[str, Any]:
    """把榜单行里的指标值换成发布快照值，并逐行标注 metric_state。

    快照存在 → 值一律来自快照（发布当时看见的数就是现在看见的数）；
    实时值与之不同只影响标记，不影响展示 —— 绝不把发布后重算的数冒充发布值。
    没有快照（历史发布）→ 保留实时值，逐行标 live_unnsnapshotted。
    """
    state: dict[str, Any] = {"status": "ok", "rows": len(rows or []),
                             "snapshot_rows": 0, "snapshot_codes": 0,
                             "revised_codes": 0, "live_fallback_rows": 0,
                             "partial_rows": 0, "source": "none"}
    if not rows:
        return state
    if not available(conn):
        state["status"] = "no_table"
        for r in rows:
            r["metric_state"] = STATE_LIVE
        state["live_fallback_rows"] = len(rows)
        return state
    snap = read_snapshot(conn, run_id)
    if not snap:
        state["status"] = "no_snapshot"
        state["source"] = "live"
        for r in rows:
            r["metric_state"] = STATE_LIVE
        state["live_fallback_rows"] = len(rows)
        return state
    codes = [str(r.get("fcode")) for r in rows if r.get("fcode")]
    live = _live_map(conn, codes, formula_contract, metric_as_of)
    state["snapshot_rows"] = len(snap)
    state["snapshot_codes"] = len({k[0] for k in snap})
    state["source"] = "publication_snapshot"
    revised_codes: set[str] = set()
    for r in rows:
        fcode = str(r.get("fcode"))
        applied = 0
        total = 0
        revised = False
        for period in PERIODS:
            values = snap.get((fcode, period))
            mapping = RANK_FIELDS.get(period) or {}
            if values is None:
                total += len(mapping)
                continue
            for field, column in mapping.items():
                total += 1
                if column not in values:
                    continue
                r[field] = values[column]
                applied += 1
                cur = (live.get((fcode, period)) or {}).get(column)
                if column in (live.get((fcode, period)) or {}) and not _same(values[column], cur):
                    revised = True
        if applied == 0:
            r["metric_state"] = STATE_LIVE
            state["live_fallback_rows"] += 1
        elif applied < total:
            r["metric_state"] = STATE_PARTIAL
            state["partial_rows"] += 1
        else:
            r["metric_state"] = STATE_SNAPSHOT
        if revised:
            revised_codes.add(fcode)
            if r.get("metric_state") == STATE_SNAPSHOT:
                r["metric_state"] = STATE_REVISED
    state["revised_codes"] = len(revised_codes)
    state["metric_as_of"] = metric_as_of
    return state


def codes_state(conn, codes: Iterable[str], *, formula_contract: str,
                metric_as_of: str | None = None) -> dict[str, Any]:
    """逐只基金的 metric_state（对比页/决策页用，不做值回放，只标口径）。

    返回 {"status": ..., "source": ..., "states": {fcode: STATE_*},
          "publication_id": ..., "run_id": ..., "generation": ...,
          "metric_as_of": ..., "note": ...}

    * 没有快照表 / 最新发布没有快照 → 全部 live_unnsnapshotted（明确降级）
    * 有快照 → 与 apply_ranking_rows 同一判据：365 期任一字段与库内实时值不同
      即 snapshot_live_revised，否则 publication_snapshot。
    """
    codes = [str(c) for c in codes if c]
    out: dict[str, Any] = {"status": "ok", "source": "none", "states": {},
                           "publication_id": None, "run_id": None, "generation": None,
                           "metric_as_of": metric_as_of,
                           "note": "值来自 fund_metric（当前/研究口径）"}
    if not codes:
        return out
    if not available(conn):
        out["status"] = "no_table"
        out["states"] = {c: STATE_LIVE for c in codes}
        return out
    row = conn.execute(
        "SELECT publication_id, run_id, generation, metric_as_of"
        " FROM publication WHERE status='committed' ORDER BY generation DESC LIMIT 1"
    ).fetchone()
    if row is None:
        out["status"] = "no_publication"
        out["states"] = {c: STATE_LIVE for c in codes}
        return out
    out["publication_id"] = row["publication_id"]
    out["run_id"] = row["run_id"]
    out["generation"] = row["generation"]
    snap = read_snapshot(conn, row["run_id"])
    if not snap:
        out["status"] = "no_snapshot"
        out["states"] = {c: STATE_LIVE for c in codes}
        return out
    live = _live_map(conn, codes, formula_contract, metric_as_of or row["metric_as_of"])
    out["status"] = "snapshot"
    out["source"] = "publication_snapshot"
    out["note"] = ("metrics 是当前研究口径；状态为 snapshot_live_revised 表示发布时"
                   "看见的值与现在不同，页面展示的是当前值，不是发布快照")
    for c in codes:
        applied = 0
        revised = False
        for period in (365,):
            values = snap.get((c, period))
            if values is None:
                continue
            for column in VALUE_COLUMNS:
                if column not in values:
                    continue
                applied += 1
                cur = live.get((c, period)) or {}
                if column in cur and not _same(values[column], cur[column]):
                    revised = True
        if applied == 0:
            out["states"][c] = STATE_LIVE
        else:
            out["states"][c] = STATE_REVISED if revised else STATE_SNAPSHOT
    return out


# F-130（Stage 6.19）：无快照必须是一个**状态**，不是 None。
# 旧实现三处 return None 把"没有快照表 / 没有已提交发布 / 这次发布没快照"
# 全塌成 null，前端无法区分"查询失败"和"本来就该没有"，只能统一显示"—"。
NO_TABLE = "no_table"
NO_PUBLICATION = "no_publication"
NO_SNAPSHOT = "no_snapshot"
NO_ROWS = "no_rows"

_STATE_REASON = {
    NO_TABLE: "本库没有 publication_metric_snapshot 表（未跑 0073 迁移），无法提供发布时冻结值",
    NO_PUBLICATION: "没有 status=committed 的发布，尚无冻结口径可比",
    NO_SNAPSHOT: "这次发布没有写指标快照（历史发布或快照失败），只能用当前实时值",
    NO_ROWS: "该基金不在这条发布的快照里（未入榜或当时无指标行）",
}


def compare_fund(conn, fcode: str, *, formula_contract: str) -> dict:
    """单只基金的「已发布快照 vs 当前实时指标」。

    详情页/研究接口用：让读者一眼看出这个数是不是发布时那个数，以及差在哪。
    **总是返回 dict**：没有快照时 state 给出具体原因（F-130），periods 为空列表。
    """
    if not available(conn):
        return {"state": NO_TABLE, "reason": _STATE_REASON[NO_TABLE], "periods": []}
    row = conn.execute(
        "SELECT publication_id, run_id, generation, nav_as_of, metric_as_of, created_at"
        " FROM publication WHERE status='committed' ORDER BY generation DESC LIMIT 1").fetchone()
    if row is None:
        return {"state": NO_PUBLICATION, "reason": _STATE_REASON[NO_PUBLICATION],
                "periods": []}
    snap = read_snapshot(conn, row["run_id"])
    if not snap:
        return {"state": NO_SNAPSHOT, "reason": _STATE_REASON[NO_SNAPSHOT],
                "publication_id": row["publication_id"], "run_id": row["run_id"],
                "generation": row["generation"], "metric_as_of": row["metric_as_of"],
                "nav_as_of": row["nav_as_of"], "published_at": row["created_at"],
                "periods": []}
    live = _live_map(conn, [fcode], formula_contract, row["metric_as_of"])
    periods: list[dict] = []
    for period in PERIODS:
        published = snap.get((fcode, period))
        if published is None:
            continue
        cur = live.get((fcode, period)) or {}
        diffs = []
        for column in VALUE_COLUMNS:
            if column not in published:
                continue
            if column in cur and not _same(published[column], cur[column]):
                diffs.append({"field": column, "published": published[column],
                              "current": cur[column]})
        periods.append({"period_days": period,
                        "state": "revised_after_publication" if diffs else "same",
                        "provenance": published.get("_provenance"),
                        "published": {k: v for k, v in published.items()
                                      if not str(k).startswith("_")},
                        "current": cur or None, "diffs": diffs})
    if not periods:
        return {"state": NO_ROWS, "reason": _STATE_REASON[NO_ROWS],
                "publication_id": row["publication_id"], "run_id": row["run_id"],
                "generation": row["generation"], "metric_as_of": row["metric_as_of"],
                "nav_as_of": row["nav_as_of"], "published_at": row["created_at"],
                "periods": []}
    provs = {p.get("provenance") for p in periods if p.get("provenance")}
    return {"publication_id": row["publication_id"], "run_id": row["run_id"],
            "generation": row["generation"], "metric_as_of": row["metric_as_of"],
            "nav_as_of": row["nav_as_of"], "published_at": row["created_at"],
            "provenance": (provs.pop() if len(provs) == 1 else ("mixed" if provs else None)),
            "state": ("revised_after_publication" if any(d["state"] != "same" for d in periods)
                      else "same"),
            "periods": periods}


def _candidate(conn, table: str, fcode: str, period: int, contract: str,
               published_at: str) -> dict | None:
    cols = _cols(conn, table)
    if not cols:
        return None
    if table == "fund_metric_invalid":
        sql = ("SELECT * FROM fund_metric_invalid WHERE fcode=? AND period_days=?"
               " AND formula_contract=? AND computed_at<=? AND invalid_at>?"
               " ORDER BY computed_at DESC LIMIT 1")
        args = (fcode, int(period), contract, published_at, published_at)
    else:
        sql = ("SELECT * FROM fund_metric WHERE fcode=? AND period_days=?"
               " AND formula_contract=? AND computed_at<=? LIMIT 1")
        args = (fcode, int(period), contract, published_at)
    r = conn.execute(sql, args).fetchone()
    if r is None:
        return None
    values = _values(r, cols)
    values["_source"] = table
    values["_computed_at"] = r["computed_at"] if "computed_at" in cols else None
    return values


def reconstruct(conn, run_id: str, *, published_at: str, formula_contract: str,
                metric_as_of: str | None = None,
                codes: Iterable[str] | None = None) -> dict[str, Any]:
    """历史发布补快照：只接受"发布当时可见"的真实归档值。

    判据：computed_at <= published_at 且（仍在 fund_metric 中 或 invalid_at > published_at）。
    发布后才算出来的值一律不取 —— 那正是要隔离的"新数"。
    """
    out: dict[str, Any] = {"status": "ok", "rows": 0, "codes": 0, "reconstructed": 0,
                           "live_used": 0, "skipped_lookahead": 0,
                           "skipped_ambiguous": 0, "published_at": published_at}
    if not available(conn):
        out["status"] = "no_table"
        return out
    fcodes = [str(c) for c in codes] if codes is not None else _codes_for_run(conn, run_id)
    written: set[str] = set()
    for fcode in fcodes:
        for period in PERIODS:
            found = []
            for table in ("fund_metric", "fund_metric_invalid"):
                c = _candidate(conn, table, fcode, period, formula_contract, published_at)
                if c is not None:
                    found.append(c)
            # D-129 CONDITIONAL：来源必须唯一。两张表都能给出"发布当时可见"的值且
            # 数值不一致时，说明无法证明哪个是发布当刻的口径 —— 不猜，跳过并计数。
            if len(found) > 1:
                sigs = {tuple((k, str(c.get(k))) for k in sorted(VALUE_COLUMNS) if k in c)
                        for c in found}
                if len(sigs) > 1:
                    out["skipped_ambiguous"] += 1
                    continue
            cand = None
            for c in found:
                if cand is None or str(c.get("_computed_at") or "") > str(cand.get("_computed_at") or ""):
                    cand = c
            if cand is None:
                out["skipped_lookahead"] += 1
                continue
            end = cand.get("end_date")
            if metric_as_of and end and str(end) > str(metric_as_of):
                out["skipped_lookahead"] += 1
                continue
            clean = {k: v for k, v in cand.items() if not str(k).startswith("_")}
            _upsert(conn, run_id, fcode, period, formula_contract, clean,
                    str(cand.get("_computed_at") or published_at), provenance="backfill")
            written.add(fcode)
            out["rows"] += 1
            if cand.get("_source") == "fund_metric_invalid":
                out["reconstructed"] += 1
            else:
                out["live_used"] += 1
    out["codes"] = len(written)
    return out
