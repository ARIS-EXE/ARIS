import json
import os
import shutil
import stat
import tempfile
import uuid
from pathlib import Path


PENDING_NAME = ".aris_restore_pending"
NAMES = ("rc_inventory.db", "aris_profile.db", "product_images")
DB_NAMES = NAMES[:2]


class RestoreTransactionError(RuntimeError):
    pass


def _exists(path):
    return os.path.lexists(path)


def _check_entry(path, directory=False):
    if not _exists(path):
        return False
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode) or
            getattr(info, "st_file_attributes", 0) & 0x400):
        raise RestoreTransactionError(f"Недопустимая ссылка: {path}")
    valid = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if not valid:
        raise RestoreTransactionError(f"Некорректный тип файла: {path}")
    return True


def _check_sidecars(db_path):
    for suffix in ("-wal", "-shm", "-journal"):
        if _exists(Path(str(db_path) + suffix)):
            raise RestoreTransactionError(
                f"Обнаружен служебный файл SQLite: {db_path.name}{suffix}. "
                "Замена БД небезопасна."
            )


def _move(source, target):
    if _exists(target):
        raise RestoreTransactionError(f"Файл уже существует: {target}")
    source.rename(target)


def _retire(pending):
    finished = pending.parent / (".aris_restore_finished_" + uuid.uuid4().hex)
    _move(pending, finished)
    # После переименования операция уже зафиксирована.
    shutil.rmtree(finished, ignore_errors=True)


def _read_journal(pending):
    if not _check_entry(pending, directory=True):
        raise RestoreTransactionError("Журнал восстановления отсутствует")
    for name in ("old", "new", "discard"):
        if not _check_entry(pending / name, directory=True):
            raise RestoreTransactionError("Папка журнала восстановления отсутствует")
    journal = pending / "journal.json"
    if not _check_entry(journal):
        raise RestoreTransactionError("Файл журнала отсутствует")
    data = json.loads(journal.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or type(data.get("version")) is not int
            or data["version"] != 1):
        raise RestoreTransactionError("Некорректная версия журнала восстановления")
    original = data.get("original")
    if (not isinstance(original, dict) or set(original) != set(NAMES)
            or any(type(value) is not bool for value in original.values())
            or not all(original[name] for name in DB_NAMES)):
        raise RestoreTransactionError("Некорректный журнал восстановления")
    return original


def recover_interrupted_restore(data_dir):
    root = Path(data_dir).resolve()
    pending = root / PENDING_NAME
    if not _exists(pending):
        return False
    original = _read_journal(pending)
    for name in DB_NAMES:
        _check_sidecars(root / name)

    # Сначала проверяем все пути, затем начинаем откат.
    for name in NAMES:
        directory = name == "product_images"
        live = _check_entry(root / name, directory)
        old = _check_entry(pending / "old" / name, directory)
        if original[name] and not (live or old):
            raise RestoreTransactionError(f"Не найден оригинал: {name}")
        if not original[name] and old:
            raise RestoreTransactionError(f"Некорректный оригинал: {name}")

    for name in reversed(NAMES):
        live = root / name
        old = pending / "old" / name
        if _exists(old) or not original[name]:
            if _exists(live):
                discard = pending / "discard" / (uuid.uuid4().hex + "_" + name)
                _move(live, discard)
            if _exists(old):
                _move(old, live)

    _retire(pending)
    return True


def install_prepared_restore(data_dir, prepared):
    root = Path(data_dir).resolve()
    pending = root / PENDING_NAME
    if _exists(pending):
        raise RestoreTransactionError("Обнаружена незавершённая операция восстановления")

    original = {name: _check_entry(root / name, name == "product_images")
                for name in NAMES}
    for name in DB_NAMES:
        if not original[name]:
            raise RestoreTransactionError(f"Текущая БД отсутствует: {name}")
        _check_sidecars(root / name)

    build = Path(tempfile.mkdtemp(prefix=".aris_restore_build_", dir=root))
    try:
        for name in ("old", "new", "discard"):
            (build / name).mkdir()

        for name, key in zip(DB_NAMES, ("inventory_path", "profile_path")):
            source = Path(prepared[key])
            if not _check_entry(source):
                raise RestoreTransactionError(f"Подготовленная БД отсутствует: {name}")
            _check_sidecars(source)
            shutil.copy2(source, build / "new" / name)

        images = Path(prepared["images_path"])
        target_images = build / "new" / "product_images"
        target_images.mkdir()
        if _check_entry(images, directory=True):
            for image in images.iterdir():
                if not _check_entry(image):
                    raise RestoreTransactionError(f"Изображение отсутствует: {image.name}")
                shutil.copy2(image, target_images / image.name)

        with (build / "journal.json").open("x", encoding="utf-8") as file:
            json.dump({"version": 1, "original": original}, file)
            file.flush()
            os.fsync(file.fileno())

        for name in DB_NAMES:
            _check_sidecars(root / name)
        _move(build, pending)

    finally:
        # После публикации журнала build уже не существует.
        shutil.rmtree(build, ignore_errors=True)

    try:
        for name in NAMES:
            if original[name]:
                _move(root / name, pending / "old" / name)
        for name in NAMES:
            _move(pending / "new" / name, root / name)
        _retire(pending)

    except Exception as error:
        try:
            recover_interrupted_restore(root)
        except Exception as rollback_error:
            raise RestoreTransactionError(
                f"Восстановление не завершено: {error}. "
                f"Автоматический откат не удался: {rollback_error}. "
                f"Не удаляйте папку {pending}."
            ) from rollback_error
        raise RestoreTransactionError(
            f"Восстановление отменено, исходные файлы возвращены: {error}"
        ) from error
