"""中国交易日历（官方表 + 三态判定）。

口径（D-123，Stage 6.19/6.20；2026-12-23 增补推导表）：
  官方年份  trading = 周一至周五且不在法定节假日休市日；周末调休上班不开市。
  推导年份  trading/closed 用国务院放假通知 + 周末休市规则推导（DERIVED_HOLIDAYS），
            state 标 derived，不冒充官方；沪深交易所官方通知发布后以 HOLIDAYS 覆盖。
  unknown   **该年既无官方表也无推导表**——应披露日无法证实，不是"按工作日推断"。

调用方分工（这一点必须分清，混用就是 D-123 要修的那种错）：
  * 覆盖率/到期/发布门禁：认 official 年份与 derived 年份（state=derived 会标来源）；
    只有 unknown 才沿用 coverage_policy.BLOCK_CALENDAR_UNKNOWN 阻断放行，禁止用
    工作日近似给春节/国庆整周休市算"应披露却没披露"。
  * 调度（scheduler / next_run_at / 缺口扫描）：为了不漏跑，unknown 年份仍按
    工作日近似执行——这是**排程近似**，不是交易事实，也不得回灌进门禁。

2026 节假日表来自中国政府网 2025-11-04 发布的《国务院办公厅关于2026年部分节假日
安排的通知》；2027 表来自 2026-11-05 的《国务院办公厅关于2027年部分节假日安排的通知》
（国办发明电〔2026〕10号）+ 周末休市规则（调休上班周末仍不开市），在沪深交易所
2027 官方全年休市通知发布前作为 derived 表使用；2028 及以后未发布前仍按 unknown 阻断。
"""
from __future__ import annotations

from datetime import date

# 休市日（不含周末）。只列法定节假日放假日期，不列调休上班日。
HOLIDAYS: dict[int, frozenset[str]] = {
    2025: frozenset({
        "2025-01-01",
        "2025-01-28", "2025-01-29", "2025-01-30", "2025-01-31",
        "2025-02-03", "2025-02-04",
        "2025-04-04",
        "2025-05-01", "2025-05-02", "2025-05-05",
        "2025-06-02",
        "2025-10-01", "2025-10-02", "2025-10-03", "2025-10-06",
        "2025-10-07", "2025-10-08",
    }),
    2026: frozenset({
        "2026-01-01", "2026-01-02",
        "2026-02-16", "2026-02-17", "2026-02-18", "2026-02-19", "2026-02-20",
        "2026-02-23",
        "2026-04-06",
        "2026-05-01", "2026-05-04", "2026-05-05",
        "2026-06-19",
        "2026-09-25",
        "2026-10-01", "2026-10-02", "2026-10-05", "2026-10-06", "2026-10-07",
    }),
}


# 推导表（非交易所官方通知）：国务院 2027 年放假安排（国办发明电〔2026〕10号，2026-11-05）
# + 周末休市规则（含调休上班的周末也不开市）。只列工作日休市日期，周末由 weekday 判定。
# 沪深交易所 2027 年全年休市通知发布后，应以官方通知复核并替换为 HOLIDAYS。
DERIVED_HOLIDAYS: dict[int, frozenset[str]] = {
    2027: frozenset({
        "2027-01-01",
        "2027-02-05", "2027-02-08", "2027-02-09", "2027-02-10", "2027-02-11", "2027-02-12",
        "2027-04-05",
        "2027-05-03", "2027-05-04", "2027-05-05",
        "2027-06-09",
        "2027-09-15",
        "2027-10-01", "2027-10-04", "2027-10-05", "2027-10-06", "2027-10-07",
    }),
}
DERIVED_SOURCES: dict[int, dict[str, str]] = {
    2027: {
        "source": "国务院办公厅关于2027年部分节假日安排的通知（国办发明电〔2026〕10号，2026-11-05）"
                  " + 周末休市规则（含调休上班周末不开市）",
        "url": "https://www.gov.cn/zhengce/zhengceku/202611/content_7085102.htm",
        "published": "2026-11-05",
        "note": "沪深交易所 2027 官方全年休市通知未发布前的推导表；官方通知发布后覆盖复核",
    },
}


def is_holiday(day: date) -> bool:
    year = day.year
    if year in HOLIDAYS:
        return day.isoformat() in HOLIDAYS[year]
    return day.isoformat() in DERIVED_HOLIDAYS.get(year, frozenset())


# ── 节假日表覆盖度（F-118 / D-123）────────────────────────────────────
# 未登记年份（既无官方表也无推导表）**不做交易日推断**：trading_day_state 返回
# "unknown"，覆盖率/到期/发布门禁按 calendar_unknown_year 阻断。
# 2027 起有国务院通知+周末规则的推导表，门禁可用但 state 标 derived，不冒充官方。
OFFICIAL_YEARS: frozenset[int] = frozenset(HOLIDAYS)
DERIVED_YEARS: frozenset[int] = frozenset(y for y in DERIVED_HOLIDAYS if y not in HOLIDAYS)


def is_official(day: date) -> bool:
    """该日所在年份是否有交易所官方节假日表。"""
    return day.year in OFFICIAL_YEARS


def calendar_source(day: date) -> str:
    """返回 official / derived / unknown。"""
    if day.year in OFFICIAL_YEARS:
        return "official"
    if day.year in DERIVED_YEARS:
        return "derived"
    return "unknown"


def is_known(day: date) -> bool:
    """该日所在年份是否有可用于门禁的日历（官方或推导）。"""
    return day.year in OFFICIAL_YEARS or day.year in DERIVED_YEARS


def coverage(start: date | None = None, days: int = 400) -> dict:
    """未来窗口内节假日表的登记覆盖情况（供 ops_health / CLI 使用）。

    返回 {"start","end","official_years","missing_years","missing_days",
          "first_missing","status","detail"}。
    """
    from datetime import timedelta

    begin = start or date.today()
    end = begin + timedelta(days=max(0, int(days)))
    years = list(range(begin.year, end.year + 1))
    derived = [y for y in years if y in DERIVED_YEARS]
    missing = [y for y in years if y not in OFFICIAL_YEARS and y not in DERIVED_YEARS]
    first_missing = None
    cur = begin
    while cur <= end:
        if not is_known(cur):
            first_missing = cur
            break
        cur += timedelta(days=1)
    return {
        "start": begin.isoformat(),
        "end": end.isoformat(),
        "official_years": sorted(y for y in years if y in OFFICIAL_YEARS),
        "derived_years": derived,
        "missing_years": missing,
        "missing_days": None if first_missing is None else (end - first_missing).days + 1,
        "first_missing": None if first_missing is None else first_missing.isoformat(),
        "status": "ok" if not missing else "warn",
        "detail": ("节假日表覆盖至 %s%s" % (
            end.isoformat(),
            "（%s 为国务院通知+周末休市规则推导，非交易所官方通知）" % "、".join(str(y) for y in derived)
            if derived else "") if not missing else
            "节假日表未登记 %s：这些年份的应披露日无法证实，到期/发布门禁按"
            " calendar_unknown_year 阻断（D-123，禁止按工作日推断放行）；"
            "调度仍按工作日近似运行，需国务院发布后补表"
            % "、".join(str(y) for y in missing)),
    }


TRADING = "trading"
CLOSED = "closed"
UNKNOWN = "unknown"
STATES = (TRADING, CLOSED, UNKNOWN)


def trading_day_state(day: date) -> str:
    """三态交易日判定（门禁与健康页只认这个）。

    "trading" / "closed" 在官方表或推导表年份给出；都没有时返回 "unknown"，
    不按工作日猜——未知就是未知，放行由 coverage_policy 阻断。
    来源区分请用 calendar_source(day)（official / derived / unknown）。
    """
    if not is_known(day):
        return UNKNOWN
    return TRADING if (day.weekday() < 5 and not is_holiday(day)) else CLOSED


def is_trading_day(day: date) -> bool:
    """**仅供调度**的布尔近似：已知年份（official/derived）= 周一至周五且非休市日
    （调休上班仍 False）；完全未知年份（如 2028）按工作日近似返回，只为不漏跑，
    不代表当天真的开市，也不得用于覆盖率/到期/发布判定（那边请用
    trading_day_state，unknown 一律阻断）。"""
    state = trading_day_state(day)
    if state == CLOSED:
        return False
    if state == TRADING:
        return True
    return day.weekday() < 5


def next_trading_day(day: date) -> date:
    from datetime import timedelta
    cur = day
    for _ in range(30):
        if is_trading_day(cur):
            return cur
        cur += timedelta(days=1)
    return cur
