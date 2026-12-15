"""D-158：日表多契约盘点与"单版本读取"守卫的契约测试。

真实缺陷是：同一 as_of 上 12.1 与 12.2 并存（12-11 实测 62,265 行属于 12.2）。
这些行必须保留，但任何一次评估只能读一个契约，且"混了母体"这件事要能被数出来。
"""
import sqlite3
import unittest

from fundana import db
from fundana.metrics import contract_audit as C


class TestContractInventory(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        db.migrate(self.conn)

    def _row(self, code, contract, as_of="2026-12-11", period=365, value=1.0):
        self.conn.execute(
            "INSERT INTO fund_metric_daily(fcode, as_of, period_days, formula_contract,"
            " n_obs, annual_dec, computed_at) VALUES(?,?,?,?,?,?,?)",
            (code, as_of, period, contract, 240, value, as_of + "T22:00:00+08:00"))
        self.conn.commit()

    def test_duplicate_keys_across_contracts_are_counted(self):
        self._row("000001", "fundana-risk-2026.12.1")
        self._row("000001", "fundana-risk-2026.12.2")
        self._row("000002", "fundana-risk-2026.12.2")
        inv = C.inventory(self.conn, "2026-12-11")
        self.assertEqual(inv["contract_count"], 2)
        self.assertFalse(inv["single_contract"])
        self.assertEqual(inv["cross_contract_duplicate_keys"], 1)   # 000001 两条契约
        by_contract = {c["contract"]: c for c in inv["contracts"]}
        self.assertEqual(by_contract["fundana-risk-2026.12.1"]["rows"], 1)
        self.assertEqual(by_contract["fundana-risk-2026.12.2"]["rows"], 2)

    def test_single_contract_marks_unique(self):
        self._row("000001", "fundana-risk-2026.12.2")
        inv = C.inventory(self.conn)
        self.assertTrue(inv["single_contract"])
        self.assertEqual(inv["cross_contract_duplicate_keys"], 0)

    def test_read_one_requires_explicit_contract(self):
        with self.assertRaises(ValueError):
            C.read_one(self.conn, "2026-12-11", "")

    def test_run_contract_reports_other_contracts(self):
        self.conn.execute(
            "INSERT INTO screen_run(run_id, profile, config_hash, code_version,"
            " formula_contract, status, created_at, business_date, screen_contract,"
            " nav_as_of, metric_as_of)"
            " VALUES('r1','bond_v1','c','v','fundana-risk-2026.12.1','done',"
            "'2026-12-12T22:58:00+08:00','2026-12-11','screen-bond-v11-2026.12.7',"
            "'2026-12-11','2026-12-11')")
        self._row("000001", "fundana-risk-2026.12.1")
        self._row("000001", "fundana-risk-2026.12.2")
        out = C.run_contract(self.conn, "r1", formal_contract="fundana-risk-2026.12.2")
        self.assertEqual(out["run_contract"], "fundana-risk-2026.12.1")
        self.assertEqual(out["other_contracts_at_as_of"], ["fundana-risk-2026.12.2"])
        self.assertFalse(out["aligned_with_formal"])
        self.assertEqual(out["cross_contract_duplicate_keys"], 1)


if __name__ == "__main__":
    unittest.main()
