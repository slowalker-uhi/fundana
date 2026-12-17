"""Stage 6.33：基金分红事实采集（历史净值接口 + 分红公告核验）。

数据来源：
1. 东财 F10 历史净值 `em_lsjz_nav`：逐只返回 FSRQ/DWJZ/LJJZ/JZZZL/
   FHFCZ/FHFCZ10/FHSP，是带供应商日期的真实事实；
2. 东财基金公告列表 `em_fund_announcements`（type=2）及公告正文
   `em_fund_announcement`：用于核验除息日与每份/每10份金额。

写入 fund_corporate_action（source='em_dividend'）：
* lsjz 明确金额 → VENDOR_DECLARED；
* 公告正文金额与除息日一致 → CONFIRMED。
同一份额代码单独采集；C 类未参与分红时 lsjz 没有该日分红，不会误写。
不编造：拿不到日期或金额就跳过并计数。
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from typing import Any

from . import db
from .fetch import parsers
from .fetch.http import Fetcher

SOURCE = "em_dividend"


def _event_id(fcode: str, ex_date: str) -> str:
    raw = "|".join([fcode, "dividend", ex_date, SOURCE])
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


def parse_amounts(row: dict[str, Any]) -> float | None:
    """从 lsjz 行得到每份现金分红（元）。FHFCZ 每份，FHFCZ10 每10份。"""
    per = row.get("dividend_per_share")
    if per is not None and float(per) > 0:
        return round(float(per), 8)
    per10 = row.get("dividend_per_10")
    if per10 is not None and float(per10) > 0:
        return round(float(per10) / 10.0, 8)
    return None


def _norm_text(text: str) -> str:
    return re.sub(r"[\s\u3000]+", "", text or "")


def _notice_has(normalized: str, fcode: str, ex_date: str, per_share: float) -> bool:
    if fcode not in normalized or "分红" not in normalized or "除息日" not in normalized:
        return False
    y, m, d = ex_date.split("-")
    date_forms = [
        "%s年%d月%d日" % (y, int(m), int(d)),
        "%s年%02d月%02d日" % (y, int(m), int(d)),
    ]
    if not any(x in normalized for x in date_forms):
        return False
    per10 = per_share * 10.0
    # 公告既有“每10份派现金0.0690元”表格，也有“分红方案（元/10份基金份额）0.069”
    # 的排版；核验要求除息日/代码/分红字样存在，且正文金额与 lsjz 每10份金额一致。
    for s in re.findall(r"(?<![0-9.])([0-9]+(?:\.[0-9]+)?)(?![0-9])", normalized):
        try:
            if abs(float(s) - per10) <= 0.00051:
                return True
        except ValueError:
            continue
    return False


def fetch_announcement_text(fetcher: Fetcher, fcode: str, art_code: str,
                            max_pages: int = 6) -> tuple[str, str | None, bool]:
    """抓取一条公告正文，最多 max_pages 页；返回 (正文, 首份 raw sha, 是否完整)。"""
    pages = 1
    chunks: list[str] = []
    first_sha = None
    complete = True
    for page in range(1, max_pages + 1):
        if page > pages:
            break
        res = fetcher.get(
            "em_fund_announcement", key=art_code,
            params={"art_code": art_code, "client_source": "web", "page_index": page},
            headers={
                "Referer": "https://fund.eastmoney.com/gonggao/%s,%s.html" % (fcode, art_code),
                "Origin": "https://fund.eastmoney.com", "Accept": "*/*",
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
                              " AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
            })
        if not res.business_ok:
            complete = False
            break
        try:
            data = (json.loads(res.text) or {}).get("data") or {}
            if str(data.get("art_code") or "") != art_code:
                complete = False
                break
            pages = int(data.get("page_size") or 1)
            chunks.append(str(data.get("notice_content") or ""))
            if first_sha is None:
                first_sha = res.raw_sha256
        except (ValueError, TypeError):
            complete = False
            break
    return "\n".join(chunks), first_sha, complete and len(chunks) >= pages


def dividend_notices(fetcher: Fetcher, fcode: str, *, limit: int = 8) -> list[dict[str, Any]]:
    res = fetcher.get("em_fund_announcements", key=fcode, force=True,
                      params={"fundcode": fcode, "pageIndex": 1, "pageSize": 30, "type": 2},
                      headers={"Referer": "https://fundf10.eastmoney.com/jjgg_%s.html" % fcode,
                               "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
                                             " AppleWebKit/537.36 (KHTML, like Gecko)"
                                             " Chrome/124.0 Safari/537.36"})
    if not res.business_ok:
        return []
    try:
        items = json.loads(res.text).get("Data") or []
    except (ValueError, TypeError):
        return []
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        title = str(it.get("TITLE") or "")
        if "分红" not in title:
            continue
        out.append({"id": str(it.get("ID") or ""),
                    "title": title,
                    "publish_date": str(it.get("PUBLISHDATEDesc")
                                        or it.get("PUBLISHDATE") or "")[:10]})
        if len(out) >= limit:
            break
    return out


def upsert_dividend(conn, fcode: str, ex_date: str, cash_per_unit: float, *,
                    raw_sha256: str | None, observed_at: str,
                    verification_status: str, note: str | None = None,
                    announced_at: str | None = None) -> str:
    eid = _event_id(fcode, ex_date)
    old = conn.execute(
        "SELECT cash_per_unit, verification_status FROM fund_corporate_action"
        " WHERE event_id=?", (eid,)).fetchone()
    if old is None:
        conn.execute(
            "INSERT INTO fund_corporate_action(event_id, fcode, event_type, ex_date,"
            " announced_at, cash_per_unit, split_factor, unit_basis, source, raw_sha256,"
            " observed_at, available_at, verification_status, revision, note)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (eid, fcode, "dividend", ex_date, announced_at, round(float(cash_per_unit), 8),
             1.0, "pre_split", SOURCE, raw_sha256, observed_at, ex_date,
             verification_status, 1, note))
        return "inserted"
    same = (old[0] is not None
            and abs(float(old[0]) - float(cash_per_unit)) <= 1e-9)
    # 状态只升不降：CONFIRMED > VENDOR_DECLARED > VENDOR_CONSISTENT
    rank = {"VENDOR_CONSISTENT": 1, "VENDOR_DECLARED": 2, "CONFIRMED": 3}
    if same:
        if rank.get(verification_status, 0) > rank.get(str(old[1] or ""), 0):
            conn.execute(
                "UPDATE fund_corporate_action SET verification_status=?, raw_sha256=?,"
                " observed_at=?, note=? WHERE event_id=?",
                (verification_status, raw_sha256, observed_at, note, eid))
            return "upgraded"
        return "unchanged"
    conn.execute(
        "UPDATE fund_corporate_action SET cash_per_unit=?, verification_status=?,"
        " raw_sha256=?, observed_at=?, revision=revision+1, note=? WHERE event_id=?",
        (round(float(cash_per_unit), 8), verification_status, raw_sha256,
         observed_at, note, eid))
    return "updated"


def collect_for_codes(cfg, conn, codes: list[str], *, run_id: str | None = None,
                      verify_notice: bool = True, max_pages: int = 3) -> dict[str, Any]:
    """采集给定基金代码的分红事件；返回逐只摘要。"""
    fetcher = Fetcher(cfg, conn, run_id or "dividends")
    observed = db.now_iso()
    out: dict[str, Any] = {"codes": len(codes), "ok": 0, "failed": 0,
                           "events": 0, "confirmed": 0, "inserted": 0,
                           "upgraded": 0, "updated": 0, "samples": [],
                           "failures": {}}
    try:
        for code in codes:
            try:
                fetched_rows = []
                pages_fetched = 0
                last_sha = None
                for page in range(1, max(1, int(max_pages)) + 1):
                    res = fetcher.get("em_lsjz_nav", key=code,
                                      params={"fundCode": code, "pageIndex": page,
                                              "pageSize": 20},
                                      allow_cache=False)
                    if not res.business_ok:
                        if page == 1:
                            out["failed"] += 1
                            out["failures"][res.status or "fetch_failed"] = \
                                out["failures"].get(res.status or "fetch_failed", 0) + 1
                        break
                    parsed = parsers.parse_lsjz_rows(res.text)
                    rows_p = parsed["rows"]
                    if not rows_p:
                        break
                    pages_fetched += 1
                    last_sha = res.raw_sha256
                    fetched_rows.extend(rows_p)
                    if len(rows_p) < 20:
                        break
                if pages_fetched == 0:
                    continue
            except Exception:                                 # noqa: BLE001
                out["failed"] += 1
                out["failures"]["parse_failed"] = out["failures"].get("parse_failed", 0) + 1
                continue
            rows = [r for r in fetched_rows if parse_amounts(r) is not None]
            notices = dividend_notices(fetcher, code) if (verify_notice and rows) else []
            out["ok"] += 1
            seen_ex = set()
            for row in rows:
                ex_date = row["nav_date"]
                per = parse_amounts(row)
                if per is None or not ex_date or ex_date in seen_ex:
                    continue
                seen_ex.add(ex_date)
                status = "VENDOR_DECLARED"
                raw_sha = last_sha
                note = "lsjz FHFCZ/FHFCZ10; %s" % (row.get("dividend_text") or "")
                announced = None
                if verify_notice and notices:
                    for notice in notices:
                        if notice["publish_date"] and notice["publish_date"] < ex_date[:7]:
                            continue
                        text, nsha, ok = fetch_announcement_text(fetcher, code, notice["id"])
                        if not ok and not text:
                            continue
                        norm = _norm_text(text)
                        if _notice_has(norm, code, ex_date, per):
                            status = "CONFIRMED"
                            raw_sha = nsha or raw_sha
                            announced = notice["publish_date"]
                            note = "lsjz+公告 %s 每份%.6f元" % (notice["id"], per)
                            break
                wr = upsert_dividend(conn, code, ex_date, per, raw_sha256=raw_sha,
                                     observed_at=observed, verification_status=status,
                                     note=note, announced_at=announced)
                out[wr] = out.get(wr, 0) + 1
                out["events"] += 1
                if status == "CONFIRMED":
                    out["confirmed"] += 1
                if len(out["samples"]) < 20:
                    out["samples"].append({"fcode": code, "ex_date": ex_date,
                                           "cash_per_unit": per,
                                           "status": status,
                                           "announcement": announced})
            conn.commit()
    finally:
        if getattr(fetcher, "session", None) is not None:
            fetcher.session.close()
    return out
