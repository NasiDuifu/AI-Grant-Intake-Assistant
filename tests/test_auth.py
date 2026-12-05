import os
import sys
import unittest

# The modules under test live in backend/
sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend"
    ),
)

import auth  # noqa: E402 (backend/ is added to the search path first)

ACCOUNTS = [
    {"username": "staff", "password": "pass-one", "role": "admin"},
    {"username": "visitor", "password": "pass-two", "role": "user"},
]


# A clock the test can move forward
class FakeClock:

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class CheckCredentialsTests(unittest.TestCase):

    def test_matching_account_is_returned(self):
        self.assertEqual(
            auth.check_credentials(ACCOUNTS, "staff", "pass-one"), ACCOUNTS[0]
        )
        self.assertEqual(
            auth.check_credentials(ACCOUNTS, "visitor", "pass-two"),
            ACCOUNTS[1],
        )

    def test_wrong_password_user_name_or_pairing_is_refused(self):
        for username, password in [
            ("staff", "wrong"),
            ("nobody", "pass-one"),
            ("staff", "pass-two"),
            ("", ""),
            ("STAFF", "pass-one"),
        ]:
            self.assertIsNone(
                auth.check_credentials(ACCOUNTS, username, password),
                (username, password),
            )

    def test_non_ascii_input_does_not_crash(self):
        self.assertIsNone(
            auth.check_credentials(ACCOUNTS, "stäff", "pässword")
        )


class AccountListTests(unittest.TestCase):

    # The list answers with the matching account or None, as
    # check_credentials does
    def test_check_uses_the_accounts_it_was_given(self):
        accounts = auth.AccountList(ACCOUNTS)
        self.assertEqual(accounts.check("staff", "pass-one"), ACCOUNTS[0])
        self.assertIsNone(accounts.check("staff", "wrong"))

    # Changing the list it was built from afterwards does not change it
    def test_keeps_its_own_copy(self):
        given = list(ACCOUNTS)
        accounts = auth.AccountList(given)
        given.clear()
        self.assertEqual(accounts.check("visitor", "pass-two"), ACCOUNTS[1])


class TokenFromHeaderTests(unittest.TestCase):

    def test_bearer_token_is_read(self):
        self.assertEqual(auth.token_from_header("Bearer abc123"), "abc123")
        self.assertEqual(auth.token_from_header("bearer abc123"), "abc123")

    def test_anything_else_gives_none(self):
        for header in [
            None,
            "",
            "Bearer",
            "Bearer   ",
            "Basic abc123",
            "abc123",
        ]:
            self.assertIsNone(auth.token_from_header(header), repr(header))


class TokenStoreTests(unittest.TestCase):

    def setUp(self):
        self.clock = FakeClock()
        self.store = auth.TokenStore(idle_seconds=100, clock=self.clock)

    def test_a_token_identifies_its_user_and_role(self):
        token = self.store.issue("staff", "admin")

        self.assertEqual(
            self.store.identify(token), {"username": "staff", "role": "admin"}
        )

    def test_tokens_are_different_each_time_and_hard_to_guess(self):
        tokens = {self.store.issue("staff", "admin") for _ in range(50)}

        self.assertEqual(len(tokens), 50)
        self.assertTrue(all(len(token) >= 32 for token in tokens))

    def test_unknown_or_missing_tokens_are_not_identified(self):
        self.assertIsNone(self.store.identify("made-up"))
        self.assertIsNone(self.store.identify(""))
        self.assertIsNone(self.store.identify(None))

    def test_signing_out_ends_the_token(self):
        token = self.store.issue("staff", "admin")

        self.store.revoke(token)

        self.assertIsNone(self.store.identify(token))

    def test_revoking_an_unknown_token_does_nothing(self):
        self.store.revoke("made-up")
        self.store.revoke(None)

    def test_a_token_ends_after_it_has_been_idle_too_long(self):
        token = self.store.issue("staff", "admin")

        self.clock.now += 101

        self.assertIsNone(self.store.identify(token))

    def test_use_keeps_a_token_alive(self):
        token = self.store.issue("staff", "admin")

        for _ in range(5):
            self.clock.now += 60
            self.assertIsNotNone(self.store.identify(token))

    def test_tokens_are_independent_of_each_other(self):
        first = self.store.issue("staff", "admin")
        second = self.store.issue("visitor", "user")

        self.store.revoke(first)

        self.assertIsNone(self.store.identify(first))
        self.assertEqual(self.store.identify(second)["username"], "visitor")


class CurrentUserTests(unittest.TestCase):

    def setUp(self):
        self.store = auth.TokenStore(idle_seconds=100, clock=FakeClock())

    def test_a_signed_in_user_is_returned(self):
        token = self.store.issue("staff", "admin")

        user = auth.current_user(self.store, f"Bearer {token}", "user")

        self.assertEqual(user, {"username": "staff", "role": "admin"})

    def test_anyone_else_has_the_default_role(self):
        for header in [None, "", "Bearer made-up", "Basic abc"]:
            self.assertEqual(
                auth.current_user(self.store, header, "user"),
                {"username": None, "role": "user"},
                repr(header),
            )


if __name__ == "__main__":
    unittest.main()
