import copy
import json
import os
import sys
import tempfile
import unittest

# The modules under test live in backend/
sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend"
    ),
)

import app_config  # noqa: E402 (backend/ is added to the search path first)

CONFIG = app_config.load_app_config()


# Writes a configuration to a temporary file and loads it with the real
# loader.
# Input: the configuration dictionary. Output: what load_app_config
# returns.
def load(config):
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "app_config.json")
        with open(path, "w", encoding="utf-8") as config_file:
            json.dump(config, config_file)
        return app_config.load_app_config(path)


class AppConfigTests(unittest.TestCase):

    # Loads a copy of the shipped configuration after change() has
    # altered it, expects the
    # load to be refused, and returns the error message.
    def bad(self, change):
        config = copy.deepcopy(CONFIG)
        change(config)
        with self.assertRaises(app_config.AppConfigError) as caught:
            load(config)
        return str(caught.exception)

    def test_shipped_config_is_valid(self):
        self.assertEqual(load(copy.deepcopy(CONFIG)), CONFIG)

    def test_shipped_values(self):
        self.assertEqual(CONFIG["max_prompt_length"], 750)
        self.assertEqual(CONFIG["session_idle_seconds"], 2 * 60 * 60)
        self.assertEqual(CONFIG["models"]["assistant"], "phi4")
        self.assertEqual(len(CONFIG["demo_accounts"]), 1)

    def test_a_missing_model_is_refused(self):
        self.assertIn(
            "models", self.bad(lambda c: c["models"].pop("assistant"))
        )
        self.assertIn(
            "models", self.bad(lambda c: c["models"].update(extraction=" "))
        )

    def test_the_prompt_limit_must_be_a_positive_whole_number(self):
        for value in [0, -5, 1.5, "750", True, None]:
            self.assertIn(
                "max_prompt_length",
                self.bad(lambda c, v=value: c.update(max_prompt_length=v)),
                repr(value),
            )

    def test_idle_times_must_be_positive_whole_numbers(self):
        for name in ("session_idle_seconds", "token_idle_seconds"):
            for value in [0, -1, 2.5, "7200"]:
                self.assertIn(
                    name,
                    self.bad(lambda c, n=name, v=value: c.update({n: v})),
                    f"{name} {value!r}",
                )

    def test_the_session_check_time_must_be_a_positive_whole_number(self):
        for value in [0, -1, 2.5, "15", True, None]:
            self.assertIn(
                "session_check_seconds",
                self.bad(lambda c, v=value: c.update(session_check_seconds=v)),
                repr(value),
            )
        self.assertIn(
            "session_check_seconds",
            self.bad(lambda c: c.pop("session_check_seconds")),
        )

    def test_the_session_check_time_cannot_be_longer_than_the_idle_time(self):
        message = self.bad(
            lambda c: c.update(
                session_idle_seconds=60, session_check_seconds=61
            )
        )

        self.assertIn("cannot be greater than session_idle_seconds", message)

    def test_a_check_time_equal_to_the_idle_time_is_allowed(self):
        config = copy.deepcopy(CONFIG)
        config.update(session_idle_seconds=60, session_check_seconds=60)

        self.assertEqual(load(config)["session_check_seconds"], 60)

    def test_the_retry_settings_must_be_positive_whole_numbers(self):
        for name in (
            "window_seconds",
            "delay_seconds",
            "call_timeout_seconds",
        ):
            for value in [0, -1, 2.5, "300", True, None]:
                self.assertIn(
                    "ai_retry",
                    self.bad(
                        lambda c, n=name, v=value: c["ai_retry"].update({n: v})
                    ),
                    f"{name} {value!r}",
                )
            self.assertIn(
                "ai_retry",
                self.bad(lambda c, n=name: c["ai_retry"].pop(n)),
                name,
            )

    def test_min_attempt_time_and_reply_tries_must_be_positive_whole_numbers(
        self,
    ):
        for name in ("min_attempt_seconds", "reply_tries"):
            for value in [0, -1, 2.5, "2", True, None]:
                self.assertIn(
                    name,
                    self.bad(
                        lambda c, n=name, v=value: c["ai_retry"].update({n: v})
                    ),
                    f"{name} {value!r}",
                )
            self.assertIn(
                name, self.bad(lambda c, n=name: c["ai_retry"].pop(n)), name
            )

    # The extraction context size must be a whole number of at least
    # 8192 tokens
    def test_the_extraction_context_size_must_be_large_enough(self):
        for value in [0, 4096, 8191, 2.5, "16384", True, None]:
            self.assertIn(
                "extraction_context_tokens",
                self.bad(
                    lambda c, v=value: c.update(extraction_context_tokens=v)
                ),
                repr(value),
            )
        self.assertIn(
            "extraction_context_tokens",
            self.bad(lambda c: c.pop("extraction_context_tokens")),
        )
        self.assertEqual(CONFIG["extraction_context_tokens"], 16384)

    def test_the_retry_section_is_required(self):
        self.assertIn("ai_retry", self.bad(lambda c: c.pop("ai_retry")))

    def test_the_delay_cannot_be_longer_than_the_window(self):
        message = self.bad(
            lambda c: c["ai_retry"].update(window_seconds=10, delay_seconds=11)
        )

        self.assertIn(
            "delay_seconds cannot be greater than window_seconds", message
        )

    def test_the_shipped_retry_window_is_five_minutes(self):
        self.assertEqual(CONFIG["ai_retry"]["window_seconds"], 300)
        self.assertGreater(CONFIG["ai_retry"]["delay_seconds"], 0)

    def test_roles_must_be_named_and_different(self):
        self.assertIn("roles", self.bad(lambda c: c["roles"].pop("dashboard")))
        self.assertIn(
            "different", self.bad(lambda c: c["roles"].update(default="admin"))
        )

    def test_there_must_be_a_demo_account(self):
        self.assertIn(
            "demo_accounts", self.bad(lambda c: c.update(demo_accounts=[]))
        )

    def test_a_demo_account_needs_a_username_password_and_role(self):
        for key in ("username", "password", "role"):
            self.assertIn(
                "needs a username",
                self.bad(lambda c, k=key: c["demo_accounts"][0].pop(k)),
                key,
            )

    def test_a_demo_account_must_use_a_known_role(self):
        self.assertIn(
            "unknown role",
            self.bad(lambda c: c["demo_accounts"][0].update(role="superuser")),
        )

    def test_demo_usernames_must_be_different(self):
        self.assertIn(
            "different from each other",
            self.bad(
                lambda c: c["demo_accounts"].append(
                    dict(c["demo_accounts"][0])
                )
            ),
        )

    def test_every_problem_is_listed_together(self):
        message = self.bad(
            lambda c: (
                c.update(max_prompt_length=0),
                c.update(session_idle_seconds=0),
            )
        )

        self.assertIn("max_prompt_length", message)
        self.assertIn("session_idle_seconds", message)


if __name__ == "__main__":
    unittest.main()
