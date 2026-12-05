import os
import sys
import unittest
from unittest import mock

# The modules under test live in backend/
sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend"
    ),
)

try:
    import storage
except ImportError:
    storage = None


# The database connection lives in storage.py and gives up after 10
# seconds (SRS NFR-MNT-2 and
# NFR-REL-2). These tests replace psycopg2.connect, so no database is
# needed.
@unittest.skipIf(
    storage is None,
    "the backend packages are not installed (use backend/.venv)",
)
class ConnectionTests(unittest.TestCase):

    def connect_with(self, environment):
        with mock.patch.dict(
            os.environ, environment, clear=True
        ), mock.patch.object(
            storage.psycopg2, "connect", return_value="connection"
        ) as connect:
            result = storage.get_db_connection()
        return result, connect

    def test_the_connection_gives_up_after_ten_seconds(self):
        _, connect = self.connect_with({"DB_PASSWORD": "secret"})

        self.assertEqual(connect.call_args.kwargs["connect_timeout"], 10)
        self.assertEqual(storage.CONNECT_TIMEOUT_SECONDS, 10)

    def test_the_settings_come_from_the_environment_with_defaults(self):
        result, connect = self.connect_with({"DB_PASSWORD": "secret"})

        self.assertEqual(result, "connection")
        self.assertEqual(
            connect.call_args.kwargs,
            {
                "host": "localhost",
                "database": "grant_db",
                "user": "grant_app",
                "password": "secret",
                "port": "5432",
                "connect_timeout": 10,
            },
        )

    def test_the_default_account_is_the_limited_one_never_the_superuser(self):
        _, connect = self.connect_with({"DB_PASSWORD": "secret"})

        self.assertEqual(connect.call_args.kwargs["user"], "grant_app")
        self.assertNotEqual(connect.call_args.kwargs["user"], "postgres")

    def test_every_setting_can_be_changed(self):
        _, connect = self.connect_with(
            {
                "DB_HOST": "db.local",
                "DB_NAME": "other",
                "DB_USER": "grant_app",
                "DB_PASSWORD": "pw",
                "DB_PORT": "6543",
            }
        )

        self.assertEqual(connect.call_args.kwargs["host"], "db.local")
        self.assertEqual(connect.call_args.kwargs["database"], "other")
        self.assertEqual(connect.call_args.kwargs["user"], "grant_app")
        self.assertEqual(connect.call_args.kwargs["port"], "6543")

    def test_a_missing_password_is_an_error_and_no_connection_is_tried(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(
            storage.psycopg2, "connect"
        ) as connect:
            with self.assertRaises(KeyError):
                storage.get_db_connection()
        connect.assert_not_called()

    def test_the_web_module_does_not_open_connections_itself(self):
        import app

        self.assertFalse(hasattr(app, "get_db_connection"))
        self.assertFalse(hasattr(app, "psycopg2"))


if __name__ == "__main__":
    unittest.main()
