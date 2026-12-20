"""Stage 6.32：基金定期报告结构化证据（债券品种分类）。

只从公开定期报告正文解析可核对数字，保存公告 ID、披露日期、原始响应 SHA256
与解析版本；原始响应通过 Fetcher 落 raw_object。解析失败/表格不完整时显式
标记 complete=0，不把缺失当 0，也不把历史季度或估算值当当期证据。
"""
from __future__ import annotations

import json
import re
from datetime import date
from typing import Any

from . import db
from .fetch.http import Fetcher

PARSER_VERSION = "report-evidence-2026.12.2"

# 报告正文经 JSON/HTML 抽取后，中文词中间常出现空格或换行（如「政策 性金融债」）。
# 标签匹配按字符间允许 \s*，不能要求关键词在原文中连续。
_LABEL_TEXT = {
    "government": "国家债券",
    "central_bank": "央行票据",
    "financial": "金融债券",
    "policy_financial": "政策性金融债",
    "local_government": "地方政府债",
    "corporate": "企业债券",
    "short_term": "企业短期融资券",
    "medium_term": "中期票据",
    "interbank_cd": "同业存单",
    "other": "其他",
    "total": "合计",
}


def _flex_token(token: str) -> str:
    return r"\s*".join(re.escape(ch) for ch in token)


_LABELS = {
    key: _flex_token(text) for key, text in _LABEL_TEXT.items()
}
_LABELS["policy_financial"] = _flex_token("其中") + r"\s*[:：]?\s*" + _LABELS["policy_financial"]
_LABELS["local_government"] = _LABELS["local_government"] + r"(?:\s*券)?"
_LABELS["convertible"] = (
    _flex_token("可转债") + r"\s*[（(]\s*" + _flex_token("可交换债") + r"\s*[）)]"
)
_REQUIRED = ("government", "financial", "corporate", "short_term", "medium_term",
             "convertible", "interbank_cd", "other", "total")
_REQUIRED_ALL = _REQUIRED + ("policy_financial",)


def _num(raw: str | None) -> float | None:
    if raw is None:
        return None
    s = str(raw).strip().replace(",", "").replace("，", "")
    if s in ("-", "—", "–", "", "不适用"):
        return 0.0
    try:
        return float(s)
    except ValueError:
        return None


def parse_report_period(title: str | None) -> str | None:
    t = str(title or "")
    m = re.search(r"(\d{4})\s*年第\s*([1-4])\s*季度报告", t)
    if m:
        return "%sQ%s" % (m.group(1), m.group(2))
    m = re.search(r"(\d{4})\s*年中期报告", t)
    if m:
        return "%sQ2" % m.group(1)
    m = re.search(r"(\d{4})\s*年年度报告", t)
    if m:
        return "%sQ4" % m.group(1)
    return None


def parse_allocation(text: str) -> dict[str, Any] | None:
    """解析“5.4 报告期末按债券品种分类的债券投资组合”。

    返回的金额/占比均为占基金资产净值百分比；政策性金融债是金融债券的子项，
    不重复计入合计校验。缺失的表格行不按 0 处理；明确“- / —”的行才是 0。
    """
    if not text:
        return None
    norm = re.sub(r"\s+", " ", text)
    start_m = re.search(r"5\.4\s*报告期末按债券品种分类的债券投资组合", norm)
    if not start_m:
        return None
    end_m = re.search(r"5\.5\s*报告期末", norm[start_m.end():])
    section = norm[start_m.end(): start_m.end() + end_m.start()] if end_m else norm[start_m.end(): start_m.end() + 2200]
    values: dict[str, float | None] = {}
    present: dict[str, bool] = {}
    for key, label in _LABELS.items():
        m = re.search(r"(?:" + label + r")\s+([0-9,]+(?:\.[0-9]+)?|-|—|–)\s+([0-9,]+(?:\.[0-9]+)?|-|—|–)",
                      section)
        if not m:
            values[key] = None
            present[key] = False
            continue
        # 取第二列（占净值比例）；第一列是公允价值（元）。
        values[key] = _num(m.group(2))
        present[key] = True
    errors: list[str] = []
    missing = [k for k in _REQUIRED_ALL if not present.get(k) or values.get(k) is None]
    if missing:
        errors.append("missing_rows:" + ",".join(missing))
    total = values.get("total")
    if total is not None:
        primary = sum(values.get(k) or 0.0 for k in _REQUIRED if k != "total")
        primary += values.get("local_government") or 0.0
        if abs(primary - total) > max(1.0, abs(total) * 0.015):
            errors.append("sum_mismatch:%.4f!=%.4f" % (primary, total))
    policy = values.get("policy_financial")
    if policy is not None and values.get("financial") is not None and policy > values["financial"] + 1e-6:
        errors.append("policy_exceeds_financial")
    non_rate_upper = None
    if total is not None and values.get("government") is not None and policy is not None:
        # 地方政府债同属利率类，但只在部分报告模板单列。缺行时不扣减，保留更保守的上界；
        # 明确披露为「-」时值为 0，与缺行严格区分。
        local_gov = values.get("local_government") or 0.0
        non_rate_upper = round(max(0.0, total - values["government"] - policy - local_gov), 4)
    complete = bool(total is not None and total > 0 and not errors and non_rate_upper is not None)
    return {
        "complete": complete,
        "bond_total_pct": total,
        "government_pct": values.get("government"),
        "financial_pct": values.get("financial"),
        "policy_financial_pct": policy,
        "local_government_pct": values.get("local_government"),
        "local_government_disclosed": bool(present.get("local_government")),
        "corporate_pct": values.get("corporate"),
        "short_term_pct": values.get("short_term"),
        "medium_term_pct": values.get("medium_term"),
        "convertible_pct": values.get("convertible"),
        "convertible_disclosed": bool(present.get("convertible") and values.get("convertible") is not None),
        "interbank_cd_pct": values.get("interbank_cd"),
        "other_pct": values.get("other"),
        "non_rate_upper_pct": non_rate_upper,
        "errors": errors,
        "present": present,
        "raw_values": values,
        "parser_version": PARSER_VERSION,
    }


def _announcement_items(text: str) -> list[dict[str, Any]]:
    payload = json.loads(text)
    rows = payload.get("Data") or payload.get("data") or []
    return [dict(r) for r in rows if isinstance(r, dict)]


def fetch_announcements(fetcher: Fetcher, fcode: str, *, force: bool = False) -> list[dict[str, Any]]:
    res = fetcher.get("em_fund_announcements", key=fcode, force=force,
                      params={"fundcode": fcode, "pageIndex": 1, "pageSize": 30, "type": 3},
                      headers={"Referer": "https://fundf10.eastmoney.com/jjgg_%s.html" % fcode,
                               "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
                                             " AppleWebKit/537.36 (KHTML, like Gecko)"
                                             " Chrome/124.0 Safari/537.36"})
    if not res.business_ok:
        return []
    try:
        return _announcement_items(res.text)
    except (ValueError, TypeError):
        return []


def fetch_report(fetcher: Fetcher, fcode: str, report_period: str, *,
                 as_of: str | None = None, force: bool = False) -> dict[str, Any] | None:
    """抓取指定报告期的公告正文并解析 5.4 债券品种分类表。"""
    items = fetch_announcements(fetcher, fcode, force=force)
    candidates = []
    for it in items:
        period = parse_report_period(it.get("TITLE"))
        if period != report_period:
            continue
        pdate = str(it.get("PUBLISHDATEDesc") or it.get("PUBLISHDATE") or "")[:10]
        if as_of and pdate and pdate > str(as_of)[:10]:
            continue
        candidates.append((pdate, str(it.get("ID") or ""), it))
    if not candidates:
        return None
    pdate, art_code, item = sorted(candidates, key=lambda x: (x[0], x[1]))[-1]
    if not art_code:
        return None
    pages = 1
    chunks: list[str] = []
    shas: list[str] = []
    page_count = 0
    ok_pages = True
    for page in range(1, 12):
        if page > pages:
            break
        res = fetcher.get("em_fund_announcement", key=art_code, force=force,
                          params={"art_code": art_code, "client_source": "web",
                                  "page_index": page},
                          headers={
                              "Referer": "https://fund.eastmoney.com/gonggao/%s,%s.html"
                                         % (fcode, art_code),
                              "Origin": "https://fund.eastmoney.com",
                              "Accept": "*/*",
                              "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
                                            " AppleWebKit/537.36 (KHTML, like Gecko)"
                                            " Chrome/124.0 Safari/537.36",
                          })
        if not res.business_ok:
            ok_pages = False
            break
        try:
            payload = json.loads(res.text)
            data = payload.get("data") or {}
            if str(data.get("art_code") or "") != art_code:
                ok_pages = False
                break
            pages = int(data.get("page_size") or 1)
            chunks.append(str(data.get("notice_content") or ""))
            page_count += 1
            if res.raw_sha256:
                shas.append(res.raw_sha256)
        except (ValueError, TypeError):
            ok_pages = False
            break
    content = "\n".join(chunks)
    alloc = parse_allocation(content) or {}
    complete = bool(ok_pages and page_count >= pages and alloc.get("complete"))
    detail = {
        "announcement_id": art_code,
        "title": item.get("TITLE"),
        "publish_date": pdate,
        "pages_expected": pages,
        "pages_fetched": page_count,
        "pages_ok": ok_pages,
        "page_shas": shas,
        "allocation": alloc,
        "content_chars": len(content),
    }
    return {
        "fcode": fcode, "report_period": report_period,
        "announcement_id": art_code, "title": item.get("TITLE"),
        "publish_date": pdate, "raw_sha256": shas[0] if shas else None,
        "page_count": page_count, "complete": complete,
        **{k: alloc.get(k) for k in (
            "bond_total_pct", "government_pct", "financial_pct", "policy_financial_pct",
            "local_government_pct", "corporate_pct", "short_term_pct", "medium_term_pct", "convertible_pct",
            "convertible_disclosed", "interbank_cd_pct", "other_pct", "non_rate_upper_pct")},
        "detail": detail,
    }


def upsert_evidence(conn, ev: dict[str, Any]) -> None:
    now = db.now_iso()
    detail = ev.get("detail") or {}
    conn.execute(
        "INSERT INTO fund_report_evidence(fcode, report_period, announcement_id, title,"
        " publish_date, source, raw_sha256, page_count, complete, bond_total_pct,"
        " government_pct, financial_pct, policy_financial_pct, corporate_pct,"
        " short_term_pct, medium_term_pct, convertible_pct, convertible_disclosed,"
        " interbank_cd_pct, other_pct, non_rate_upper_pct, parsed_at, parser_version, detail_json)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
        " ON CONFLICT(fcode, report_period, announcement_id) DO UPDATE SET"
        " title=excluded.title, publish_date=excluded.publish_date, raw_sha256=excluded.raw_sha256,"
        " page_count=excluded.page_count, complete=excluded.complete,"
        " bond_total_pct=excluded.bond_total_pct, government_pct=excluded.government_pct,"
        " financial_pct=excluded.financial_pct, policy_financial_pct=excluded.policy_financial_pct,"
        " corporate_pct=excluded.corporate_pct, short_term_pct=excluded.short_term_pct,"
        " medium_term_pct=excluded.medium_term_pct, convertible_pct=excluded.convertible_pct,"
        " convertible_disclosed=excluded.convertible_disclosed, interbank_cd_pct=excluded.interbank_cd_pct,"
        " other_pct=excluded.other_pct, non_rate_upper_pct=excluded.non_rate_upper_pct,"
        " parsed_at=excluded.parsed_at, parser_version=excluded.parser_version,"
        " detail_json=excluded.detail_json"
        " WHERE excluded.complete=1 OR fund_report_evidence.complete=0",
        (ev["fcode"], ev["report_period"], ev["announcement_id"], ev.get("title"),
         ev.get("publish_date"), "em_fund_announcement", ev.get("raw_sha256"),
         ev.get("page_count"), 1 if ev.get("complete") else 0, ev.get("bond_total_pct"),
         ev.get("government_pct"), ev.get("financial_pct"), ev.get("policy_financial_pct"),
         ev.get("corporate_pct"), ev.get("short_term_pct"), ev.get("medium_term_pct"),
         ev.get("convertible_pct"), 1 if ev.get("convertible_disclosed") else 0,
         ev.get("interbank_cd_pct"), ev.get("other_pct"), ev.get("non_rate_upper_pct"),
         now, detail.get("allocation", {}).get("parser_version") or PARSER_VERSION,
         json.dumps(detail, ensure_ascii=False)))


def get_evidence(conn, fcode: str, report_period: str) -> dict[str, Any] | None:
    try:
        row = conn.execute(
            "SELECT * FROM fund_report_evidence WHERE fcode=? AND report_period=?"
            " ORDER BY complete DESC, publish_date DESC, id DESC LIMIT 1",
            (fcode, report_period)).fetchone()
    except Exception:                                      # noqa: BLE001
        return None
    return dict(row) if row is not None else None


def collect_for_codes(cfg, conn, codes: list[str], periods: list[str], *,
                      as_of: str | None = None, force: bool = False,
                      run_id: str | None = None) -> dict[str, Any]:
    fetcher = Fetcher(cfg, conn, run_id or "report-evidence")
    out = {"codes": len(codes), "periods": list(periods), "attempted": 0,
           "ok": 0, "complete": 0, "not_found": 0, "incomplete": 0,
           "errors": 0, "samples": [], "error_samples": []}
    try:
        for code in codes:
            for period in periods:
                out["attempted"] += 1
                try:
                    ev = fetch_report(fetcher, code, period, as_of=as_of, force=force)
                    if ev is None:
                        out["not_found"] += 1
                        continue
                    upsert_evidence(conn, ev)
                    conn.commit()
                    out["ok"] += 1
                    if ev.get("complete"):
                        out["complete"] += 1
                    else:
                        out["incomplete"] += 1
                    if len(out["samples"]) < 20:
                        out["samples"].append({
                            "fcode": code, "period": period, "id": ev.get("announcement_id"),
                            "publish_date": ev.get("publish_date"), "complete": ev.get("complete"),
                            "bond_total": ev.get("bond_total_pct"),
                            "policy_financial": ev.get("policy_financial_pct"),
                            "convertible": ev.get("convertible_pct"),
                            "non_rate_upper": ev.get("non_rate_upper_pct")})
                except Exception as exc:                   # noqa: BLE001
                    out["errors"] += 1
                    if len(out["error_samples"]) < 20:
                        out["error_samples"].append([code, period, str(exc)[:160]])
    finally:
        if getattr(fetcher, "session", None) is not None:
            fetcher.session.close()
    return out
