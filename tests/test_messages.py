import os
import re
import sys
import unittest

# The modules under test live in backend/
sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend"
    ),
)

import messages  # noqa: E402 (backend/ is added to the search path first)
import ollama_status  # noqa: E402 (backend/ is added to the search path first)

KINDS = ollama_status.KINDS


class MessageTableTests(unittest.TestCase):

    def test_every_failure_kind_has_an_extraction_message_and_a_reply_clause(
        self,
    ):
        self.assertEqual(set(messages.EXTRACTION_FAILED), set(KINDS))
        self.assertEqual(set(messages.REPLY_FAILED), set(KINDS))

    def test_the_package_clauses_cover_every_kind_that_has_a_cause(self):
        # "other" has no cause to name, so it has no clause
        self.assertEqual(
            set(messages.PACKAGE_TEXT_FAILED), set(KINDS) - {"other"}
        )

    def test_every_kind_gets_a_different_message(self):
        for table in (messages.EXTRACTION_FAILED, messages.REPLY_FAILED):
            self.assertEqual(len(set(table.values())), len(table))

        packages = {messages.package_text_failed(7, kind) for kind in KINDS}
        self.assertEqual(len(packages), len(KINDS))

    def test_the_messages_name_their_cause(self):
        self.assertIn(
            "Ollama couldn't be accessed",
            messages.extraction_failed("unreachable"),
        )
        self.assertIn(
            "isn't installed in Ollama",
            messages.extraction_failed("model_missing"),
        )
        self.assertIn("took too long", messages.extraction_failed("timeout"))
        self.assertIn(
            "couldn't be used", messages.extraction_failed("unusable")
        )

        self.assertIn(
            "Ollama couldn't be accessed",
            messages.reply_failed_intro("unreachable"),
        )
        self.assertIn(
            "isn't installed in Ollama",
            messages.reply_failed_intro("model_missing"),
        )
        self.assertIn("took too long", messages.reply_failed_intro("timeout"))
        self.assertIn(
            "couldn't be used", messages.reply_failed_intro("unusable")
        )

        self.assertIn(
            "Ollama couldn't be accessed",
            messages.package_text_failed(7, "unreachable"),
        )
        self.assertIn(
            "isn't installed in Ollama",
            messages.package_text_failed(7, "model_missing"),
        )
        self.assertIn(
            "took too long", messages.package_text_failed(7, "timeout")
        )
        self.assertIn(
            "couldn't be used", messages.package_text_failed(7, "unusable")
        )

    def test_an_unknown_kind_gets_the_general_message(self):
        for kind in ["something new", None, ""]:
            self.assertEqual(
                messages.extraction_failed(kind),
                messages.EXTRACTION_FAILED["other"],
            )
            self.assertEqual(
                messages.reply_failed_intro(kind),
                messages.reply_failed_intro("other"),
            )
            self.assertEqual(
                messages.package_text_failed(7, kind),
                messages.package_text_failed(7, "other"),
            )

    def test_extraction_messages_say_nothing_was_changed_and_what_to_do(self):
        for kind in KINDS:
            message = messages.extraction_failed(kind)
            self.assertIn("nothing was changed", message, kind)
            self.assertRegex(
                message,
                r"(send it again|send your message again|contact your"
                r" administrator)",
                kind,
            )

    def test_reply_line_says_the_information_was_saved_and_ends_with_a_colon(
        self,
    ):
        for kind in KINDS:
            line = messages.reply_failed_intro(kind)
            self.assertTrue(
                line.startswith("Your information was saved, but "), kind
            )
            self.assertTrue(line.endswith(":"), kind)

    def test_the_package_message_has_the_request_number_and_what_to_do(self):
        for kind in KINDS:
            message = messages.package_text_failed(42, kind)
            self.assertIn("request #42", message, kind)
            self.assertIn("only holds the facts you gave", message, kind)
            self.assertIn("Press submit again", message, kind)

    def test_no_message_has_a_placeholder_or_error_text_in_it(self):
        every_message = list(messages.EXTRACTION_FAILED.values()) + list(
            messages.REPLY_FAILED.values()
        )
        every_message += [messages.reply_failed_intro(kind) for kind in KINDS]
        every_message += [
            messages.package_text_failed(1, kind) for kind in KINDS
        ]

        for message in every_message:
            self.assertFalse(
                re.search(r"[{}]|Traceback|Exception|Error:", message), message
            )


if __name__ == "__main__":
    unittest.main()
