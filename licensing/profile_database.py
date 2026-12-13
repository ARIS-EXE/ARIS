import sqlite3
from contextlib import closing
from pathlib import Path

from app_paths import PROFILE_DB_PATH


PROFILE_SCHEMA_VERSION = 1


def get_profile_connection(db_path=PROFILE_DB_PATH):
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(db_path)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_profile_database(db_path=PROFILE_DB_PATH):
    with closing(get_profile_connection(db_path)) as connection:
        with connection:
            connection.execute("BEGIN IMMEDIATE")

            version = connection.execute(
                "PRAGMA user_version"
            ).fetchone()[0]

            if version == PROFILE_SCHEMA_VERSION:
                return

            if version != 0:
                raise RuntimeError(
                    f"Unsupported profile database version: {version}"
                )

            connection.execute("""
                CREATE TABLE profile (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    protected_data BLOB NOT NULL
                )
            """)

            connection.execute("""
                CREATE TABLE trial (
                    profile_id INTEGER PRIMARY KEY CHECK (profile_id = 1),
                    protected_data BLOB NOT NULL,

                    FOREIGN KEY (profile_id)
                        REFERENCES profile(id)
                )
            """)

            connection.execute("""
                CREATE TABLE activation_requests (
                    request_id TEXT PRIMARY KEY NOT NULL,
                    profile_id INTEGER NOT NULL,
                    protected_data BLOB NOT NULL,

                    FOREIGN KEY (profile_id)
                        REFERENCES profile(id)
                )
            """)

            connection.execute("""
                CREATE TABLE licenses (
                    license_id TEXT PRIMARY KEY NOT NULL,
                    profile_id INTEGER NOT NULL,
                    signed_token TEXT NOT NULL,

                    FOREIGN KEY (profile_id)
                        REFERENCES profile(id)
                )
            """)

            connection.execute(
                f"PRAGMA user_version = {PROFILE_SCHEMA_VERSION}"
            )