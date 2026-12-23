# -*- coding: utf-8 -*-
"""只读探测：基金 2026 中期报告/年度报告是否披露全部债券明细（用于 12 家族发行人级补证）。"""
import json
import re
import sys
import urllib.parse
import urllib.request

HDR = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "Chrome/131 Safari/537.36",
    "Referer": "https://fund.eastmoney.com/gonggao/",
    "Origin": "https://fund.eastmoney.com",
    "Accept": "*/*",
}


def fetch_report(art_code):
    chunks = []
    pages = 1
    i = 1
    while i <= pages and i <= 20:
        url = "https://np-cnotice-fund.eastmoney.com/api/content/ann?" + urllib.parse.urlencode(
            {"art_code": art_code, "client_source": "web", "page_index": i})
        req = urllib.request.Request(url, headers=HDR)
        raw = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")
        o = json.loads(raw)
        data = o.get("data") or {}
        pages = int(data.get("page_size") or 1)
        chunks.append(str(data.get("notice_content") or ""))
        i += 1
    return "\n".join(chunks), pages


def analyze(art_code, label):
    t, pages = fetch_report(art_code)
    out = {"label": label, "art_code": art_code, "pages": pages, "chars": len(t)}
    for kw in ("债券投资明细", "前五名债券", "前十名债券", "所有债券", "债券投资组合",
               "按公允价值占基金资产净值比例大小排序"):
        out["count_" + kw] = t.count(kw)
    # 找小节标题上下文
    contexts = []
    for m in re.finditer(r"[^\n]{0,50}(?:债券投资明细|前五名债券|前十名债券|所有债券)[^\n]{0,60}", t):
        contexts.append(m.group(0)[:200])
    out["contexts"] = contexts[:10]
    # 表格行：序号 + 6-9 位债券代码 + 名称
    rows = re.findall(r"\n\s*(\d{1,3})\s+([0-9]{6,9})\s+([^\n]{2,60})", t)
    out["numeric_bond_rows"] = len(rows)
    out["sample_rows"] = rows[:20]
    # 也找“1 国家债券”等类别行
    return out, t


if __name__ == "__main__":
    arts = json.loads(sys.argv[1]) if len(sys.argv) > 1 else [
        ["AN202608291828682024", "519188 2026中期报告"],
        ["AN202603301820849061", "519188 2025年度报告"],
    ]
    results = []
    for art, label in arts:
        r, t = analyze(art, label)
        results.append(r)
        with open("audit/2026-12-api-audit/stage640/_report_probe_%s.txt" % art, "w",
                  encoding="utf-8") as fh:
            fh.write(t)
    print(json.dumps(results, ensure_ascii=False, indent=2))
