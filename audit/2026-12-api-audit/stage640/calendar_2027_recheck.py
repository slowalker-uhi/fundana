# -*- coding: utf-8 -*-
"""Stage 6.40: 2027 沪深交易所休市通知只读复查（SSE 休市安排列表 + SZSE 公告页）。"""
import json, re, urllib.request
from datetime import datetime, timezone, timedelta

CN = timezone(timedelta(hours=8))

HDR = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "Chrome/131 Safari/537.36",
}


def fetch(url, referer):
    h = dict(HDR)
    h["Referer"] = referer
    req = urllib.request.Request(url, headers=h)
    return urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")


out = {"checked_at": datetime.now(CN).isoformat(timespec="seconds")}
try:
    sse = fetch("https://www.sse.com.cn/disclosure/dealinstruc/closed/list/", "https://www.sse.com.cn/")
    titles = re.findall(r"href=['\"]([^'\"]+)['\"][^>]*>([^<]{2,60})</a>", sse)
    notices = [{"title": t.strip(), "url": u} for u, t in titles if "休市" in t]
    dates = sorted(set(re.findall(r"20\d\d-\d\d-\d\d", sse)))
    out["sse"] = {
        "url": "https://www.sse.com.cn/disclosure/dealinstruc/closed/list/",
        "bytes": len(sse),
        "has_2027": "2027" in sse,
        "latest_notice_dates": dates[-3:],
        "latest_notice_titles": notices[:3],
        "holiday_notices": [n for n in notices if "休市" in n["title"]],
    }
except Exception as exc:  # noqa: BLE001
    out["sse"] = {"error": "%s: %s" % (type(exc).__name__, exc)}

for name, url in (
    ("szse_general", "https://www.szse.cn/disclosure/notice/general/index.html"),
    ("szse_index", "https://www.szse.cn/disclosure/notice/index.html"),
):
    try:
        b = fetch(url, "https://www.szse.cn/")
        out[name] = {
            "url": url, "bytes": len(b), "has_2027": "2027" in b,
            "has_closure_text": "休市" in b,
            "dates_seen": sorted(set(re.findall(r"20\d\d-\d\d-\d\d", b)))[-3:],
        }
    except Exception as exc:  # noqa: BLE001
        out[name] = {"error": "%s: %s" % (type(exc).__name__, exc)}

out["conclusion"] = {
    "sse_2027_notice_published": bool(out.get("sse", {}).get("has_2027")),
    "szse_2027_notice_published": bool(
        out.get("szse_general", {}).get("has_2027")
        or out.get("szse_index", {}).get("has_2027")
    ),
    "calendar_unknown_year": True,
}
with open("audit/2026-12-api-audit/stage640/calendar_2027_recheck_result.json",
          "w", encoding="utf-8") as fh:
    json.dump(out, fh, ensure_ascii=False, indent=2)
print(json.dumps(out, ensure_ascii=False, indent=2))
