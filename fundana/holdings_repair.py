"""F-72 修复：债券持仓跨季度污染的重采集与 canonical 重写。

背景（Stage 6.11 P0-1）：东财 type=zqcc（不带 year）一次返回最近若干季度，
旧 parse_zqcc 把整段 content 的行全记成第一个块的报告期，于是 Q1/Q2 的持仓行
被写成 Q3。生产证据：2026Q3 有 147,513 行，其中 66,017 行与更早期间完全相同的
(bond_code, pct_nav, market_value_wan) 三元组（5,450 只基金）。003155 的
019792 99.57% 这样单行异常就是「Q3 真行 + Q1 旧行」混在一起造成的。

本模块只做两件事：
1. 用真实 year 分页重新采集，按季替换 src_zqcc_holding 的该季行（不编造数据）；
2. 把这些季的 src 行重写进 canonical fund_holding_bond（删除该季旧行后重插，
   bond_class 用 fuse.style.classify_bond_name 重新判定）。
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Iterable

from . import collect as collect_mod
from .fuse.style import classify_bond_name
from .fetch.http import Fetcher
from .fetch import parsers
from . import db as db_mod
from . import holdings_evidence as hscope

__all__ = ["contaminated_codes", "rewrite_canonical", "repair_codes",
           "repair_from_raw"]


def contaminated_codes(conn, *, period: str = "2026Q3", limit: int | None = None) -> list[str]:
    """当期存在「与更早期间完全相同行」的基金 → 该基金当期被跨季污染。"""
    rows = conn.execute(
        "SELECT DISTINCT a.code FROM src_zqcc_holding a"
        " WHERE a.report_period=? AND EXISTS ("
        "   SELECT 1 FROM src_zqcc_holding b WHERE b.code=a.code"
        "     AND b.report_period<a.report_period AND b.bond_code=a.bond_code"
        "     AND b.pct_nav=a.pct_nav AND b.market_value_wan=a.market_value_wan)"
        " ORDER BY a.code", (period,)).fetchall()
    codes = [r[0] for r in rows]
    return codes[:limit] if limit else codes


def rewrite_canonical(conn, code: str, periods: Iterable[str]) -> int:
    """用 src_zqcc_holding 重写某基金若干报告期的 canonical 持仓行。"""
    n = 0
    for period in periods:
        conn.execute("DELETE FROM fund_holding_bond WHERE fcode=? AND report_period=?",
                     (code, period))
        rows = conn.execute(
            "SELECT bond_code, bond_name, pct_nav, market_value_wan, raw_sha256"
            " FROM src_zqcc_holding WHERE code=? AND report_period=?",
            (code, period)).fetchall()
        payload = [(code, period, r[0], r[1], r[2], r[3],
                    classify_bond_name(r[1], r[0]), r[4]) for r in rows]
        if payload:
            conn.executemany(
                "INSERT INTO fund_holding_bond(fcode, report_period, bond_code, bond_name,"
                " pct_nav, market_value_wan, bond_class, raw_sha256) VALUES(?,?,?,?,?,?,?,?)"
                " ON CONFLICT(fcode, report_period, bond_code) DO UPDATE SET"
                " bond_name=excluded.bond_name, pct_nav=excluded.pct_nav,"
                " market_value_wan=excluded.market_value_wan, bond_class=excluded.bond_class",
                payload)
        n += len(payload)
    return n


def repair_codes(cfg, conn, codes: list[str], *, year: int, fetcher: Fetcher | None = None,
                 dry_run: bool = False, rewrite: bool = True) -> dict[str, Any]:
    """对给定基金重采 year 页（按季替换）并重写 canonical。dry_run 不发请求。"""
    out = {"codes": len(codes), "ok": 0, "fail": 0, "rows": 0, "canonical_rows": 0,
           "periods": 0, "dry_run": bool(dry_run), "failures": {}, "samples": []}
    if dry_run:
        out["samples"] = codes[:5]
        return out
    own = fetcher is None
    if own:
        fetcher = Fetcher(cfg, conn, "holdings-repair-%s" % year)
    try:
        for code in codes:
            res = collect_mod.collect_zqcc_year(fetcher, code, year, force=True, replace=True)
            if not res.get("ok"):
                out["fail"] += 1
                key = res.get("status", "?")
                out["failures"][key] = out["failures"].get(key, 0) + 1
                continue
            out["ok"] += 1
            out["rows"] += res.get("rows", 0)
            out["periods"] += res.get("periods", 0)
            if rewrite:
                periods = [str(year) + "Q%d" % q for q in range(1, 5)]
                out["canonical_rows"] += rewrite_canonical(conn, code, periods)
        if rewrite:
            conn.commit()
    finally:
        if own and getattr(fetcher, "session", None) is not None:
            fetcher.session.close()
    return out


def _decode_raw(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _merge_duplicate_bonds(rows: list[tuple]) -> tuple[list[tuple], int]:
    """同一报告期同一 bond_code 多行时合并敞口。

    raw 供应商响应里同一债券可能拆成两行（如不同市场/账户），而
    src_zqcc_holding/fund_holding_bond 的主键要求 (code, period, bond_code)
    唯一。这里只聚合原始行：pct_nav、market_value_wan 逐项相加；任意一侧缺失
    则合并为 None（不填 0）；名称保留第一条非空。返回 (合并后行, 被合并行数)。
    """
    merged: dict[str, list[Any]] = {}
    dup = 0
    for r in rows:
        code = str(r[0] or "")
        if not code:
            continue
        if code not in merged:
            merged[code] = [code, r[1], r[2], r[3]]
            continue
        dup += 1
        cur = merged[code]
        for idx in (2, 3):
            if cur[idx] is None or r[idx] is None:
                cur[idx] = None
            else:
                try:
                    cur[idx] = round(float(cur[idx]) + float(r[idx]), 6)
                except (TypeError, ValueError):
                    cur[idx] = None
        if not cur[1] and r[1]:
            cur[1] = r[1]
    return [tuple(v) for v in merged.values()], dup


def _raw_blocks(conn, sha: str, cache: dict) -> dict[str, list[dict[str, Any]]]:
    if sha in cache:
        return cache[sha]
    out: dict[str, list[dict[str, Any]]] = {}
    raw = db_mod.get_raw(conn, sha)
    # 真实重算 SHA256：raw_object 的内容寻址身份不能只信数据库列。
    if hashlib.sha256(raw).hexdigest() != sha:
        raise ValueError("raw_sha256_mismatch:%s" % sha[:12])
    text = _decode_raw(raw)
    parsed = parsers.parse_zqcc(text)
    for block in parsed.get("blocks") or []:
        period = str(block.get("period") or "")
        rows = block.get("rows") or []
        if period and rows and len(rows) >= len(out.get(period) or []):
            out[period] = rows
    cache[sha] = out
    return out


def repair_from_raw(conn, codes: list[str] | None = None, *,
                    periods: list[str] | None = None, dry_run: bool = False,
                    limit: int | None = None, offset: int = 0,
                    as_of: str | None = None) -> dict[str, Any]:
    """用已验证的原始持仓响应重建 src / canonical / 披露台账。

    背景：历史采集只做 UPSERT，供应商删行后旧季度行会残留在当期；修复不
    重新请求、不猜测数据，只读取 raw_object（SHA256 可核对）中该报告期的
    分块，按「行数最多、其次抓取时间最新」选版本，整期替换并追加披露版本。
    同一函数也用于验证：dry_run 只扫描不写库。
    """
    now = db_mod.now_iso()
    period_sql = ""
    period_params: list[Any] = []
    if periods:
        wanted_p = {str(p) for p in periods}
        period_sql = " WHERE report_period IN (%s)" % ",".join("?" * len(wanted_p))
        period_params = sorted(wanted_p)
    src_keys = {(str(r[0]), str(r[1])) for r in conn.execute(
        "SELECT DISTINCT code, report_period FROM src_zqcc_holding" + period_sql, period_params)}
    can_keys = {(str(r[0]), str(r[1])) for r in conn.execute(
        "SELECT DISTINCT fcode, report_period FROM fund_holding_bond" + period_sql, period_params)}
    keys = sorted(src_keys | can_keys)
    if codes:
        wanted = {str(c) for c in codes}
        keys = [k for k in keys if k[0] in wanted]
    if limit is not None:
        off = max(0, int(offset or 0))
        keys = keys[off:off + int(limit)]
    key_set = set(keys)
    code_set = {k[0] for k in keys}
    keys_by_code: dict[str, list[tuple[str, str]]] = {}
    for k in keys:
        keys_by_code.setdefault(k[0], []).append(k)
    shas_by_key: dict[tuple[str, str], set[str]] = {}
    for code, period, sha in conn.execute(
            "SELECT code, report_period, raw_sha256 FROM src_zqcc_holding"
            " WHERE raw_sha256 IS NOT NULL" + (" AND report_period IN (%s)" % ",".join("?" * len(periods)) if periods else ""),
            period_params if periods else ()):
        key = (str(code), str(period))
        if key in key_set:
            shas_by_key.setdefault(key, set()).add(str(sha))
    for code, period, sha in conn.execute(
            "SELECT fcode, report_period, raw_sha256 FROM fund_holding_bond"
            " WHERE raw_sha256 IS NOT NULL" + (" AND report_period IN (%s)" % ",".join("?" * len(periods)) if periods else ""),
            period_params if periods else ()):
        key = (str(code), str(period))
        if key in key_set:
            shas_by_key.setdefault(key, set()).add(str(sha))
    # fetch_log 里同代码、同报告期年份的 em_zqcc / em_zqcc_year 响应也参与候选，
    # 这样「src 只剩旧响应、但库内已有更新 raw」的情况也能纠正。
    # 只取该年份的年度页与不带年份的近期页，避免把十年历史 raw 全解析一遍。
    fetch_shas: dict[tuple[str, str], set[str]] = {}
    for key_text, sha in conn.execute(
            "SELECT key, raw_sha256 FROM fetch_log WHERE source_id IN"
            " ('em_zqcc','em_zqcc_year') AND business_ok=1 AND raw_sha256 IS NOT NULL"):
        key_s = str(key_text or "")
        code, sep, year = key_s.partition(":")
        if code not in code_set:
            continue
        bucket = year if sep else "*"
        fetch_shas.setdefault((code, bucket), set()).add(str(sha))
    for code, period in keys:
        ss = shas_by_key.setdefault((code, period), set())
        ss |= fetch_shas.get((code, "*"), set())
        ss |= fetch_shas.get((code, str(period)[:4]), set())
    all_shas = sorted({s for ss in shas_by_key.values() for s in ss})
    fetched: dict[str, str] = {}
    for i in range(0, len(all_shas), 400):
        chunk = all_shas[i:i + 400]
        for sha, ts in conn.execute(
                "SELECT sha256, fetched_at FROM raw_object WHERE sha256 IN (%s)"
                % ",".join("?" * len(chunk)), tuple(chunk)):
            fetched[str(sha)] = str(ts or "")
    cache: dict[str, dict[str, list[dict[str, Any]]]] = {}
    out: dict[str, Any] = {
        "dry_run": bool(dry_run), "keys": len(keys), "codes": len(code_set),
        "scanned": 0, "mismatched": 0, "src_replaced": 0,
        "canonical_replaced": 0, "ledger_written": 0, "unresolved": 0,
        "raw_missing": 0, "sha_errors": 0, "errors": 0, "samples": [],
        "unresolved_samples": [], "error_samples": [],
        "duplicate_rows_merged": 0, "duplicate_samples": [],
    }
    for idx, (code, period) in enumerate(keys):
        out["scanned"] += 1
        cands = []
        raw_missing = []
        for sha in sorted(shas_by_key.get((code, period), set())):
            try:
                blocks = _raw_blocks(conn, sha, cache)
            except KeyError:
                out["raw_missing"] += 1
                raw_missing.append(sha)
                continue
            except Exception as exc:                       # noqa: BLE001
                if "sha256_mismatch" in str(exc):
                    out["sha_errors"] += 1
                else:
                    out["errors"] += 1
                if len(out["error_samples"]) < 20:
                    out["error_samples"].append([code, period, sha[:16], str(exc)[:120]])
                continue
            rows = blocks.get(period) or []
            if rows:
                fetched_at = fetched.get(sha, "")
                if as_of and fetched_at and fetched_at[:10] > str(as_of)[:10]:
                    continue
                cands.append((fetched_at, len(rows), sha, rows))
        if not cands:
            out["unresolved"] += 1
            if len(out["unresolved_samples"]) < 20:
                out["unresolved_samples"].append([code, period])
            if raw_missing and not dry_run:
                conn.execute(
                    "INSERT INTO fund_holding_quarantine(fcode, report_period, reason,"
                    " raw_sha256, detected_at, detail_json) VALUES(?,?,?,?,?,?)"
                    " ON CONFLICT(fcode, report_period) DO UPDATE SET"
                    " reason=excluded.reason, raw_sha256=excluded.raw_sha256,"
                    " detected_at=excluded.detected_at, detail_json=excluded.detail_json",
                    (code, period, "raw_missing", raw_missing[0], now,
                     json.dumps({"raw_missing": raw_missing}, ensure_ascii=False)))
            continue
        # 版本选择以「当时可获得的最新抓取」为准，行数只在同一时间戳平手时
        # 作为次级键；不能按行数最多挑选而把旧季度/旧版本当成最新披露。
        fetched_at, _, chosen_sha, raw_rows = max(cands, key=lambda x: (x[0], x[1], x[2]))
        chosen = [(str(r.get("bond_code") or ""), str(r.get("bond_name") or ""),
                   None if r.get("pct_nav") is None else round(float(r["pct_nav"]), 6),
                   None if r.get("market_value_wan") is None else round(float(r["market_value_wan"]), 6))
                  for r in raw_rows]
        chosen = [r for r in chosen if r[0]]
        chosen, dup_n = _merge_duplicate_bonds(chosen)
        if dup_n:
            out["duplicate_rows_merged"] += dup_n
            if len(out["duplicate_samples"]) < 20:
                out["duplicate_samples"].append({
                    "fcode": code, "period": period, "merged_rows": dup_n,
                    "bond_codes": sorted({r[0] for r in chosen}),
                })
        cur_src = [(str(r[0] or ""), str(r[1] or ""),
                    None if r[2] is None else round(float(r[2]), 6),
                    None if r[3] is None else round(float(r[3]), 6))
                   for r in conn.execute(
                       "SELECT bond_code, bond_name, pct_nav, market_value_wan"
                       " FROM src_zqcc_holding WHERE code=? AND report_period=?", (code, period))]
        cur_sha = {str(r[0]) for r in conn.execute(
            "SELECT DISTINCT raw_sha256 FROM src_zqcc_holding"
            " WHERE code=? AND report_period=?", (code, period))}
        src_bad = (sorted(cur_src) != sorted(chosen)) or (cur_sha != {chosen_sha})
        cur_can = [(str(r[0] or ""), str(r[1] or ""),
                    None if r[2] is None else round(float(r[2]), 6),
                    None if r[3] is None else round(float(r[3]), 6),
                    str(r[4] or ""))
                   for r in conn.execute(
                       "SELECT bond_code, bond_name, pct_nav, market_value_wan, bond_class"
                       " FROM fund_holding_bond WHERE fcode=? AND report_period=?", (code, period))]
        expected_can = [(r[0], r[1], r[2], r[3], classify_bond_name(r[1], r[0])) for r in chosen]
        can_bad = sorted(cur_can) != sorted(expected_can)
        if not (src_bad or can_bad):
            continue
        out["mismatched"] += 1
        if len(out["samples"]) < 30:
            out["samples"].append({
                "fcode": code, "period": period, "src_rows": len(cur_src),
                "raw_rows": len(chosen), "src_sum": round(sum(r[2] or 0 for r in cur_src), 4),
                "raw_sum": round(sum(r[2] or 0 for r in chosen), 4),
                "canonical_rows": len(cur_can), "src_changed": src_bad,
                "canonical_changed": can_bad, "raw_sha256": chosen_sha[:16],
            })
        if dry_run:
            continue
        observed = fetched_at or now
        conn.execute("SAVEPOINT repair_key")
        try:
            if src_bad:
                conn.execute("DELETE FROM src_zqcc_holding WHERE code=? AND report_period=?",
                             (code, period))
                conn.executemany(
                    "INSERT INTO src_zqcc_holding(code, report_period, observed_at, bond_code,"
                    " bond_name, pct_nav, market_value_wan, raw_sha256) VALUES(?,?,?,?,?,?,?,?)",
                    [(code, period, observed, r[0], r[1], r[2], r[3], chosen_sha) for r in chosen])
            if src_bad or can_bad:
                conn.execute("DELETE FROM fund_holding_bond WHERE fcode=? AND report_period=?",
                             (code, period))
                conn.executemany(
                    "INSERT INTO fund_holding_bond(fcode, report_period, bond_code, bond_name,"
                    " pct_nav, market_value_wan, bond_class, raw_sha256) VALUES(?,?,?,?,?,?,?,?)",
                    [(code, period, r[0], r[1], r[2], r[3], classify_bond_name(r[1], r[0]),
                      chosen_sha) for r in chosen])
            rec = hscope.record_period(
                conn, code, period, observed_at=observed, raw_sha256=chosen_sha,
                now=now, source="em_zqcc", revision_reason="cross_quarter_repair")
            conn.execute("RELEASE SAVEPOINT repair_key")
        except Exception as exc:                           # noqa: BLE001
            conn.execute("ROLLBACK TO SAVEPOINT repair_key")
            conn.execute("RELEASE SAVEPOINT repair_key")
            out["errors"] += 1
            if len(out["error_samples"]) < 20:
                out["error_samples"].append([code, period, "write", str(exc)[:120]])
            continue
        if src_bad:
            out["src_replaced"] += 1
        if src_bad or can_bad:
            out["canonical_replaced"] += 1
        if rec.get("written"):
            out["ledger_written"] += 1
        if (idx + 1) % 50 == 0:
            conn.commit()
    if not dry_run:
        conn.commit()
    return out
