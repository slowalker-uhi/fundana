"""指标计算身份指纹（Stage 6.21 · D-146）。

F-146 的教训：1,547 条冻结值里有 72 行与当前重算结果不同，量级很小（annual
最大 1.19e-4），但无法回答"为什么不同"——因为当时的指标行只留了一个 nav_sig，
而 nav_sig = sha256(nav_date|unit_nav|growth_pct)，它既不含累计净值、也不含事件、
更不含实现版本。于是三种完全不同的原因会产出同一个签名：

    1) 实现变了（公式/容差/年化基数）
    2) 配置变了（caps / 无风险利率 / MAR / 交易日数）
    3) 经济输入变了（事件表新增分红、date_evidence 过滤改变、口径从 growth 退化到净值差）

本模块给出三层可分离的指纹：

    impl_sha      实际执行实现源码的规范化 sha（去掉注释与空行，保留逻辑）
    config_sha    有效配置（契约 id、caps、rf、MAR、交易日、年化基数）
    calc_sha      上面两层 + 经济输入（nav_sig、口径、观测数、首末日、事件计数）

口径纪律：这是"可解释性"工具，不是"通过性"工具。指纹不同不等于结果错，指纹相同
也不等于经济上正确（例如事件表内容变了但计数没变）；报告里必须写清是哪一层变了。
"""
from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

# 参与计算的实现文件（按依赖顺序）。engine.py 不进指纹：它只做编排与落库，
# 公式/容差/口径都在下面这几个文件里；把编排也纳入会让"加一个日志字段"
# 变成"指标版本变更"，反而模糊了证据。
IMPL_FILES = ("contract.py", "evidence.py", "window.py", "risk.py", "totalreturn.py")

_COMMENT = re.compile(r"#[^\n]*")
_WS = re.compile(r"[ \t]+")


def normalize_source(text: str) -> str:
    """去掉整行/行尾注释与空行，压缩水平空白。保留字符串字面量与逻辑顺序。"""
    out = []
    for line in text.splitlines():
        line = _COMMENT.sub("", line).rstrip()
        if not line.strip():
            continue
        out.append(_WS.sub(" ", line))
    return "\n".join(out)


@lru_cache(maxsize=4)
def implementation_sha(package_dir: str | None = None) -> str:
    base = Path(package_dir) if package_dir else Path(__file__).resolve().parent
    h = hashlib.sha256()
    for name in IMPL_FILES:
        f = base / name
        try:
            src = f.read_text(encoding="utf-8")
        except OSError:
            src = ""
        h.update(name.encode())
        h.update(normalize_source(src).encode())
    return h.hexdigest()[:32]


def config_sha(*, contract_id: str, caps: dict, risk_free_rate: float, mar: float,
               trading_days: int, annualization_days: float, periods: tuple[int, ...]) -> str:
    payload = {"contract": contract_id,
               "caps": {k: float(v) for k, v in sorted((caps or {}).items())},
               "rf": float(risk_free_rate), "mar": float(mar),
               "trading_days": int(trading_days),
               "annualization_days": float(annualization_days),
               "periods": list(periods)}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"))
                          .encode()).hexdigest()[:32]


def calc_sha(*, nav_sig: str, contract_id: str, caps: dict, risk_free_rate: float,
             mar: float, trading_days: int, period_days: int, basis: str,
             n_obs: int, first_date: str | None, last_date: str | None,
             events_applied: int = 0, event_returns: int = 0,
             annualization_days: float | None = None) -> str:
    from . import contract as _c
    cfg = config_sha(contract_id=contract_id, caps=caps, risk_free_rate=risk_free_rate,
                     mar=mar, trading_days=trading_days,
                     annualization_days=(annualization_days
                                         if annualization_days is not None
                                         else _c.ANNUALIZATION_BASIS_DAYS),
                     periods=_c.PERIODS)
    payload = {"impl": implementation_sha(), "cfg": cfg, "nav_sig": nav_sig,
               "period_days": int(period_days), "basis": basis, "n_obs": int(n_obs),
               "first": first_date, "last": last_date,
               "events_applied": int(events_applied or 0),
               "event_returns": int(event_returns or 0)}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"))
                          .encode()).hexdigest()[:32]


def fingerprint_report() -> dict:
    """给报告用：impl 指纹与文件级归一化长度，便于复现"指纹为什么变了"。"""
    base = Path(__file__).resolve().parent
    files = {}
    for name in IMPL_FILES:
        try:
            raw = (base / name).read_text(encoding="utf-8")
        except OSError:
            files[name] = None
            continue
        norm = normalize_source(raw)
        files[name] = {"norm_sha256": hashlib.sha256(norm.encode()).hexdigest()[:32],
                       "norm_lines": norm.count("\n") + 1}
    return {"impl_sha": implementation_sha(), "files": files,
            "note": "normalized: comments and blank lines removed, whitespace collapsed"}
