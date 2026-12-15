import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backup import restore_transaction as rt


def make_db(path, value):
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE sample (value TEXT)")
        db.execute("INSERT INTO sample VALUES (?)", (value,))
    # Explicitly close all SQLite handles before testing file replacement.
    db.close()


def read_db(path):
    with sqlite3.connect(path) as db:
        value = db.execute("SELECT value FROM sample").fetchone()[0]
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    db.close()
    return value


class RestoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.root = base / "live"
        self.root.mkdir()
        staged = base / "staged"
        staged.mkdir()
        for name in rt.DB_NAMES:
            make_db(self.root / name, "original")
            make_db(staged / name, "restored")
        (self.root / "product_images").mkdir()
        (self.root / "product_images" / "old.jpg").write_bytes(b"old")
        (staged / "product_images").mkdir()
        (staged / "product_images" / "new.jpg").write_bytes(b"new")
        self.prepared = dict(inventory_path=staged / rt.DB_NAMES[0],
                             profile_path=staged / rt.DB_NAMES[1],
                             images_path=staged / "product_images")
        self.original = {name: (self.root / name).read_bytes() for name in rt.DB_NAMES}

    def assert_original(self, images=True):
        for name, content in self.original.items():
            self.assertEqual((self.root / name).read_bytes(), content)
            self.assertEqual(read_db(self.root / name), "original")
        if images:
            self.assertEqual([p.name for p in (self.root / "product_images").iterdir()], ["old.jpg"])
            self.assertEqual((self.root / "product_images" / "old.jpg").read_bytes(), b"old")
        else:
            self.assertFalse((self.root / "product_images").exists())
        self.assertFalse((self.root / rt.PENDING_NAME).exists())

    def test_success(self):
        rt.install_prepared_restore(self.root, self.prepared)
        for name in rt.DB_NAMES:
            self.assertEqual(read_db(self.root / name), "restored")
        self.assertEqual([p.name for p in (self.root / "product_images").iterdir()], ["new.jpg"])
        self.assertFalse(rt.recover_interrupted_restore(self.root))

    def test_no_archived_images(self):
        self.prepared["images_path"] = self.root / "missing"
        rt.install_prepared_restore(self.root, self.prepared)
        self.assertEqual(list((self.root / "product_images").iterdir()), [])

    def test_install_failure(self):
        move = rt._move
        def fail(source, target):
            if source.parent.name == "new" and source.name == rt.DB_NAMES[1]:
                raise OSError("simulated failure installing second DB")
            move(source, target)
        with patch.object(rt, "_move", side_effect=fail):
            with self.assertRaises(rt.RestoreTransactionError):
                rt.install_prepared_restore(self.root, self.prepared)
        self.assert_original()

    def test_failure_when_original_images_absent(self):
        (self.root / "product_images" / "old.jpg").unlink()
        (self.root / "product_images").rmdir()
        move = rt._move
        def fail(source, target):
            if source.name == rt.PENDING_NAME:
                # All restored files installed, but commit did not complete.
                if not getattr(fail, "failed", False):
                    fail.failed = True
                    raise OSError("simulated commit failure")
            move(source, target)
        with patch.object(rt, "_move", side_effect=fail):
            with self.assertRaises(rt.RestoreTransactionError):
                rt.install_prepared_restore(self.root, self.prepared)
        self.assert_original(images=False)

    def test_interrupted_rollback(self):
        move = rt._move
        def fail(source, target):
            if (source.parent.name == "new" and source.name == rt.DB_NAMES[1]) or (source.parent.name == "old" and source.name == rt.DB_NAMES[0]):
                raise OSError("simulated failure")
            move(source, target)
        with patch.object(rt, "_move", side_effect=fail):
            with self.assertRaises(rt.RestoreTransactionError):
                rt.install_prepared_restore(self.root, self.prepared)
        self.assertTrue((self.root / rt.PENDING_NAME).exists())
        self.assertTrue(rt.recover_interrupted_restore(self.root))
        self.assert_original()
        self.assertFalse(rt.recover_interrupted_restore(self.root))

    def test_process_crash(self):
        # A child process really exits without executing exception handlers.
        code = '''
import os, sys
from pathlib import Path
from backup import restore_transaction as rt
root, inventory, profile, images = map(Path, sys.argv[1:])
move = rt._move
def crash(source, target):
    move(source, target)
    if source.parent.name == "new" and source.name == rt.DB_NAMES[0]:
        os._exit(73)
rt._move = crash
rt.install_prepared_restore(root, dict(inventory_path=inventory, profile_path=profile, images_path=images))
'''
        result = subprocess.run([sys.executable, "-c", code, str(self.root),
                                 *(str(self.prepared[k]) for k in ("inventory_path", "profile_path", "images_path"))],
                                cwd=Path(__file__).resolve().parent, check=False)
        self.assertEqual(result.returncode, 73)
        self.assertTrue((self.root / rt.PENDING_NAME).exists())
        self.assertTrue(rt.recover_interrupted_restore(self.root))
        self.assert_original()

    def test_sidecar_blocks_install(self):
        sidecar = self.root / (rt.DB_NAMES[0] + "-wal")
        sidecar.write_bytes(b"test")
        with self.assertRaises(rt.RestoreTransactionError):
            rt.install_prepared_restore(self.root, self.prepared)
        self.assertEqual(sidecar.read_bytes(), b"test")
        sidecar.unlink()
        self.assert_original()

    def test_missing_prepared_db(self):
        self.prepared["profile_path"].unlink()
        with self.assertRaises(rt.RestoreTransactionError):
            rt.install_prepared_restore(self.root, self.prepared)
        self.assert_original()


if __name__ == "__main__":
    unittest.main(verbosity=2)
