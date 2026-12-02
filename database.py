import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row


def load_project_env():
    project_root = Path(__file__).resolve().parent
    env_file = project_root / ".env"
    if not env_file.exists():
        env_file = project_root / ".env.local"
    load_dotenv(env_file)


load_project_env()


def get_db():
    database_url = os.getenv("DATABASE_URL") or os.getenv("SUPABASE_DB_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL belum dikonfigurasi.")

    conninfo = make_conninfo(
        database_url,
        sslmode=os.getenv(
            "DATABASE_SSLMODE",
            os.getenv("SUPABASE_DB_SSLMODE", "require"),
        ),
    )
    return psycopg.connect(
        conninfo,
        row_factory=dict_row,
        prepare_threshold=None,
    )
