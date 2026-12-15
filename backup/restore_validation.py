import json
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing, contextmanager
from pathlib import Path

from app_paths import PROFILE_DB_PATH

from licensing.profile_database import (
    PROFILE_SCHEMA_VERSION
)
from licensing.profile_manager import load_profile
from licensing.ownership import read_database_owner
from licensing.migration import INVENTORY_SCHEMA_VERSION


class RestoreValidationError(ValueError):
    pass


def _safe_image_name(name):
    reserved = {"CON", "PRN", "AUX", "NUL"}

    reserved.update(
        f"{prefix}{n}"
        for prefix in ("COM", "LPT")
        for n in "123456789¹²³"
    )

    return (
        bool(name)
        and not name.endswith((".", " "))
        and not any(
            c in '<>:"/\\|?*' or ord(c) < 32
            for c in name
        )
        and name.split(".", 1)[0].rstrip().upper()
        not in reserved
    )


def _extract_checked(archive, folder):
    seen = set()

    fixed = {
        "rc_inventory.db",
        "aris_profile.db",
        "manifest.json"
    }

    for info in archive.infolist():
        name = info.filename
        key = name.casefold()

        if info.orig_filename != name or key in seen:
            raise RestoreValidationError(
                "Некорректное или повторное имя файла в архиве"
            )

        seen.add(key)

        if name == "product_images/" and info.is_dir():
            continue

        if name in fixed and not info.is_dir():
            target = folder / name

        elif (
            name.startswith("product_images/")
            and not info.is_dir()
        ):
            image = name[len("product_images/"):]

            if not _safe_image_name(image):
                raise RestoreValidationError(
                    "Недопустимое имя изображения в архиве"
                )

            target = folder / "product_images" / image

        else:
            raise RestoreValidationError(
                "Недопустимый файл или путь в архиве"
            )

        if (
            name == "manifest.json"
            and info.file_size > 65536
        ):
            raise RestoreValidationError(
                "Слишком большой manifest.json"
            )

        target.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        with archive.open(info) as source:
            with target.open("xb") as output:
                shutil.copyfileobj(source, output)


def _check_database(path):
    if not path.is_file():
        raise RestoreValidationError(
            f"В архиве отсутствует {path.name}"
        )

    with closing(sqlite3.connect(
        path.resolve().as_uri() + "?mode=ro",
        uri=True
    )) as db:

        if db.execute(
            "PRAGMA integrity_check"
        ).fetchall() != [("ok",)]:
            raise RestoreValidationError(
                f"Повреждена БД: {path.name}"
            )

        if db.execute(
            "PRAGMA foreign_key_check"
        ).fetchone() is not None:
            raise RestoreValidationError(
                f"Нарушены внешние ключи: {path.name}"
            )

        return db.execute(
            "PRAGMA user_version"
        ).fetchone()[0]


def _same_account(left, right):
    return all(
        left[key] == right[key]
        for key in ("email", "account_id")
    )


@contextmanager
def prepare_restore_archive(
    backup_path,
    current_profile_path=PROFILE_DB_PATH
):
    current = load_profile(current_profile_path)

    if current is None:
        raise RestoreValidationError(
            "Текущий профиль не создан"
        )

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)

        try:
            with zipfile.ZipFile(
                backup_path, "r"
            ) as archive:
                _extract_checked(archive, folder)

            inventory = folder / "rc_inventory.db"
            profile = folder / "aris_profile.db"
            manifest = folder / "manifest.json"

            version = _check_database(inventory)
            owner = read_database_owner(inventory)

            # Старый формат резервной копии
            if not manifest.exists():

                if (
                    profile.exists()
                    or owner is not None
                    or version != 0
                ):
                    raise RestoreValidationError(
                        "Неполная резервная копия нового формата"
                    )

                result = {
                    "format_version": 1,
                    "inventory_path": inventory,
                    "profile_path": None,
                    "images_path": folder / "product_images"
                }

            # Новый формат резервной копии
            else:
                meta = json.loads(
                    manifest.read_text(encoding="utf-8")
                )

                if (
                    not isinstance(meta, dict)
                    or type(meta.get("format_version")) is not int
                    or meta["format_version"] != 2
                ):
                    raise RestoreValidationError(
                        "Неподдерживаемый формат резервной копии"
                    )

                if (
                    version != INVENTORY_SCHEMA_VERSION
                    or owner is None
                ):
                    raise RestoreValidationError(
                        "Некорректная привязка товарной БД"
                    )

                if (
                    _check_database(profile)
                    != PROFILE_SCHEMA_VERSION
                ):
                    raise RestoreValidationError(
                        "Неподдерживаемая версия БД профиля"
                    )

                saved = load_profile(profile)

                if (
                    saved is None
                    or not _same_account(
                        owner, saved["profile"]
                    )
                ):
                    raise RestoreValidationError(
                        "Владельцы БД в архиве не совпадают"
                    )

                if not _same_account(
                    owner, current["profile"]
                ):
                    raise RestoreValidationError(
                        "Резервная копия принадлежит другому аккаунту"
                    )

                result = {
                    "format_version": 2,
                    "inventory_path": inventory,
                    "profile_path": profile,
                    "images_path": folder / "product_images"
                }

        except RestoreValidationError:
            raise

        except (
            OSError,
            ValueError,
            sqlite3.Error,
            zipfile.BadZipFile,
            RuntimeError,
            NotImplementedError,
            EOFError
        ) as exc:
            raise RestoreValidationError(
                f"Не удалось проверить резервную копию: {exc}"
            ) from exc

        yield result