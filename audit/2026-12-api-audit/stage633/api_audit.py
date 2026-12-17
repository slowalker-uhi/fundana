# -*- coding: utf-8 -*-
"""Stage 6.33 外部 API 能力实测（只读，不写库存证）。

每个接口真实请求一次，记录：HTTP、字节、业务解析是否成功、关键字段是否存在、
声明总数与实际返回数、是否分页截断、来源独立性/缓存提示。
"""
from __future__ import annotations

import json
import time
from typing import Any

import requests

from fundana.fetch import parsers

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
OUT: list[dict[str, Any]] = []


def add(source: str, url: str, *, params=None, headers=None, method: str = "GET",
        data=None, parser=None, date_field_note: str = "", independence: str = "",
        note: str = "") -> Any:
    h = dict(UA)
    h.update(headers or {})
    started = time.time()
    item: dict[str, Any] = {"source": source, "url": url, "independence": independence,
                            "note": note}
    try:
        if method == "POST":
            r = requests.post(url, params=params, headers=h, data=data, timeout=18)
        else:
            r = requests.get(url, params=params, headers=h, timeout=18)
        body = r.content
        item.update({"http_status": r.status_code, "bytes": len(body),
                     "seconds": round(time.time() - started, 2)})
        text = body.decode("utf-8-sig", errors="replace")
        if parser is not None:
            try:
                parsed = parser(text)
                item["parse_ok"] = True
                if isinstance(parsed, dict):
                    item["keys"] = sorted(parsed.keys())[:20]
                    if "rows" in parsed:
                        rows = parsed.get("rows")
                        item["rows"] = len(rows) if hasattr(rows, "__len__") else rows
                        if isinstance(rows, list) and rows:
                            item["sample_keys"] = sorted(list(rows[0].keys()))[:25] if isinstance(rows[0], dict) else None
                    for k in ("declared_total", "pages", "showday", "nav_date_md"):
                        if k in parsed:
                            item[k] = parsed[k]
                elif isinstance(parsed, list):
                    item["rows"] = len(parsed)
                    if parsed and isinstance(parsed[0], dict):
                        item["sample_keys"] = sorted(parsed[0].keys())[:25]
                else:
                    item["parsed_type"] = type(parsed).__name__
                if isinstance(parsed, dict) and parsed.get("declared_total") and item.get("rows") is not None:
                    item["truncated"] = parsed["declared_total"] > item["rows"]
                if independence:
                    item["date_field_note"] = date_field_note
            except Exception as exc:                              # noqa: BLE001
                item["parse_ok"] = False
                item["parse_error"] = str(exc)[:220]
                item["body_head"] = text[:160]
        else:
            item["body_head"] = text[:160]
    except Exception as exc:                                     # noqa: BLE001
        item.update({"error": "%s: %s" % (type(exc).__name__, str(exc)[:180]),
                     "seconds": round(time.time() - started, 2)})
    OUT.append(item)
    return item


def main() -> None:
    add("em_directory", "https://fund.eastmoney.com/js/fundcode_search.js",
        headers={"Referer": "https://fund.eastmoney.com/"}, parser=parsers.parse_directory,
        independence="eastmoney")
    st = add("em_status_snapshot",
             "https://fund.eastmoney.com/Data/Fund_JJJZ_Data.aspx?t=8&page=1,50000&js=reData&sort=fcode,asc",
             headers={"Referer": "https://fund.eastmoney.com/"}, parser=parsers.parse_status,
             independence="eastmoney", date_field_note="每行 nav_date_md 仅 MM-DD；showday 为响应级日期")
    if st.get("declared_total") and st.get("rows"):
        st["truncated"] = st["declared_total"] > st["rows"]
    time.sleep(0.5)
    add("em_nav_snapshot",
        "https://fund.eastmoney.com/Data/Fund_JJJZ_Data.aspx?t=1&lx=1&page=1,50000&onlySale=0&js=reData&sort=fcode,asc",
        headers={"Referer": "https://fund.eastmoney.com/"}, parser=parsers.parse_nav_snapshot,
        independence="eastmoney", date_field_note="showday[0] 为当前净值日，rows 含 unit/acc/prev")
    time.sleep(0.5)
    add("em_pzd", "https://fund.eastmoney.com/pingzhongdata/010803.js",
        headers={"Referer": "https://fund.eastmoney.com/"}, parser=parsers.parse_pzd,
        independence="eastmoney", date_field_note="Data_netWorthTrend.x 毫秒时间戳逐行日期，含 unitMoney")
    time.sleep(0.5)
    add("em_lsjz_nav", "https://api.fund.eastmoney.com/f10/lsjz",
        params={"fundCode": "010803", "pageIndex": 1, "pageSize": 20},
        headers={"Referer": "https://fundf10.eastmoney.com/"}, parser=parsers.parse_lsjz_rows,
        independence="eastmoney",
        date_field_note="FSRQ 完整日期；FHFCZ 每份分红 / FHFCZ10 每10份 / FHSP 分红文字 / SGZT/SHZT 状态")
    time.sleep(1.1)
    add("em_jbgk", "https://fundf10.eastmoney.com/jbgk_010803.html",
        headers={"Referer": "https://fundf10.eastmoney.com/"}, parser=parsers.parse_jbgk,
        independence="eastmoney")
    time.sleep(0.5)
    add("em_jjfl", "https://fundf10.eastmoney.com/jjfl_010803.html",
        headers={"Referer": "https://fundf10.eastmoney.com/"}, parser=parsers.parse_jjfl,
        independence="eastmoney")
    time.sleep(0.5)
    add("em_jjjl", "https://fundf10.eastmoney.com/jjjl_010803.html",
        headers={"Referer": "https://fundf10.eastmoney.com/"}, parser=parsers.parse_jjjl,
        independence="eastmoney")
    time.sleep(0.5)
    add("em_gmbd", "https://fundf10.eastmoney.com/FundArchivesDatas.aspx",
        params={"type": "gmbd", "code": "010803"},
        headers={"Referer": "https://fundf10.eastmoney.com/gmbd_010803.html"},
        parser=parsers.parse_gmbd, independence="eastmoney")
    time.sleep(0.5)
    add("em_zqcc", "https://fundf10.eastmoney.com/FundArchivesDatas.aspx",
        params={"type": "zqcc", "code": "010803", "topline": 10},
        headers={"Referer": "https://fundf10.eastmoney.com/ccmx1_010803.html"},
        parser=parsers.parse_zqcc, independence="eastmoney",
        date_field_note="报告期末债券持仓（前 N 名），不等于完整组合")
    time.sleep(0.5)
    add("em_zqcc_year", "https://fundf10.eastmoney.com/FundArchivesDatas.aspx",
        params={"type": "zqcc", "code": "010803", "topline": 10, "year": 2026},
        headers={"Referer": "https://fundf10.eastmoney.com/ccmx1_010803.html"},
        parser=parsers.parse_zqcc_year, independence="eastmoney")
    time.sleep(0.5)
    ann = add("em_fund_announcements",
              "https://api.fund.eastmoney.com/f10/JJGG",
              params={"fundcode": "010803", "pageIndex": 1, "pageSize": 30, "type": 3},
              headers={"Referer": "https://fundf10.eastmoney.com/jjgg_010803.html"},
              independence="eastmoney")
    art = None
    try:
        items = json.loads(requests.get(
            "https://api.fund.eastmoney.com/f10/JJGG",
            params={"fundcode": "010803", "pageIndex": 1, "pageSize": 30, "type": 3},
            headers={**UA, "Referer": "https://fundf10.eastmoney.com/jjgg_010803.html"},
            timeout=15).text).get("Data") or []
        if items:
            art = items[0].get("ID")
            ann["rows"] = len(items)
            ann["sample_keys"] = sorted(items[0].keys())
            ann["sample"] = {"ID": art, "TITLE": items[0].get("TITLE"),
                             "PUBLISHDATEDesc": items[0].get("PUBLISHDATEDesc")}
    except Exception:
        pass
    time.sleep(0.5)
    div = add("em_dividend_announcements",
              "https://api.fund.eastmoney.com/f10/JJGG",
              params={"fundcode": "010803", "pageIndex": 1, "pageSize": 30, "type": 2},
              headers={"Referer": "https://fundf10.eastmoney.com/jjgg_010803.html"},
              independence="eastmoney")
    try:
        items = json.loads(requests.get(
            "https://api.fund.eastmoney.com/f10/JJGG",
            params={"fundcode": "010803", "pageIndex": 1, "pageSize": 30, "type": 2},
            headers={**UA, "Referer": "https://fundf10.eastmoney.com/jjgg_010803.html"},
            timeout=15).text).get("Data") or []
        div["rows"] = len(items)
        div["sample"] = [{"ID": x.get("ID"), "TITLE": x.get("TITLE"),
                          "PUBLISHDATEDesc": x.get("PUBLISHDATEDesc")} for x in items[:3]]
        if items and not art:
            pass
    except Exception:
        pass
    if not art:
        art = "AN202610271830983978"
    time.sleep(0.5)
    add("em_fund_announcement",
        "https://np-cnotice-fund.eastmoney.com/api/content/ann",
        params={"art_code": art, "client_source": "web", "page_index": 1},
        headers={"Referer": "https://fund.eastmoney.com/gonggao/010803,%s.html" % art,
                 "Origin": "https://fund.eastmoney.com", "Accept": "*/*"},
        independence="eastmoney",
        date_field_note="data.notice_content / page_size / art_code；多页需逐页取")
    time.sleep(0.5)
    add("dj_nav", "https://danjuanfunds.com/djapi/fund/nav/history/010803",
        params={"page": 1, "size": 20}, headers={"Referer": "https://danjuanfunds.com/"},
        independence="different_vendor_unverified",
        date_field_note="items[].date/nav/percentage（与东财同值关系未证明独立）")
    time.sleep(0.5)
    add("tx_nav", "https://qt.gtimg.cn/", params={"q": "jj010803"},
        headers={"Referer": "https://gu.qq.com/"},
        independence="different_vendor_unverified",
        date_field_note="供应商自报净值日期；批量最多约40只")
    time.sleep(0.5)
    add("em_index_kline",
        "https://push2his.eastmoney.com/api/qt/stock/kline/get",
        params={"secid": "1.000012", "fields1": "f1,f2,f3", "fields2": "f51,f53",
                "klt": 101, "fqt": 1, "beg": "2025-01-01", "end": "20500101"},
        headers={"Referer": "https://quote.eastmoney.com/"},
        parser=parsers.parse_index_kline, independence="eastmoney")
    print(json.dumps({"checked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                      "sources": OUT}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
