from app_paths import DB_PATH, PROFILE_DB_PATH
from database.database import initialize_database

from licensing.profile_manager import (
    create_profile,
    load_profile,
    normalize_email,
    generate_account_id,
)

from licensing.ownership import (
    read_database_owner,
    OwnershipError,
)

from licensing.migration import migrate_inventory_database
from licensing.trial_manager import (
    synchronize_trial_start,
    check_trial_status,
)


def prepare_startup(request_email):
    state = (
        load_profile(PROFILE_DB_PATH)
        if PROFILE_DB_PATH.is_file()
        else None
    )

    inventory_exists = DB_PATH.is_file()

    if DB_PATH.exists() and not inventory_exists:
        raise RuntimeError(
            "Путь товарной БД не является файлом"
        )

    if state is not None and not inventory_exists:
        raise FileNotFoundError(
            "Товарная БД не найдена. "
            "Данные не были заменены."
        )

    owner = (
        read_database_owner(DB_PATH)
        if inventory_exists
        else None
    )

    if state is None:
        email = request_email()

        if email is None:
            return False

        email = normalize_email(email)

        if owner is not None and (
            owner["email"] != email
            or owner["account_id"] != generate_account_id(email)
        ):
            raise OwnershipError(
                "БД принадлежит другому аккаунту"
            )

        if not inventory_exists:
            initialize_database()

        state = create_profile(
            email,
            PROFILE_DB_PATH
        )

    migrate_inventory_database(
        DB_PATH,
        PROFILE_DB_PATH
    )

    initialize_database()

    synchronize_trial_start(
        DB_PATH,
        PROFILE_DB_PATH
    )

    check_trial_status(PROFILE_DB_PATH)

    return True