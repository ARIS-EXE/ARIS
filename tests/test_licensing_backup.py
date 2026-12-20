import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from backup.backup_manager import (
    backup_after_licensing_change,
)


class LicensingBackupTests(unittest.TestCase):

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        self.root = Path(temp.name)
        self.profile = self.root / "aris_profile.db"
        self.folder = self.root / "backups"

        self.profile_patch = patch(
            "backup.backup_manager.PROFILE_DB_PATH",
            self.profile
        )

        self.profile_patch.start()
        self.addCleanup(self.profile_patch.stop)

    @patch("backup.backup_manager.create_backup")
    @patch("backup.backup_settings.load_settings")
    def test_configured_folder(
        self,
        load_settings,
        create_backup
    ):
        load_settings.return_value = {
            "enabled": True,
            "backup_folder": str(self.folder),
            "retention_count": 10,
        }

        expected = self.folder / "backup.zip"
        create_backup.return_value = expected

        result = backup_after_licensing_change(
            self.profile
        )

        self.assertEqual(result, expected)

        create_backup.assert_called_once_with(
            str(self.folder)
        )

    @patch("backup.backup_manager.create_backup")
    @patch("backup.backup_settings.load_settings")
    def test_daily_backup_disabled(
        self,
        load_settings,
        create_backup
    ):
        load_settings.return_value = {
            "enabled": False,
            "backup_folder": str(self.folder),
            "retention_count": 10,
        }

        backup_after_licensing_change(
            self.profile
        )

        create_backup.assert_called_once_with(
            str(self.folder)
        )

    @patch("backup.backup_manager.create_backup")
    @patch("backup.backup_settings.load_settings")
    def test_isolated_profile(
        self,
        load_settings,
        create_backup
    ):
        result = backup_after_licensing_change(
            self.root / "isolated.db"
        )

        self.assertIsNone(result)

        load_settings.assert_not_called()
        create_backup.assert_not_called()

    @patch("backup.backup_manager.create_backup")
    @patch("backup.backup_settings.load_settings")
    def test_backup_failure(
        self,
        load_settings,
        create_backup
    ):
        load_settings.return_value = {
            "backup_folder": str(self.folder)
        }

        create_backup.side_effect = OSError(
            "Backup folder unavailable"
        )

        with self.assertRaises(OSError):
            backup_after_licensing_change(
                self.profile
            )

    @patch("backup.backup_manager.create_backup")
    @patch("backup.backup_settings.load_settings")
    def test_settings_failure(
        self,
        load_settings,
        create_backup
    ):
        load_settings.side_effect = OSError(
            "Settings unavailable"
        )

        with self.assertRaises(OSError):
            backup_after_licensing_change(
                self.profile
            )

        create_backup.assert_not_called()


if __name__ == "__main__":
    unittest.main()