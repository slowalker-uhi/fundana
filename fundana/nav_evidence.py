"""Stage 6.32：逐条核验 em_pzd 净值日期证据，禁止无依据批量填充。"""
from __future__ import annotations

import hashlib
from typing import Any

from . import db
from .fetch import parsers


def repair_provider_dated(conn, nav_date: str, *, dry_run: bool = False) -> dict[str, Any]:
    """对 date_evidence 为 NULL 的 em_pzd 行逐条重读原始响应核对后补证。"""
    rows = list(conn.execute(
        "SELECT fcode, nav_date, unit_nav, acc_nav, nav_source, raw_sha256"
        " FROM fund_nav_daily WHERE nav_date=? AND nav_source='em_pzd'"
        " AND (date_evidence IS NULL OR date_evidence='') ORDER BY fcode", (nav_date,)))
    out = {"date": nav_date, "dry_run": bool(dry_run), "candidates": len(rows),
           "verified": 0, "updated": 0, "unverified": 0, "errors": 0,
           "samples": [], "unverified_samples": []}
    cache: dict[str, tuple[str, dict[str, tuple[float | None, float | None]]] | None] = {}
    for r in rows:
        code, day, unit, acc, _src, sha = tuple(r)
        if not sha:
            out["unverified"] += 1
            continue
        if sha not in cache:
            try:
                raw = db.get_raw(conn, sha)
                if hashlib.sha256(raw).hexdigest() != sha:
                    cache[sha] = None
                else:
                    text = raw.decode("utf-8-sig")
                    parsed = parsers.parse_pzd(text)
                    code_var = parsers.extract_var(text, "fS_code")
                    code_ok = (not code_var) or (str(code_var).strip().strip("\"'") == code)
                    by_day = {x["nav_date"]: (x["unit_nav"], x["acc_nav"])
                              for x in parsers.pzd_nav_rows(parsed["nav"], parsed["acc"])}
                    cache[sha] = (code, by_day) if code_ok else None
            except Exception:                              # noqa: BLE001
                cache[sha] = None
        item = cache.get(sha)
        if not item or item[0] != code:
            out["unverified"] += 1
            if len(out["unverified_samples"]) < 20:
                out["unverified_samples"].append([code, "raw_or_code_mismatch"])
            continue
        got = item[1].get(str(day)[:10])
        if got is None or got[0] != unit or got[1] != acc:
            out["unverified"] += 1
            if len(out["unverified_samples"]) < 20:
                out["unverified_samples"].append([code, "value_mismatch", got, [unit, acc]])
            continue
        out["verified"] += 1
        if len(out["samples"]) < 20:
            out["samples"].append([code, day, unit, acc, sha[:16]])
        if not dry_run:
            conn.execute("UPDATE fund_nav_daily SET date_evidence='provider_dated'"
                         " WHERE fcode=? AND nav_date=? AND nav_source='em_pzd'"
                         " AND (date_evidence IS NULL OR date_evidence='')", (code, day))
            out["updated"] += 1
    if not dry_run:
        conn.commit()
    return out
