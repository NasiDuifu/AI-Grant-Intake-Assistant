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
    from fastapi.testclient import TestClient
    import app
except ImportError:
    app = None

DASHBOARD = "/api/dashboard"
PACKAGE = "/api/dashboard/7/package"


# A sign-in header for a token. Input: the token. Output: the headers.
def bearer(token):
    return {"Authorization": f"Bearer {token}"}


@unittest.skipIf(
    app is None, "the backend packages are not installed (use backend/.venv)"
)
class SignInEndpointTests(unittest.TestCase):

    def setUp(self):
        self.client = TestClient(app.app)
        self.account = app.APP_CONFIG["demo_accounts"][0]

        # The dashboard endpoints read the database; these tests only
        # look at the access check
        patches = [
            mock.patch.object(
                app.storage, "get_db_connection", return_value=mock.MagicMock()
            ),
            mock.patch.object(app.storage, "list_submitted", return_value=[]),
            mock.patch.object(app.storage, "get_package", return_value=None),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    # Signs in with the demo account and returns the token
    def sign_in(self):
        response = self.client.post(
            "/api/auth/login",
            json={
                "username": self.account["username"],
                "password": self.account["password"],
            },
        )
        self.assertEqual(response.status_code, 200)
        return response.json()["token"]

    def test_signing_in_gives_a_token_and_the_role(self):
        response = self.client.post(
            "/api/auth/login",
            json={
                "username": self.account["username"],
                "password": self.account["password"],
            },
        )

        body = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["token"])
        self.assertEqual(body["role"], self.account["role"])
        self.assertEqual(body["username"], self.account["username"])

    def test_wrong_credentials_are_refused_and_give_no_token(self):
        for username, password in [
            (self.account["username"], "wrong"),
            ("nobody", self.account["password"]),
        ]:
            response = self.client.post(
                "/api/auth/login",
                json={"username": username, "password": password},
            )

            self.assertEqual(response.status_code, 401)
            self.assertNotIn("token", response.json())

    # T9.2.3: the endpoints do not read the demo accounts themselves;
    # sign-in asks the account list that was built at startup
    def test_endpoints_do_not_read_the_demo_accounts(self):
        import inspect

        for endpoint in (
            app.login,
            app.logout,
            app.dashboard,
            app.download_package,
        ):
            self.assertNotIn("demo_accounts", inspect.getsource(endpoint))

        with mock.patch.object(
            app.ACCOUNTS, "check", return_value=None
        ) as check:
            response = self.client.post(
                "/api/auth/login",
                json={
                    "username": self.account["username"],
                    "password": self.account["password"],
                },
            )
        self.assertEqual(response.status_code, 401)
        check.assert_called_once_with(
            self.account["username"], self.account["password"]
        )

    def test_the_dashboard_needs_a_token(self):
        for path in (DASHBOARD, PACKAGE):
            self.assertEqual(self.client.get(path).status_code, 401, path)
            self.assertEqual(
                self.client.get(path, headers=bearer("made-up")).status_code,
                401,
                path,
            )

    def test_a_signed_in_admin_can_use_the_dashboard(self):
        token = self.sign_in()

        self.assertEqual(
            self.client.get(DASHBOARD, headers=bearer(token)).status_code, 200
        )
        # The access check passed; the package itself does not exist in
        # this test
        self.assertEqual(
            self.client.get(PACKAGE, headers=bearer(token)).status_code, 404
        )

    def test_the_user_role_is_refused(self):
        token = app.TOKENS.issue("visitor", app.APP_CONFIG["roles"]["default"])

        for path in (DASHBOARD, PACKAGE):
            self.assertEqual(
                self.client.get(path, headers=bearer(token)).status_code,
                403,
                path,
            )

    def test_signing_out_ends_the_token(self):
        token = self.sign_in()

        response = self.client.post("/api/auth/logout", headers=bearer(token))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.client.get(DASHBOARD, headers=bearer(token)).status_code, 401
        )

    def test_signing_out_without_a_token_does_no_harm(self):
        self.assertEqual(self.client.post("/api/auth/logout").status_code, 200)

    def test_the_request_endpoints_need_no_token(self):
        self.assertEqual(self.client.get("/api/config").status_code, 200)
        self.assertEqual(
            self.client.get("/api/dossier/current").status_code, 200
        )

    def test_public_config_has_only_the_settings_the_page_needs(self):
        body = self.client.get("/api/config").json()

        self.assertEqual(
            body,
            {
                "max_prompt_length": app.APP_CONFIG["max_prompt_length"],
                "session_idle_seconds": app.APP_CONFIG["session_idle_seconds"],
                "session_check_seconds": app.APP_CONFIG[
                    "session_check_seconds"
                ],
            },
        )
        self.assertNotIn(
            self.account["password"], self.client.get("/api/config").text
        )

    def test_a_prompt_over_the_configured_limit_is_refused(self):
        limit = app.APP_CONFIG["max_prompt_length"]

        response = self.client.post(
            "/api/chat-and-extract", json={"message": "x" * (limit + 1)}
        )

        body = response.json()
        self.assertTrue(body["failed"])
        self.assertIn(str(limit), body["reply"])


if __name__ == "__main__":
    unittest.main()
