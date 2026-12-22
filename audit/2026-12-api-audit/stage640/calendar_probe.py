import json
from datetime import date
from fundana import cn_calendar
print(json.dumps(cn_calendar.coverage(date(2026,12,22), days=400), ensure_ascii=False, default=str))
print('2027-01-01', cn_calendar.trading_day_state(date(2027,1,1)))
