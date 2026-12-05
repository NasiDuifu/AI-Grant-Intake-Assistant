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

import retry  # noqa: E402 (backend/ is added to the search path first)


# A clock the test controls; sleeping moves it forward, and so does each
# attempt's duration
class FakeTime:

    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


# Builds an attempt function from a list of results. An error in the
# list is raised, anything
# else is returned. Each call records the timeout it was given and
# advances the fake clock.
class Attempts:

    def __init__(self, fake_time, results, duration=1.0):
        self.fake_time = fake_time
        self.results = list(results)
        self.duration = duration
        self.timeouts = []

    def __call__(self, timeout):
        self.timeouts.append(timeout)
        self.fake_time.now += self.duration
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class RunStepTests(unittest.TestCase):

    def setUp(self):
        self.time = FakeTime()
        self.failures = []

    # Runs a step with the fake time and a failure recorder
    def run_step(
        self,
        attempts,
        window=300,
        delay=5,
        call_timeout=100,
        never_retry=lambda error: False,
    ):
        return retry.run_step(
            "extraction",
            attempts,
            window_seconds=window,
            delay_seconds=delay,
            call_timeout_seconds=call_timeout,
            on_failure=lambda step, number, error: self.failures.append(
                (step, number, error)
            ),
            never_retry=never_retry,
            clock=self.time.clock,
            sleep=self.time.sleep,
        )

    # With 300 s and a 5 s delay, attempts take 100 s each: after the
    # second (at 200 s) only
    # 95 s would be left, less than the 45 s minimum plus the delay, so
    # no third attempt starts
    def test_no_retry_is_started_with_less_than_the_minimum_left(self):
        def slow(timeout):
            self.time.now += 100
            raise TimeoutError("slow")

        calls = []

        def attempt(timeout):
            calls.append(timeout)
            return slow(timeout)

        with self.assertRaises(retry.StepFailed):
            retry.run_step(
                "reply",
                attempt,
                window_seconds=300,
                delay_seconds=5,
                call_timeout_seconds=300,
                on_failure=lambda *args: None,
                clock=self.time.clock,
                sleep=self.time.sleep,
                min_attempt_seconds=95,
            )

        self.assertEqual(len(calls), 2)

    def test_a_good_first_attempt_is_returned_and_never_retried(self):
        attempts = Attempts(self.time, ["valid"])

        self.assertEqual(self.run_step(attempts), "valid")
        self.assertEqual(len(attempts.timeouts), 1)
        self.assertEqual(self.failures, [])
        self.assertEqual(self.time.sleeps, [])

    def test_a_later_valid_attempt_ends_the_retries(self):
        attempts = Attempts(
            self.time, [ValueError("invalid"), TimeoutError("slow"), "valid"]
        )

        self.assertEqual(self.run_step(attempts), "valid")
        self.assertEqual(len(attempts.timeouts), 3)
        self.assertEqual([number for _, number, _ in self.failures], [1, 2])

    def test_the_delay_is_waited_between_attempts_only(self):
        attempts = Attempts(
            self.time, [ValueError("a"), ValueError("b"), "valid"]
        )

        self.run_step(attempts, delay=5)

        self.assertEqual(self.time.sleeps, [5, 5])

    def test_the_step_keeps_trying_until_the_window_ends(self):
        # Each attempt takes 10 seconds and each pause 5, so attempts
        # start at 0, 15, 30, ...
        attempts = Attempts(
            self.time, [ValueError("invalid")] * 100, duration=10
        )

        with self.assertRaises(retry.StepFailed) as caught:
            self.run_step(attempts, window=60, delay=5)

        self.assertEqual(caught.exception.attempts, 4)
        self.assertFalse(caught.exception.not_retried)
        self.assertIsInstance(caught.exception.reason, ValueError)
        self.assertLessEqual(self.time.now, 60 + 10)

    def test_no_attempt_starts_after_the_window_has_ended(self):
        attempts = Attempts(
            self.time, [ValueError("invalid")] * 100, duration=1
        )

        with self.assertRaises(retry.StepFailed):
            self.run_step(attempts, window=20, delay=5)

        starts = []
        elapsed = 0
        for _ in attempts.timeouts:
            starts.append(elapsed)
            elapsed += 1 + 5
        self.assertTrue(all(start < 20 for start in starts))

    def test_an_attempt_may_not_run_past_the_window(self):
        attempts = Attempts(
            self.time, [ValueError("invalid")] * 100, duration=10
        )

        with self.assertRaises(retry.StepFailed):
            self.run_step(attempts, window=60, delay=5, call_timeout=100)

        # The timeout is the smaller of the call timeout and the time
        # the window has left
        self.assertEqual(attempts.timeouts[0], 60)
        self.assertEqual(attempts.timeouts[1], 60 - 15)
        self.assertTrue(all(timeout <= 60 for timeout in attempts.timeouts))

    def test_the_call_timeout_is_the_most_one_attempt_may_take(self):
        attempts = Attempts(self.time, ["valid"])

        self.run_step(attempts, window=300, call_timeout=40)

        self.assertEqual(attempts.timeouts, [40])

    def test_an_error_that_cannot_be_fixed_ends_the_step_at_once(self):
        attempts = Attempts(
            self.time, [ConnectionError("Ollama is down"), "never reached"]
        )

        with self.assertRaises(retry.StepFailed) as caught:
            self.run_step(
                attempts,
                never_retry=lambda error: isinstance(error, ConnectionError),
            )

        self.assertTrue(caught.exception.not_retried)
        self.assertEqual(caught.exception.attempts, 1)
        self.assertEqual(len(attempts.timeouts), 1)
        self.assertEqual(self.time.sleeps, [])
        self.assertEqual(len(self.failures), 1)

    def test_other_errors_are_still_retried(self):
        attempts = Attempts(self.time, [TimeoutError("slow"), "valid"])

        result = self.run_step(
            attempts,
            never_retry=lambda error: isinstance(error, ConnectionError),
        )

        self.assertEqual(result, "valid")

    def test_every_failed_attempt_is_reported_with_its_step_number_and_error(
        self,
    ):
        errors = [ValueError("one"), TimeoutError("two")]
        attempts = Attempts(self.time, errors + ["valid"])

        self.run_step(attempts)

        self.assertEqual(
            self.failures,
            [("extraction", 1, errors[0]), ("extraction", 2, errors[1])],
        )

    def test_every_attempt_makes_the_same_call(self):
        seen = []

        def attempt(timeout):
            seen.append("same input")
            if len(seen) < 3:
                raise ValueError("invalid")
            return "valid"

        self.run_step(attempt)

        self.assertEqual(seen, ["same input"] * 3)

    def test_a_window_that_has_already_ended_makes_no_attempt(self):
        attempts = Attempts(self.time, ["valid"])

        with self.assertRaises(retry.StepFailed) as caught:
            self.run_step(attempts, window=0)

        self.assertEqual(caught.exception.attempts, 0)
        self.assertEqual(attempts.timeouts, [])


class DescribeErrorTests(unittest.TestCase):

    def test_the_type_and_message_are_given(self):
        self.assertEqual(
            retry.describe_error(ValueError("bad value")),
            "ValueError: bad value",
        )

    def test_a_message_with_line_breaks_stays_on_one_line(self):
        self.assertEqual(
            retry.describe_error(RuntimeError("line one\n  line two")),
            "RuntimeError: line one line two",
        )

    def test_a_long_message_is_cut_short(self):
        text = retry.describe_error(RuntimeError("x" * 1000), limit=50)

        self.assertEqual(text, "RuntimeError: " + "x" * 50 + "...")

    def test_an_error_with_no_message_gives_only_its_type(self):
        self.assertEqual(retry.describe_error(TimeoutError()), "TimeoutError")


if __name__ == "__main__":
    unittest.main()
