"""指标契约：公式版本、周期定义、rf 与封顶。任何改变数值的修改都必须升版。"""
from __future__ import annotations

# F-46/F-47（Stage 6.8）改了收益还原链与 sortino 口径，数值会变，必须升版：
# 新旧指标不得混进同一分位母体，冻结阈值与 publication 都要能追到契约版本。
# F-148（Stage 6.21）改了"单位与累计同比例跳变"的处理规则 —— 真实行情不再被丢、
# 标准因子/单位切换记 0 收益、缺 growth 或伪零按净值还原、极端台阶隔离，数值会变，
# 因此再次升版到 2026.12.2。
FORMULA_CONTRACT = "fundana-risk-2026.12.6"
# 2026.12.3 起普通交易日以四位单位净值环比计算总收益，事件式处理分红/拆分；
# 旧版本保留可复现，新版本不得与旧指标混入同一分位/筛选母体。
# 2026.12.5：高频伪分配检测改为按“累计分配 d=acc−unit 的漂移占比”判定，
# 修复 010803/472007/008875 等真实分红基金长周期被误判回退 growth 的回归。
# 2026.12.6：剔除孤立“累计分配尖峰”脏行（006934/009284 周日异常观测），
# 剔除后 d 仍下降的窗口拒绝模型并退回 growth（000465 定期支付 178 次伪分配）。
PRECISION_RETURN_CONTRACTS = frozenset({FORMULA_CONTRACT})
STANDARD_METRIC_CLAIM = False

# 周期（自然日）→ 契约键
PERIODS: dict[int, str] = {
    7: "1w", 30: "1m", 90: "3m", 180: "6m", 365: "1y",
    730: "2y", 1095: "3y", 1460: "4y", 1825: "5y",
}

MIN_POINTS_FLOOR_SHORT = 3      # 7 日窗口
MIN_POINTS_FLOOR_DEFAULT = 10   # 其余窗口
MIN_POINTS_RATIO = 0.8
# 采样节奏：用观测间隔的 p75（而非中位数）作为节奏。混合披露（开放期日更 + 封闭期周更）
# 的中位数会落在 1 天，p75 才反映"至少 75% 的间隔不超过几天"，见 ADR-027。
CADENCE_DAILY_MAX_GAP_DAYS = 3
CADENCE_MIN_POINTS_RATIO = 0.8
TRADING_DAYS_PER_YEAR = 252
ANNUALIZATION_BASIS_DAYS = 365.25
CAPS = {"sharpe": 5.0, "sortino": 10.0, "calmar": 20.0}

CONTRACT_NOTES = {
    "return_basis": "unit_nav_total_return(首选：单位净值环比+事件式复权) > daily_growth_pct(旧版) > accum_proxy > price_return_proxy",
    "precision_returns": "2026.12.3 起普通交易日按四位单位净值环比计经济收益；登记事件按 (nav×split+dividend)/prev_nav；"
                         "未登记分配仅在 Δacc−Δnav>0 且可信区间内由 Δacc/prev_nav 推得并计入 partial；"
                         "acc=k·unit(k≠1) 的结构性比例不当作分红；供应商两位增长率不再作为连续日主口径",
    "annualization": "annual = wealth**(365.25/D) - 1；D = 首个收益的基期日到末观测的自然日"
                     "（window.return_span_days，无收益时退回 span_days）。与分子区间必须同源",
    "volatility": "sample_std(ddof=1) * sqrt(freq)，freq = max(1, min(252, n/Y))",
    "sharpe": "(annual - rf) / vol；同时存 sharpe_t = (mean/std)*sqrt(n)",
    "sortino": "(annual - MAR) / downside_dev；downside_dev = sqrt(mean(min(r - mar_per, 0)^2)) * sqrt(freq)，"
               "mar_per = (1+MAR)^(1/freq) - 1（复利折算，2026.12.1 起）。"
               "分子分母同用 MAR，rf 只用于 sharpe。零下行 → NULL(zero_downside)，不回退 vol*0.1",
    "return_series": "禁止零补齐：growth 缺失且无法用净值/累计净值还原的观测直接丢弃并计 dropped_obs；"
                     "跨缺口按净值水平差还原整段收益，不拆成假的单日收益；首行无基期时不计收益。"
                     "2026.12.2 起：单位与累计同比例跳变按证据分类 —— growth 与环比一致按行情计入，"
                     "标准因子/10^k 单位切换记 0 收益，缺 growth 或 growth 恒 0 按单位净值环比还原"
                     "(DERIVED_LEVEL)，|单步|>50% 且间隔<=30 天且无事件一律隔离(unconfirmed)",
    "max_gap": "窗口内最大观测间隔上限 = min(period//3 且 7~45, config risk.max_gap_days)；"
               "配置只能收紧不能放宽（放宽会把停牌/长假定为连续序列）",
    "calmar": "annual / mdd；单一版本，不再使用 (ret-rf)/max(mdd, 风格地板)",
    "drawdown": "peak 含初始财富 1.0；max_drawdown_duration 单位=净值观测数",
    "var": "VaR95/VaR99 = 日收益 5%/1% 分位（线性插值）；CVaR5 = 收益 <= VaR95 的均值",
    "caps": "显示层封顶 ±5/±10/±20，raw_* 与 *_cap_hit 同存",
    "mar_source": "config risk.mar（年化最低可接受收益，默认 0 = 资本保全）；risk_free_rate 只服务 sharpe",
    "zero_drawdown": "mdd == 0 属合法但不可比形态：calmar 为 NULL 且 reason=zero_drawdown，"
                     "筛选层按 not_applicable 处理（不判 missing、不因零分母判差；可比性另有 zero_risk 旗标）",
    "min_points": "max(floor, ceil(0.8*252*days/365))；观测间隔 p75 > 3 天时改按 ceil(0.8*days/p75_gap)（只放宽不收紧）",
    "growth_reconstruction": "growth_pct 为 0 但单位净值相对上一观测变动 >1e-6 时判为伪零，改用 nav 环比（累计净值口径更接近时优先 acc）",
    "step_evidence": "nav_step_evidence 逐事件留痕：step_class ∈ VERIFIED_CORPORATE_ACTION/VERIFIED_MARKET_MOVE/"
                     "VENDOR_CONSISTENT/DERIVED_LEVEL/CONFLICT/INSUFFICIENT_EVIDENCE；窗口内有 drop_unconfirmed 步时"
                     "return_evidence=unconfirmed 且风险指标置 NULL，不发布基于不确定收益链的数值",
    "daily_win_rates": "positive=上涨日占比；flat=0.00%持平日占比；non_negative=(上涨+持平)日占比。低波动债基的 0.00% 日不是亏损日，门槛与打分使用 non_negative，positive 仅展示。",
}