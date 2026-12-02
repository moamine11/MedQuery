"""Regression coverage for the isolated writer's destination checks."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from database import v2_connection


class V2ConnectionTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, clear=True))
        directory = Path(self.enterContext(TemporaryDirectory()))
        (directory / "system-identifier").write_text("123\n")
        password = directory / "writer-password"
        password.write_text("test-only\n")
        password.chmod(0o600)
        self.enterContext(patch.object(v2_connection, "CONNECTION_DIR", directory))
        self.open_connection = self.enterContext(patch("psycopg.connect"))

    def test_conflicting_destination_is_rejected_before_connecting(self):
        for name, value in {
            "PGHOST": "other-host", "PGHOSTADDR": "192.0.2.4", "PGPORT": "5433",
            "PGDATABASE": "medical_rag", "PGUSER": "medical_user",
        }.items():
            with self.subTest(name=name), patch.dict(os.environ, {name: value}):
                with self.assertRaisesRegex(ValueError, name):
                    v2_connection.connect_v2()
                self.open_connection.assert_not_called()

    def test_wrong_database_role_or_cluster_closes_connection(self):
        conn = self.open_connection.return_value
        for identity in (
            ("medical_rag", v2_connection.WRITER, v2_connection.WRITER, "123"),
            (v2_connection.DATABASE, v2_connection.WRITER, "other_role", "123"),
            (v2_connection.DATABASE, v2_connection.WRITER, v2_connection.WRITER, "456"),
        ):
            with self.subTest(identity=identity):
                conn.reset_mock()
                conn.execute.return_value.fetchone.return_value = identity
                with self.assertRaisesRegex(ValueError, "did not match V2"):
                    v2_connection.connect_v2()
                conn.close.assert_called_once()

    def test_legacy_password_environment_does_not_override_v2_credentials(self):
        conn = self.open_connection.return_value
        conn.execute.return_value.fetchone.return_value = (
            v2_connection.DATABASE, v2_connection.WRITER, v2_connection.WRITER, "123",
        )
        with patch.dict(os.environ, {"PGPASSWORD": "legacy", "POSTGRES_PASSWORD": "legacy"}):
            self.assertIs(v2_connection.connect_v2(), conn)
        settings = self.open_connection.call_args.kwargs
        self.assertEqual(settings["password"], "test-only")
        self.assertEqual(settings["hostaddr"], "127.0.0.1")
        self.assertEqual(settings["port"], "5434")
        self.assertFalse(conn.autocommit)
