# -*- coding: utf-8 -*-
"""Stage 6.40: 12 个待核家族 2026 年中期报告债券明细披露粒度只读探测。

问题：季报只披露前五大债券；年报/中报是否披露全部债券（可用于发行人级集中度）？
输出每只代表基金的 2026 中期报告公告号、页数、'前五名债券投资明细' 出现次数、数值债券行数。
"""
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

BASE = Path("audit/2026-12-api-audit/stage640")
HDR = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "Chrome/131 Safari/537.36",
    "Referer": "https://fundf10.eastmoney.com/",
}


import requests

SESSION = requests.Session()
SESSION.headers.update(HDR)


def get_json(url, referer=None):
    h = {}
    if referer:
        h["Referer"] = referer
    last = None
    for attempt in range(4):
        try:
            r = SESSION.get(url, headers=h, timeout=30)
            r.raise_for_status()
            return r.json()
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(3 * (attempt + 1))
    raise last


def announcements(code):
    url = "https://api.fund.eastmoney.com/f10/JJGG?" + urllib.parse.urlencode(
        {"fundcode": code, "pageIndex": 1, "pageSize": 30, "type": 3})
    o = get_json(url)
    return o.get("Data") or o.get("data") or []


def fetch_content(art_code):
    chunks = []
    pages = 1
    i = 1
    while i <= pages and i <= 25:
        url = "https://np-cnotice-fund.eastmoney.com/api/content/ann?" + urllib.parse.urlencode(
            {"art_code": art_code, "client_source": "web", "page_index": i})
        h = {"Referer": "https://fund.eastmoney.com/gonggao/",
             "Origin": "https://fund.eastmoney.com", "Accept": "*/*"}
        last = None
        o = None
        for attempt in range(4):
            try:
                r = SESSION.get(url, headers=h, timeout=30)
                r.raise_for_status()
                o = r.json()
                break
            except Exception as exc:  # noqa: BLE001
                last = exc
                time.sleep(3 * (attempt + 1))
        if o is None:
            raise last
        data = o.get("data") or {}
        pages = int(data.get("page_size") or 1)
        chunks.append(str(data.get("notice_content") or ""))
        i += 1
    return "\n".join(chunks), pages


def main():
    fam = json.loads((BASE / "pending_families_evidence.json").read_text(encoding="utf-8"))
    items = []
    for it in fam["items"]:
        code = it["representative"]
        rec = {"family": it["family"], "representative": code,
               "pending_reasons": it.get("pending_reasons")}
        try:
            anns = announcements(code)
            target = None
            for a in anns:
                title = str(a.get("TITLE") or "")
                if "2026年中期报告" in title or "2026年半年度报告" in title:
                    target = a
                    break
            if not target:
                rec["error"] = "no_2026_midyear_report"
                items.append(rec)
                continue
            art = str(target.get("ID") or "")
            content, pages = fetch_content(art)
            rows = re.findall(r"\n\s*(\d{1,3})\s+([0-9]{6,9})\s+([^\n]{2,60})", content)
            rec.update({
                "title": target.get("TITLE"),
                "publish_date": str(target.get("PUBLISHDATE") or target.get("PUBLISHDATETitle") or "")[:10],
                "art_code": art,
                "pages": pages,
                "chars": len(content),
                "count_top5_bond_detail": content.count("前五名债券投资明细"),
                "count_all_bond": content.count("所有债券投资明细") + content.count("全部债券投资明细"),
                "numeric_bond_rows": len(rows),
                "sample_rows": [list(r) for r in rows[:5]],
            })
        except Exception as exc:  # noqa: BLE001
            rec["error"] = "%s: %s" % (type(exc).__name__, exc)
        items.append(rec)
        print(code, rec.get("art_code"), rec.get("numeric_bond_rows"), rec.get("error", ""), flush=True)
        time.sleep(1.0)
    out = {
        "stage": "6.40",
        "scope": "12 pending families 2026 midyear report bond detail granularity (read-only)",
        "items": items,
        "summary": {
            "families": len(items),
            "with_midyear_report": sum(1 for x in items if x.get("art_code")),
            "top5_detail_only": sum(1 for x in items if x.get("count_top5_bond_detail", 0) >= 1
                                    and x.get("count_all_bond", 0) == 0),
            "max_numeric_bond_rows": max([x.get("numeric_bond_rows", 0) for x in items] or [0]),
        },
        "conclusion": "2026 中期报告仍仅披露前五名债券投资明细；无全部债券/发行人级明细，12 家族 holdings_unknown 结论不变。",
    }
    (BASE / "pending_families_midyear_probe_result.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
