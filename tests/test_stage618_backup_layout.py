"""Stage 6.18：备份目录布局（历史嵌套包装目录）回归。

真实事故：4 份 PROTECTED 备份被放在 backups/<别名>/<时间戳>-<标签>/ 两层路径里，
旧的 prune_old / latest 只扫顶层，既看不到它们的保护标记，也不会把它们算进保留名额。
本测试锁住修好后的行为，避免以后清理逻辑又只看一层。
"""
import json
import tempfile
import unittest
from pathlib import Path

from fundana import backup


def _make(parent: Path, name: str, *, valid=True, protected=False) -> Path:
    path = parent / name
    path.mkdir(parents=True)
    (path / "manifest.json").write_text(
        json.dumps({"valid": valid, "created_at": "2026-12-13T00:00:00+08:00"},
                   ensure_ascii=False), encoding="utf-8")
    (path / "fundana.db").write_bytes(b"x")
    if protected:
        backup.protect(path)
    return path


class IterBackupsTest(unittest.TestCase):
    def test_flat_backup_is_listed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            flat = _make(root, "20261213T090000-daily")
            self.assertEqual(backup.iter_backups(root), [flat])

    def test_nested_wrapper_child_is_listed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wrapper = root / "prod-pre106"
            wrapper.mkdir()
            inner = _make(wrapper, "20261210T162718-pre-1.0.6")
            self.assertEqual(backup.iter_backups(root), [inner])

    def test_non_backup_directories_are_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "empty-wrapper").mkdir()
            (root / "junk").mkdir()
            (root / "junk" / "notes.txt").write_text("x", encoding="utf-8")
            self.assertEqual(backup.iter_backups(root), [])

    def test_missing_root_is_empty(self):
        probe = Path(tempfile.gettempdir()) / "no-such-dir-stage618"
        self.assertEqual(backup.iter_backups(probe), [])


class NestedRetentionTest(unittest.TestCase):
    def test_default_retention_keeps_only_latest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i in range(1, 4):
                _make(root, "2026121%dT090000-daily" % i)
            removed = backup.prune_old(root)
            left = sorted(p.name for p in root.iterdir() if p.is_dir())
            self.assertEqual(left, ["20261213T090000-daily"])
            self.assertEqual(len(removed), 2)

    def test_nested_protected_backup_survives_prune(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wrapper = root / "prod-pre106"
            wrapper.mkdir()
            inner = _make(wrapper, "20261210T162718-pre-1.0.6", protected=True)
            for i in range(6):
                _make(root, "2026121%dT090000-daily" % (i + 1))
            backup.prune_old(root, keep_daily=1, keep_weekly=1)
            self.assertTrue(inner.is_dir(), "嵌套的 PROTECTED 备份不能被清理")
            self.assertTrue((inner / "PROTECTED").is_file())

    def test_nested_unprotected_backup_is_pruned_and_wrapper_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wrapper = root / "old-alias"
            wrapper.mkdir()
            inner = _make(wrapper, "20260101T090000-daily")
            _make(root, "20261213T090000-daily")
            removed = backup.prune_old(root, keep_daily=1, keep_weekly=1)
            self.assertIn(inner.name, removed)
            self.assertFalse(inner.exists())
            self.assertFalse(wrapper.exists(), "清空后的包装目录不应留下空壳")

    def test_latest_sees_nested_newer_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make(root, "20261201T090000-daily")
            wrapper = root / "alias"
            wrapper.mkdir()
            newest = _make(wrapper, "20261213T090000-pre-1.0.30", protected=True)
            self.assertEqual(backup.latest(root), newest)

    def test_invalid_manifest_is_still_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make(root, "20261210T090000-daily", valid=False)
            _make(root, "20261213T090000-daily")
            self.assertEqual(backup.latest(root).name, "20261213T090000-daily")


if __name__ == "__main__":
    unittest.main()
