-- 0083: Stage 6.33 筛选输入快照记录真实申购费（按默认 1 万元档的折后/挂牌费率）
-- 旧行保持 NULL；新 run 写入实际可用费率，不再用 has_discount 统一乘 0.1。
ALTER TABLE screen_run_input ADD COLUMN purchase_fee_pct REAL;
