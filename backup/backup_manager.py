import json
import sqlite3
import shutil
import tempfile
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from app_paths import (
    DB_PATH,
    PROFILE_DB_PATH,
    IMAGE_DIR,
    DEFAULT_BACKUP_DIR,
)

from licensing.profile_manager import load_profile
from licensing.ownership import read_database_owner


BACKUP_DIR = DEFAULT_BACKUP_DIR
BACKUP_FORMAT_VERSION = 2


def _copy_database(source_path, target_path):
    source_path = Path(source_path).resolve()

    if not source_path.is_file():
        raise FileNotFoundError(
            f"Файл базы данных не найден:\n{source_path}"
        )

    with closing(sqlite3.connect(
        source_path.as_uri() + "?mode=ro",
        uri=True
    )) as source:
        with closing(sqlite3.connect(target_path)) as target:
            source.backup(target)

            if target.execute(
                "PRAGMA integrity_check"
            ).fetchall() != [("ok",)]:
                raise RuntimeError(
                    f"Ошибка целостности БД: {source_path.name}"
                )


def create_backup(backup_dir=None):
    folder = Path(BACKUP_DIR if backup_dir is None else backup_dir)
    folder.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as temp_dir:
        temp_dir = Path(temp_dir)

        temp_db = temp_dir / "rc_inventory.db"
        temp_profile = temp_dir / "aris_profile.db"

        _copy_database(DB_PATH, temp_db)
        _copy_database(PROFILE_DB_PATH, temp_profile)

        owner = read_database_owner(temp_db)
        state = load_profile(temp_profile)

        if owner is None or state is None:
            raise RuntimeError(
                "Отсутствует профиль или владелец БД."
            )

        profile = state["profile"]

        if (
            owner["email"] != profile["email"]
            or owner["account_id"] != profile["account_id"]
        ):
            raise RuntimeError(
                "Товарная БД принадлежит другому аккаунту."
            )

        manifest = {
            "format_version": BACKUP_FORMAT_VERSION,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

        timestamp = datetime.now().strftime(
            "%Y-%m-%d_%H%M%S_%f"
        )

        backup_path = folder / (
            f"RC_Inventory_Backup_{timestamp}.zip"
        )

        temp_zip = folder / (
            f".RC_Inventory_Backup_{timestamp}.tmp"
        )

        try:
            with zipfile.ZipFile(
                temp_zip,
                "w",
                compression=zipfile.ZIP_DEFLATED
            ) as archive:

                archive.write(
                    temp_db,
                    "rc_inventory.db"
                )

                archive.write(
                    temp_profile,
                    "aris_profile.db"
                )

                archive.writestr(
                    "manifest.json",
                    json.dumps(
                        manifest,
                        ensure_ascii=False,
                        indent=2
                    )
                )

                if IMAGE_DIR.exists():
                    for image_file in IMAGE_DIR.iterdir():
                        if image_file.is_file():
                            archive.write(
                                image_file,
                                "product_images/" + image_file.name
                            )

            with zipfile.ZipFile(temp_zip, "r") as archive:
                bad_file = archive.testzip()

                if bad_file is not None:
                    raise RuntimeError(
                        f"Архив повреждён: {bad_file}"
                    )

            temp_zip.replace(backup_path)

        finally:
            temp_zip.unlink(missing_ok=True)

    return backup_path

def backup_after_licensing_change(profile_db_path):
    # Изолированный профиль не должен копировать рабочие данные.
    if Path(profile_db_path).resolve() != Path(PROFILE_DB_PATH).resolve():
        return None

    from backup.backup_settings import load_settings

    settings = load_settings()

    return create_backup(settings["backup_folder"])

def _is_current_backup(path):
    try:
        with zipfile.ZipFile(path, "r") as archive:
            required = {
                "rc_inventory.db",
                "aris_profile.db",
                "manifest.json",
            }

            if not required.issubset(archive.namelist()):
                return False

            manifest = json.loads(
                archive.read("manifest.json")
            )

            return (
                isinstance(manifest, dict)
                and manifest.get("format_version") == BACKUP_FORMAT_VERSION
                and archive.testzip() is None
            )

    except (
        OSError,
        ValueError,
        KeyError,
        RuntimeError,
        zipfile.BadZipFile
    ):
        return False

def restore_backup(backup_path):
    from backup.restore_preparation import prepare_restore_files
    from backup.restore_transaction import (
        install_prepared_restore,
        PENDING_NAME,
    )

    backup_path = Path(backup_path)

    data_dir = DB_PATH.parent.resolve()

    if (
        DB_PATH.resolve() != data_dir / "rc_inventory.db"
        or PROFILE_DB_PATH.resolve() != data_dir / "aris_profile.db"
        or IMAGE_DIR.resolve() != data_dir / "product_images"
    ):
        raise RuntimeError(
            "Некорректное расположение файлов данных ARIS."
        )

    pending = data_dir / PENDING_NAME

    if pending.exists() or pending.is_symlink():
        raise RuntimeError(
            "Обнаружено незавершённое восстановление. "
            "Перезапустите ARIS."
        )

    # Проверяем архив и подготавливаем обе БД
    with prepare_restore_files(
        backup_path,
        DB_PATH,
        PROFILE_DB_PATH
    ) as prepared:

        # Сохраняем текущее состояние
        safety_backup = create_backup()

        # Устанавливаем подготовленные файлы
        try:
            install_prepared_restore(
                data_dir,
                prepared
            )

        except Exception as error:
            raise RuntimeError(
                f"{error}\n\n"
                "Страховочная резервная копия:\n"
                f"{safety_backup}"
            ) from error

    return safety_backup

def cleanup_old_backups():
    """
    Оставляет только указанное количество последних backup-файлов.
    """

    from backup.backup_settings import load_settings

    settings = load_settings()

    backup_folder = Path(
        settings["backup_folder"]
    )

    retention_count = settings[
        "retention_count"
    ]

    if not backup_folder.exists():
        return

    backups = sorted(
        backup_folder.glob(
            "RC_Inventory_Backup_*.zip"
        ),
        key=lambda path: path.stat().st_mtime,
        reverse=True
    )

    for old_backup in backups[retention_count:]:
        try:
            old_backup.unlink()
        except OSError:
            pass


def create_automatic_backup():
    """
    Создаёт автоматический backup не чаще одного раза в день.
    """

    from backup.backup_settings import load_settings

    settings = load_settings()

    if not settings["enabled"]:
        return None

    backup_folder = Path(
        settings["backup_folder"]
    )

    backup_folder.mkdir(
        parents=True,
        exist_ok=True
    )

    today = datetime.now().date()

    backups = list(
        backup_folder.glob(
            "RC_Inventory_Backup_*.zip"
        )
    )

    for backup in backups:
        backup_date = datetime.fromtimestamp(
            backup.stat().st_mtime
        ).date()

        if backup_date == today and _is_current_backup(backup):
            cleanup_old_backups()
            return None

    backup_path = create_backup(backup_folder)

    cleanup_old_backups()

    return backup_path