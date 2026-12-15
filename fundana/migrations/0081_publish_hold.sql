-- 0081（Stage 6.22 / D-157 / OPS-01）：独立发布暂停状态（publish hold）。
-- 目的：把「暂停正式 publication」与「停止 scheduler 采集」彻底分开。
--   * publish_hold 单行表（hold_id=1）：任何正式发布入口在 commit 前必须读它；
--   * active=1 时不得写入新 publication、不得切换指针，force 也不能静默解除；
--   * 解除只允许显式 release（带 actor + reason + 证据），并留事件台账。
--   * 采集/指标/备份/缺口/前瞻刷新不受 hold 影响。
CREATE TABLE IF NOT EXISTS publish_hold(
  hold_id INTEGER PRIMARY KEY CHECK (hold_id = 1),
  active INTEGER NOT NULL DEFAULT 0,
  scope TEXT NOT NULL DEFAULT 'formal_publication',
  reason TEXT,
  release_conditions TEXT,
  set_at TEXT,
  set_by TEXT,
  released_at TEXT,
  released_by TEXT,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS publish_hold_event(
  event_id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL,
  action TEXT NOT NULL,          -- activate / release / blocked_attempt / no_change
  actor TEXT,
  run_id TEXT,
  entrypoint TEXT,
  reason TEXT,
  detail_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_publish_hold_event_at ON publish_hold_event(at);
CREATE INDEX IF NOT EXISTS idx_publish_hold_event_action ON publish_hold_event(action, at);
