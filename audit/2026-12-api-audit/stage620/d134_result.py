
"""D-134 结果汇总（只读）：把回填前后状态、差异清单、约束落实写成 d134_result.json。"""
import sqlite3, json, datetime, sys
sys.path.insert(0, "/app")
from fundana.fees.model import Tier, pick_redemption

conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
sel = json.load(open("/tmp/d134_selection.json"))
after = json.load(open("/tmp/d134_after.json"))
codes = [x["code"] for x in sel["selected"]]
qm = ",".join("?" * len(codes))
meta = {r["fcode"]: dict(r) for r in conn.execute("SELECT * FROM fund_fee_meta WHERE fcode IN (%s)" % qm, codes)}

def tiers_of(p):
    return [Tier(**{k: t.get(k) for k in Tier.__dataclass_fields__}) for t in (p.get("redemption") or [])]

diff_mgr, diff_red, not_day = [], [], []
for item in sel["selected"]:
    c = item["code"]
    latest = max(item["obs"], key=lambda o: o["available_at"])
    op = latest["parsed"].get("operating") or {}
    m = meta.get(c)
    if not m:
        diff_mgr.append({"code": c, "reason": "no_fund_fee_meta"})
        continue
    d = {}
    for k in ("mgr_fee_pct", "trust_fee_pct", "sales_fee_pct"):
        a, b = op.get(k), m.get(k)
        if (a is None) != (b is None) or (a is not None and abs(float(a) - float(b)) > 1e-9):
            d[k] = {"archive": a, "meta": b}
    if d:
        diff_mgr.append({"code": c, "archive_available_at": latest["available_at"],
                         "meta_observed_at": m.get("observed_at"), "diffs": d})
    ts = tiers_of(latest["parsed"])
    if any(t.days_lo is not None or t.days_hi is not None for t in ts):
        t1 = pick_redemption(ts, 365)
        r1 = None if t1 is None else t1.rate_pct
        if (r1 is None) != (m.get("redemption_1y_pct") is None) or (
                r1 is not None and abs(float(r1) - float(m["redemption_1y_pct"])) > 1e-9):
            diff_red.append({"code": c, "archive": r1, "meta": m.get("redemption_1y_pct"),
                             "meta_observed_at": m.get("observed_at")})
    else:
        not_day.append(c)

changed = []
for item in sel["selected"]:
    if not item["changed"]:
        continue
    obs = sorted(item["obs"], key=lambda o: o["available_at"])
    a, b = obs[0], obs[-1]
    def snap(p):
        return {"operating": p.get("operating"),
                "purchase": [[t.get("amount_lo_cny"), t.get("amount_hi_cny"), t.get("rate_pct"),
                              t.get("discount_pct"), t.get("fixed_cny")] for t in (p.get("purchase") or [])],
                "redemption": [[t.get("days_lo"), t.get("days_hi"), t.get("rate_pct")] for t in (p.get("redemption") or [])]}
    changed.append({"code": item["code"], "from": a["available_at"], "to": b["available_at"],
                    "sha_from": a["sha256"][:12], "sha_to": b["sha256"][:12],
                    "before": snap(a["parsed"]), "after": snap(b["parsed"])})

rows_by_code = {r["fcode"]: r["n"] for r in conn.execute(
    "SELECT fcode, COUNT(*) n FROM fund_fee_term WHERE source='em_jjfl_archive' GROUP BY fcode")}
term_dates = [r["d"] for r in conn.execute(
    "SELECT DISTINCT substr(available_at,1,10) d FROM fund_fee_term WHERE source='em_jjfl_archive' ORDER BY d")]
null_band = conn.execute("SELECT COUNT(*) n FROM fund_fee_term WHERE source='em_jjfl_archive'"
                         " AND fee_kind='redeem' AND band_low_days IS NULL AND band_high_days IS NULL").fetchone()["n"]
redeem_rows = conn.execute("SELECT COUNT(*) n FROM fund_fee_term WHERE source='em_jjfl_archive'"
                           " AND fee_kind='redeem'").fetchone()["n"]

result = {
    "task": "D-134 首批历史费率回填",
    "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    "verdict": {
        "contract_effective_date_history": "not_backfillable",
        "reason_effective_date": "em_jjfl 页面无任何日期字段（实测 0 个 20xx-xx-xx 日期串、0 处“生效/更新”文案）；source_registry 无公告/合同源",
        "observation_time_pit_history": "backfilled_partial",
        "reason_observation": "raw_object 存了 8,899 份 em_jjfl 原始响应（7 个抓取日），可按真实 fetched_at 还原观测时点条款",
        "fabrication": "none: effective_from 全 NULL；available_at 全部取自 raw_object.fetched_at",
    },
    "numbers": {
        "fund_total": 9219,
        "fund_fee_meta_rows": after["counts_after"]["fund_fee_meta"],
        "fund_fee_meta_funds": conn.execute("SELECT COUNT(DISTINCT fcode) FROM fund_fee_meta").fetchone()[0],
        "funds_without_fee_meta": 776,
        "funds_without_fee_meta_active": 634,
        "funds_without_fee_meta_liquidated": 142,
        "orphan_fee_meta_rows": 201,
        "meta_null_mgr": conn.execute("SELECT COUNT(*) FROM fund_fee_meta WHERE mgr_fee_pct IS NULL").fetchone()[0],
        "meta_null_redemption_1y": conn.execute("SELECT COUNT(*) FROM fund_fee_meta WHERE redemption_1y_pct IS NULL").fetchone()[0],
        "archive_jjfl_rows": 8899,
        "archive_jjfl_funds": 8644,
        "archive_multi_obs_funds": 254,
        "archive_changed_funds": 5,
        "backfilled_funds": 200,
        "backfilled_observations": sum(x["n_obs"] for x in sel["selected"]),
        "backfilled_rows": after["write"]["term_rows_source_total"],
        "backfilled_rows_attempted": after["write"]["rows_attempted"],
        "duplicate_fetch_rows_collapsed": after["write"]["rows_attempted"] - after["write"]["term_rows_source_total"],
        "term_rows_before": after["counts_before"]["fund_fee_term"],
        "term_rows_after": after["counts_after"]["fund_fee_term"],
        "term_available_dates": term_dates,
        "redeem_rows_not_day_addressable": null_band,
        "redeem_rows_total": redeem_rows,
    },
    "gap_breakdown": {
        "by_type_status": [
            {"type_text": "债券型-混合二级", "status": "active", "n": 185},
            {"type_text": "债券型-长债", "status": "active", "n": 144},
            {"type_text": "债券型-中短债", "status": "active", "n": 129},
            {"type_text": "债券型-长债", "status": "liquidated", "n": 75},
            {"type_text": "指数型-固收", "status": "active", "n": 74},
            {"type_text": "债券型-混合一级", "status": "active", "n": 65},
            {"type_text": "债券型-混合二级", "status": "liquidated", "n": 31},
            {"type_text": "债券型-利率债", "status": "active", "n": 27},
            {"type_text": "指数型-固收", "status": "liquidated", "n": 22},
            {"type_text": "债券型-信用债", "status": "active", "n": 10},
        ],
        "never_fetched": 633,
        "only_parse_failed": 143,
        "parse_failed_error": "jjfl 未找到费率表（144 次，页面无费率表，多为已清盘/封闭式）",
        "future_estab_date_placeholder": 24,
    },
    "constraints": after["constraint"],
    "diffs": {
        "api_fee_schedule_changed_codes": after["api_diff_codes"],
        "api_note": "/api/v1/funds/{code} 的 fee_schedule 读 fund_fee_meta + fund_fee_tier；本次只写 fund_fee_term，故 0 变化",
        "meta_vs_archive_mgr_trust_sales": diff_mgr,
        "meta_vs_archive_redemption_1y_day_addressable": diff_red,
        "redemption_not_day_addressable_codes": len(not_day),
    },
    "changed_funds_pit": changed,
    "per_code": {c: {"obs": x["obs"], "rows": x["rows"], "dates": x["dates"]}
                 for c, x in after["write"]["per_code"].items()},
    "limitations": [
        "jjfl 只有“当前条款”，没有生效日；effective_from 全 NULL，任何“自某日起执行”的说法都缺证据",
        "观测窗口只有 2026-10-31 ~ 2026-12-11 的 3 个归档日（另有 11-01/11-03/11-05/11-06 零星），不能还原更早的费率历史",
        "254 只多观测基金里只有 5 只出现过真实数值变化，其余是同一份条款被重复抓取",
        f"赎回条款 {null_band}/{redeem_rows} 行档位无 days_lo/days_hi（页面用“持续持有期少于7日”这类文案），不可按天定位",
        "terms_from_fee_term 消费侧把 NULL band 当作无区间限制，对上述不可定位条款会给出过宽结论（回填未改消费侧）",
    ],
    "rollback": "DELETE FROM fund_fee_term WHERE source='em_jjfl_archive';  -- 回填前 fund_fee_term 共 28 行（source='em_jjfl'，3 只基金），未被本次触碰",
}
json.dump(result, open("/tmp/d134_result.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps({"rows": result["numbers"]["backfilled_rows"],
                  "mgr_diffs": len(diff_mgr), "red_diffs": len(diff_red),
                  "not_day": len(not_day), "changed": len(changed),
                  "api_diff": len(after["api_diff_codes"]),
                  "bytes": len(json.dumps(result, ensure_ascii=False))}, ensure_ascii=False))
