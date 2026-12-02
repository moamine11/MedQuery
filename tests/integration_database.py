"""Guard the database used by rollback-only integration tests."""

import os

from database.connection import connect as _connect


def connect():
    expected = os.environ.get("MEDQUERY_TEST_CLUSTER_ID")
    if (not expected or os.environ.get("PGHOST") != "127.0.0.1"
            or not os.environ.get("PGPORT", "").isdigit()
            or int(os.environ["PGPORT"]) in {5432, 5433, 5434}
            or os.environ.get("PGHOSTADDR")
            or os.environ.get("PGDATABASE") != "medical_rag_test"
            or os.environ.get("PGUSER") != "medical_rag_test"):
        raise RuntimeError("Run database integration tests with tests/run_isolated.sh")

    conn = _connect()
    try:
        identity = conn.execute(
            "SELECT current_database(), current_user, system_identifier::text FROM pg_control_system()"
        ).fetchone()
        if identity != ("medical_rag_test", "medical_rag_test", expected):
            raise RuntimeError("Unexpected integration test database identity")
        conn.rollback()
    except BaseException:
        conn.close()
        raise
    return conn
