import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import mysql.connector
import psycopg
from dotenv import load_dotenv
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row

from chat_encryption import decrypt_message, encrypt_message


TABLES = (
    "mbti_types",
    "users",
    "candidates_pool",
    "user_profiles",
    "user_matches",
    "chat_messages",
    "notifications",
    "security_logs",
)
IDENTITY_TABLES = (
    "users",
    "candidates_pool",
    "user_profiles",
    "user_matches",
    "chat_messages",
    "notifications",
    "security_logs",
)
BOOTSTRAP_ROW_COUNTS = {
    "mbti_types": 16,
    "candidates_pool": 6,
}
BOOLEAN_COLUMNS = {
    "user_profiles": {"is_searching", "identity_edit_used"},
    "user_matches": {"owner_shared_contact", "candidate_shared_contact"},
    "notifications": {"is_read"},
}
BATCH_SIZE = 500

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
ENV_FILE = os.path.join(
    PROJECT_ROOT,
    ".env" if os.path.exists(os.path.join(PROJECT_ROOT, ".env")) else ".env.local",
)
load_dotenv(ENV_FILE)


def _legacy_datetime_timezone():
    timezone_name = os.getenv("MYSQL_DATETIME_TIMEZONE")
    if not timezone_name:
        return datetime.now().astimezone().tzinfo or timezone.utc
    if timezone_name.upper() == "UTC":
        return timezone.utc
    if len(timezone_name) == 6 and timezone_name[0] in {"+", "-"} and timezone_name[3] == ":":
        hours = int(timezone_name[1:3])
        minutes = int(timezone_name[4:6])
        offset = timedelta(hours=hours, minutes=minutes)
        return timezone(offset if timezone_name[0] == "+" else -offset)
    return ZoneInfo(timezone_name)


def _chat_row_for_neon(table, row, source_columns):
    if table != "chat_messages":
        return row

    migrated_row = dict(row)
    if "encryption_version" not in source_columns:
        migrated_row["encryption_version"] = 0
    if migrated_row["encryption_version"] == 0:
        migrated_row["message"] = encrypt_message(migrated_row["message"])
        migrated_row["encryption_version"] = 1
    elif migrated_row["encryption_version"] == 1:
        decrypt_message(migrated_row["message"])
    else:
        raise ValueError(
            "Chat row has unsupported encryption version "
            f"{migrated_row['encryption_version']}."
        )
    return migrated_row


def _row_values(table, columns, row, legacy_timezone):
    values = []
    for column in columns:
        value = row[column]
        if column in BOOLEAN_COLUMNS.get(table, set()):
            value = bool(value)
        if isinstance(value, datetime) and value.tzinfo is None:
            source_timezone = (
                legacy_timezone
                if table == "user_matches" and column == "trial_expires_at"
                else timezone.utc
            )
            value = value.replace(tzinfo=source_timezone)
        values.append(value)
    return tuple(values)


def _connect_mysql():
    mysql_user = os.getenv("MYSQL_USER")
    if not mysql_user or "MYSQL_PASSWORD" not in os.environ:
        raise RuntimeError("MYSQL_USER dan MYSQL_PASSWORD sumber wajib dikonfigurasi.")
    return mysql.connector.connect(
        host=os.getenv("MYSQL_HOST", "localhost"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=mysql_user,
        password=os.environ["MYSQL_PASSWORD"],
        database=os.getenv("MYSQL_DATABASE", "amour_fatal_db"),
    )


def _connect_neon():
    database_url = os.getenv("DATABASE_URL_UNPOOLED")
    if not database_url:
        raise RuntimeError(
            "DATABASE_URL_UNPOOLED belum dikonfigurasi; "
            "migrasi memerlukan koneksi Neon langsung."
        )
    conninfo = make_conninfo(
        database_url,
        sslmode=os.getenv("DATABASE_SSLMODE", "require"),
    )
    return psycopg.connect(
        conninfo,
        row_factory=dict_row,
        prepare_threshold=None,
    )


def migrate_mysql_to_neon():
    source = _connect_mysql()
    target = None
    try:
        target = _connect_neon()
        timezone_cursor = source.cursor()
        try:
            timezone_cursor.execute("SET time_zone = '+00:00'")
        finally:
            timezone_cursor.close()

        legacy_timezone = _legacy_datetime_timezone()
        with target.cursor() as target_cursor:
            for table in TABLES:
                if table in BOOTSTRAP_ROW_COUNTS:
                    target_cursor.execute(
                        sql.SQL("SELECT COUNT(*) AS total FROM {}").format(
                            sql.Identifier("public", table)
                        )
                    )
                    existing_rows = target_cursor.fetchone()["total"]
                    if existing_rows not in {0, BOOTSTRAP_ROW_COUNTS[table]}:
                        raise RuntimeError(
                            f"Tabel target public.{table} berisi data selain "
                            "seed bawaan; migrasi dibatalkan."
                        )
                    continue
                target_cursor.execute(
                    sql.SQL("SELECT COUNT(*) AS total FROM {}").format(
                        sql.Identifier("public", table)
                    )
                )
                if target_cursor.fetchone()["total"]:
                    raise RuntimeError(
                        f"Tabel target public.{table} tidak kosong; "
                        "migrasi dibatalkan agar data tidak tertimpa."
                    )
            target_cursor.execute("DELETE FROM public.candidates_pool")
            target_cursor.execute("DELETE FROM public.mbti_types")

        migrated_rows = {}
        for table in TABLES:
            source_cursor = source.cursor(dictionary=True)
            try:
                source_cursor.execute(f"SELECT * FROM `{table}`")
                source_columns = [column[0] for column in source_cursor.description]
                columns = source_columns.copy()
                if table == "chat_messages" and "encryption_version" not in columns:
                    columns.append("encryption_version")
                insert_query = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                    sql.Identifier("public", table),
                    sql.SQL(", ").join(map(sql.Identifier, columns)),
                    sql.SQL(", ").join(sql.Placeholder() for _ in columns),
                )
                count = 0
                with target.cursor() as target_cursor:
                    while rows := source_cursor.fetchmany(BATCH_SIZE):
                        values = [
                            _row_values(
                                table,
                                columns,
                                _chat_row_for_neon(table, row, source_columns),
                                legacy_timezone,
                            )
                            for row in rows
                        ]
                        target_cursor.executemany(
                            insert_query,
                            values,
                        )
                        count += len(rows)
                migrated_rows[table] = count
            finally:
                source_cursor.close()

        with target.cursor() as target_cursor:
            for table in IDENTITY_TABLES:
                target_cursor.execute(
                    sql.SQL(
                        "SELECT setval(pg_get_serial_sequence(%s, 'id'), "
                        "COALESCE(MAX(id), 1), COUNT(*) > 0) FROM {}"
                    ).format(sql.Identifier("public", table)),
                    (f"public.{table}",),
                )

        target.commit()
        return migrated_rows
    except Exception:
        if target is not None:
            target.rollback()
        raise
    finally:
        source.close()
        if target is not None:
            target.close()


if __name__ == "__main__":
    for table_name, row_count in migrate_mysql_to_neon().items():
        print(f"{table_name}: {row_count} rows migrated")
