"""中国交易日历（官方表 + 三态判定）。

口径（D-123，Stage 6.19/6.20）：
  官方年份  trading = 周一至周五且不在法定节假日休市日；周末调休上班不开市。
  closed    官方年份里的周末/休市日。
  unknown   **该年没有官方节假日表**——应披露日是"证不出来的"，不是"按工作日
            推断出来的"（trading_day_state 返回 "unknown"）。

调用方分工（这一点必须分清，混用就是 D-123 要修的那种错）：
  * 覆盖率/到期/发布门禁：只认 official 年份；拿到 unknown 一律沿用
    coverage_policy.BLOCK_CALENDAR_UNKNOWN 阻断放行，禁止用工作日近似给
    春节/国庆整周休市算"应披露却没披露"。
  * 调度（scheduler / next_run_at / 缺口扫描）：为了不漏跑，unknown 年份仍按
    工作日近似执行——这是**排程近似**，不是交易事实，也不得回灌进门禁。

节假日表来自中国政府网 2025-11-04 发布的《国务院办公厅关于2026年部分节假日
安排的通知》；每年国务院发布下一年安排后必须补表，补表前该年份门禁按 unknown 阻断。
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


def is_holiday(day: date) -> bool:
    return day.isoformat() in HOLIDAYS.get(day.year, frozenset())


# ── 节假日表覆盖度（F-118 / D-123）────────────────────────────────────
# 未登记年份**不做交易日推断**：trading_day_state 返回 "unknown"，覆盖率/到期/
# 发布门禁按 calendar_unknown_year 阻断（不得默认"是交易日"，也不得按工作日近
# 似放行）。只调度为了不漏跑仍按工作日近似执行，并在状态里如实标出来。
OFFICIAL_YEARS: frozenset[int] = frozenset(HOLIDAYS)


def is_official(day: date) -> bool:
    """该日所在年份是否有官方节假日表。False = 结果来自回退规则。"""
    return day.year in OFFICIAL_YEARS


def coverage(start: date | None = None, days: int = 400) -> dict:
    """未来窗口内节假日表的登记覆盖情况（供 ops_health / CLI 使用）。

    返回 {"start","end","official_years","missing_years","missing_days",
          "first_missing","status","detail"}。
    """
    from datetime import timedelta

    begin = start or date.today()
    end = begin + timedelta(days=max(0, int(days)))
    years = list(range(begin.year, end.year + 1))
    missing = [y for y in years if y not in OFFICIAL_YEARS]
    first_missing = None
    cur = begin
    while cur <= end:
        if not is_official(cur):
            first_missing = cur
            break
        cur += timedelta(days=1)
    return {
        "start": begin.isoformat(),
        "end": end.isoformat(),
        "official_years": sorted(y for y in years if y in OFFICIAL_YEARS),
        "missing_years": missing,
        "missing_days": None if first_missing is None else (end - first_missing).days + 1,
        "first_missing": None if first_missing is None else first_missing.isoformat(),
        "status": "ok" if not missing else "warn",
        "detail": ("节假日表覆盖至 %s" % end.isoformat() if not missing else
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

    "trading" / "closed" 只在该年份有官方表时给出；没有官方表返回 "unknown"，
    不按工作日猜——未知就是未知，放行由 coverage_policy 阻断。
    """
    if not is_official(day):
        return UNKNOWN
    return TRADING if (day.weekday() < 5 and not is_holiday(day)) else CLOSED


def is_trading_day(day: date) -> bool:
    """**仅供调度**的布尔近似：官方年份 = 周一至周五且非休市日（调休上班仍 False）；
    未登记年份按工作日近似返回，只为不漏跑，不代表当天真的开市，也不得用于
    覆盖率/到期/发布判定（那边请用 trading_day_state，unknown 一律阻断）。"""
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
