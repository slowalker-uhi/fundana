"""Stage 6.21 D-151：赎回费档天数区间未披露时不得按最贵档计费。"""
import sqlite3
import unittest

from fundana.fees import model as M


def _conn(rows):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE fund_fee_tier (fcode TEXT, kind TEXT, tier_no INTEGER,"
                 " amount_lo_cny REAL, amount_hi_cny REAL, days_lo INTEGER, days_hi INTEGER,"
                 " rate_pct REAL, discount_pct REAL, fixed_cny REAL,"
                 " observed_at TEXT, raw_sha256 TEXT, raw_label TEXT)")
    conn.execute("CREATE TABLE fund_fee_meta (fcode TEXT, redemption_1y_pct REAL,"
                 " redemption_3y_pct REAL)")
    conn.execute("CREATE TABLE fund_nav_daily (fcode TEXT, nav_date TEXT, growth_pct REAL)")
    conn.execute("CREATE TABLE fund_metric (fcode TEXT, period_days INTEGER, total_return_pct REAL,"
                 " mdd_dec REAL, formula_contract TEXT, computed_at TEXT)")
    conn.execute("CREATE TABLE fund_buyable_daily (fcode TEXT, business_date TEXT, buyable_state TEXT)")
    conn.execute("CREATE TABLE fund_holding_policy (fcode TEXT, effective_days INTEGER)")
    conn.execute("INSERT INTO fund_fee_meta VALUES (?,?,?)", (rows[0][0], 1.5, 0.0))
    for r in rows:
        conn.execute("INSERT INTO fund_fee_tier (fcode, kind, tier_no, days_lo, days_hi, rate_pct)"
                     " VALUES (?,?,?,?,?,?)", r)
    return conn


class BandKnownTest(unittest.TestCase):
    def test_band_known_of(self):
        self.assertFalse(M.band_known_of(None, None))
        self.assertTrue(M.band_known_of(None, 6))
        self.assertTrue(M.band_known_of(730, None))
        self.assertTrue(M.band_known_of(7, 364))

    def test_unknown_band_never_matches(self):
        t = M.Tier(tier_no=1, days_lo=None, days_hi=None, rate_pct=1.5, band_known=False)
        self.assertFalse(M._in_days(t, 1))
        self.assertFalse(M._in_days(t, 1000))
        self.assertIsNone(M.pick_redemption([t], 1000))

    def test_unknown_band_blocks_net_return(self):
        conn = _conn([("002603", "purchase", 1, None, None, 1.5),
                      ("002603", "redemption", 1, None, None, 1.5),
                      ("002603", "redemption", 2, None, None, 0.0)])
        q = M.quote(conn, "002603", 10000, 1000)
        self.assertEqual(q.unknown_redemption_tiers, 2)
        self.assertIsNone(q.redemption)
        self.assertIsNone(q.net_return_pct)
        self.assertIn("redemption_band_unknown:2", q.reasons)
        self.assertNotIn("redemption_tier_not_found", q.reasons)
        self.assertEqual(q.user_fit, "compatible_with_cost_unknown")

    def test_partial_band_still_matches(self):
        conn = _conn([("001968", "purchase", 1, None, None, 1.5),
                      ("001968", "redemption", 1, None, 6, 1.5),
                      ("001968", "redemption", 2, None, None, 0.5),
                      ("001968", "redemption", 3, None, None, 0.0)])
        q = M.quote(conn, "001968", 10000, 3)
        self.assertEqual(q.redemption.tier_no, 1)
        self.assertEqual(q.unknown_redemption_tiers, 2)
        self.assertEqual(q.reasons.count("redemption_band_unknown:2"), 0)
        q2 = M.quote(conn, "001968", 10000, 400)
        self.assertIsNone(q2.redemption)
        self.assertIn("redemption_band_unknown:2", q2.reasons)

    def test_full_band_picks_most_specific(self):
        conn = _conn([("003039", "purchase", 1, None, None, 0.0),
                      ("003039", "redemption", 1, None, 6, 1.5),
                      ("003039", "redemption", 2, 7, 364, 0.1),
                      ("003039", "redemption", 3, 365, 729, 0.05),
                      ("003039", "redemption", 4, 730, None, 0.0)])
        q = M.quote(conn, "003039", 10000, 400)
        self.assertEqual(q.redemption.tier_no, 3)
        self.assertEqual(q.unknown_redemption_tiers, 0)
        self.assertTrue(M.as_dict(q)["redemption"]["band_known"])


if __name__ == "__main__":
    unittest.main()
