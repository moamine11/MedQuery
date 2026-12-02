"""Open a writer connection only to the isolated local V2 cluster."""

import os
from pathlib import Path


HOST = "127.0.0.1"
PORT = "5434"
DATABASE = "medical_rag_v2"
WRITER = "medical_rag_v2_writer"
CONNECTION_DIR = Path(__file__).resolve().parents[1] / "secrets" / "phase0-v2"


def connect_v2():
    import psycopg

    target = {
        "PGHOST": HOST,
        "PGHOSTADDR": HOST,
        "PGPORT": PORT,
        "PGDATABASE": DATABASE,
        "PGUSER": WRITER,
    }
    for name, value in target.items():
        if name in os.environ and os.environ[name] != value:
            raise ValueError(f"{name} conflicts with the isolated V2 writer destination.")

    cluster_id = (CONNECTION_DIR / "system-identifier").read_text().strip()
    password_file = CONNECTION_DIR / "writer-password"
    if password_file.stat().st_mode & 0o077:
        raise ValueError("The V2 writer password file must be private.")
    password = password_file.read_text().strip()
    if not password or not cluster_id.isascii() or not cluster_id.isdecimal():
        raise ValueError("The V2 writer password and cluster identifier must be configured.")

    conn = psycopg.connect(
        host=HOST,
        hostaddr=HOST,
        port=PORT,
        dbname=DATABASE,
        user=WRITER,
        password=password,
        connect_timeout=5,
        options="-c search_path=pg_catalog,public",
        gssencmode="disable",
        sslmode="disable",
        autocommit=True,
    )
    try:
        identity = conn.execute(
            "SELECT current_database(), session_user, current_user, system_identifier::text "
            "FROM pg_catalog.pg_control_system()"
        ).fetchone()
        if identity != (DATABASE, WRITER, WRITER, cluster_id):
            raise ValueError("The connected database, role, or cluster did not match V2.")
        conn.autocommit = False
    except BaseException:
        conn.close()
        raise
    return conn
