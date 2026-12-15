"""forward._f 配置读取回归：Config.get(*keys, default=None) 的第二个位置参数是键，不是默认值。"""
import types
import unittest

from fundana import forward


class _Cfg:
    def __init__(self, app):
        self.app = app

    def get(self, *keys, default=None):
        node = self.app
        for k in keys:
            if not isinstance(node, dict) or k not in node:
                return default
            node = node[k]
        return node


class TestForwardCfg(unittest.TestCase):
    def test_config_with_forward_section(self):
        cfg = _Cfg({"forward": {"horizons_days": [30, 90]}})
        self.assertEqual(forward._f(cfg, "horizons_days", [30, 90, 180, 365]), [30, 90])
        self.assertEqual(forward._f(cfg, "missing", 7), 7)

    def test_config_without_forward_section(self):
        cfg = _Cfg({})
        self.assertEqual(forward._f(cfg, "horizons_days", [30]), [30])

    def test_plain_dict_config(self):
        cfg = {"forward": {"horizons_days": [30]}}
        self.assertEqual(forward._f(cfg, "horizons_days", [90]), [30])

    def test_none_config(self):
        self.assertEqual(forward._f(None, "x", "d"), "d")


if __name__ == "__main__":
    unittest.main()
