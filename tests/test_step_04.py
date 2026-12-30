"""Step 4 checks: Gemini and cost. No test here calls the real server: every reply is made up."""

import contextlib
import io
import json
import re
import sys
import traceback
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from typing import Literal
from unittest import mock

import httpx2
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import budget  # noqa: E402
import database  # noqa: E402
import fake_gemini  # noqa: E402
import gemini  # noqa: E402
import settings  # noqa: E402
from fake_gemini import embedded, http, written  # noqa: E402

SECRET_TEXT = "my private resume text"
MINUTE_LIMIT = {"error": {"code": 429, "message": "Limit reached: 30 requests per minute"}}
USED_UP = {"error": {"code": 429, "message": "Monthly budget used up"}}


class Course(BaseModel):
    city: Literal["Pune", "Hyderabad"]
    days: int


def log_text(error):
    """What a server log would show for this error."""
    return "".join(traceback.format_exception(error))


class FakeServer(unittest.TestCase):
    """Every test gets a made-up server, a made-up wait and a list instead of the database."""

    def setUp(self):
        self.rows = []
        self.server = fake_gemini.start(self)
        self.sleep = self.replace("time.sleep")
        self.replace("database.save_model_call", side_effect=self.rows.append)

    def replace(self, target, **options):
        patch = mock.patch(target, **options)
        self.addCleanup(patch.stop)
        return patch.start()

    def answer(self, *replies):
        self.server.side_effect = replies

    def request(self):
        return self.server.call_args.args[0]

    def sent(self):
        return fake_gemini.body_of(self.request())

    def ask(self, **options):
        return gemini.generate("write", "Answer the question.", SECRET_TEXT, **options)


class Cost(FakeServer):
    def test_must_cost_of_each_model(self):
        for model, tokens, expected in (
            (settings.EMBEDDING_MODEL, (1_000_000, 0, 0), "0.20"),
            (settings.MODEL, (1_000_000, 0, 1_000_000), "1.75"),
            (settings.MODEL, (1_000_000, 1_000_000, 0), "0.025"),
        ):
            with self.subTest(model=model, tokens=tokens):
                self.assertEqual(gemini.cost_usd(model, *tokens), Decimal(expected))

    def test_must_cached_tokens_cost_less_and_are_not_counted_twice(self):
        # 200 normal x 0.25 + 800 cached x 0.025 + 100 output x 1.50 = 220 per million
        self.assertEqual(gemini.cost_usd(settings.MODEL, 1000, 800, 100), Decimal("0.00022"))

    def test_must_thinking_tokens_count_as_output(self):
        self.answer(http(body=written("Hi", thoughtsTokenCount=250)))
        self.ask(thinking="medium")
        self.assertEqual(self.rows[0]["output_tokens"], 350)
        self.assertEqual(self.rows[0]["cost_usd"], Decimal("0.000775"))

    def test_prices_have_the_date_they_were_checked(self):
        self.assertRegex(settings.PRICES_CHECKED, r"^20\d\d-\d\d-\d\d$")
        self.assertEqual(set(settings.PRICES), {"gemini-3.1-flash-lite", "gemini-embedding-2"})
        self.assertEqual({settings.MODEL, settings.EMBEDDING_MODEL}, set(settings.PRICES))


class GoodReplies(FakeServer):
    def test_generate_returns_text_and_saves_one_row(self):
        self.answer(http(body=written("The fee is 100.", cachedContentTokenCount=800)))
        self.assertEqual(self.ask(conversation_id="chat", message_id=7), "The fee is 100.")
        self.assertEqual(len(self.rows), 1)
        row = self.rows[0]
        self.assertGreaterEqual(row.pop("ms"), 0)
        self.assertEqual(row, {
            "conversation_id": "chat", "message_id": 7, "step": "write", "model": "gemini-3.1-flash-lite",
            "input_tokens": 1000, "cached_tokens": 800, "output_tokens": 100, "cost_usd": Decimal("0.00022"),
        })

    def test_must_every_request_goes_to_the_server_of_alumnx_with_the_key_in_a_header(self):
        self.answer(http(body=written("Hi")), http(body=embedded()))
        for run, model in ((self.ask, "gemini-3.1-flash-lite:generateContent"),
                           (lambda: gemini.embed("search", "x"), "gemini-embedding-2:")):
            with self.subTest(model=model):
                run()
                self.assertEqual(self.request().url.host, "gemini.invalid")
                self.assertIn(model, str(self.request().url))
                self.assertNotIn(fake_gemini.KEY, str(self.request().url))
                self.assertEqual(self.request().headers["x-goog-api-key"], fake_gemini.KEY)

    def test_must_nothing_is_sent_without_the_key_or_the_server(self):
        """Without the server, the library would send the key to Google."""
        for name in fake_gemini.SETTINGS:
            with self.subTest(missing=name), mock.patch.dict("os.environ", {name: " "}):
                with self.assertRaises(gemini.GeminiError):
                    self.ask()
        self.server.assert_not_called()

    def test_generate_returns_a_checked_object(self):
        self.answer(http(body=written('{"city": "Pune", "days": 12}')))
        self.assertEqual(self.ask(schema=Course), Course(city="Pune", days=12))
        config = self.sent()["generationConfig"]
        self.assertEqual(config["responseMimeType"], "application/json")
        self.assertEqual(config["responseJsonSchema"]["properties"]["city"]["enum"], ["Pune", "Hyderabad"])

    def test_must_text_is_apart_from_instructions(self):
        self.answer(http(body=written("Hi")))
        self.ask()
        self.assertEqual(fake_gemini.text_in(self.request()), SECRET_TEXT)
        self.assertNotIn(SECRET_TEXT, json.dumps(self.sent()["systemInstruction"]))

    def test_must_thinking_level_and_reply_length_are_always_sent(self):
        for options, level in (({}, "MINIMAL"), ({"thinking": settings.RETRY_THINKING}, settings.RETRY_THINKING.upper())):
            with self.subTest(level=level):
                self.answer(http(body=written("Hi")))
                self.ask(**options)
                config = self.sent()["generationConfig"]
                self.assertEqual(list(config["thinkingConfig"].values()), [level])
                self.assertEqual(config["maxOutputTokens"], 4096)

    def test_embed_uses_the_recommended_formats(self):
        for title, expected in (
            (None, "task: search result | query: the fee"),
            ("Fees", "title: Fees | text: the fee"),
            ("", "title: none | text: the fee"),
        ):
            with self.subTest(title=title):
                self.answer(http(body=embedded()))
                self.assertEqual(len(gemini.embed("search", "the fee", document_title=title)), 768)
                sent = json.dumps(self.sent())
                self.assertIn(json.dumps([{"text": expected}]), sent)
                self.assertIn('"outputDimensionality": 768', sent)
                self.assertEqual(self.rows[-1]["input_tokens"], 12)
                self.assertEqual(self.rows[-1]["cost_usd"], Decimal("0.0000024"))


class BadReplies(FakeServer):
    def fails(self, run, reply):
        """Check for one clear error without visitor text, and one saved row."""
        self.rows.clear()
        self.answer(reply)
        with self.assertRaises(gemini.GeminiError) as caught:
            run()
        self.assertNotIn(SECRET_TEXT, log_text(caught.exception))
        self.assertNotIsInstance(caught.exception, gemini.Unavailable)
        self.assertEqual(len(self.rows), 1)

    def test_must_useless_replies_raise_and_still_save_the_cost(self):
        for name, run, body in (
            ("empty text", self.ask, written("  ")),
            ("cut off", self.ask, written("The fee is", finish="MAX_TOKENS")),
            ("blocked", self.ask, written("", finish="SAFETY")),
            ("no text at all", self.ask, {**written(""), "candidates": []}),
            ("not json", lambda: self.ask(schema=Course), written(f"Sure! {SECRET_TEXT}")),
            ("wrong type", lambda: self.ask(schema=Course), written(json.dumps({"city": "Pune", "days": SECRET_TEXT}))),
            ("missing field", lambda: self.ask(schema=Course), written('{"city": "Pune"}')),
            ("invented option", lambda: self.ask(schema=Course), written('{"city": "Paris", "days": 1}')),
        ):
            with self.subTest(name):
                self.fails(run, http(body=body))
                self.assertEqual(self.rows[0]["cost_usd"], Decimal("0.0004"))

    def test_must_unreadable_replies_raise_and_still_save_a_row(self):
        for name, reply in (
            ("not json", http(text="<html>oops</html>")),
            ("empty body", http(text="")),
            ("a list", http(body=[1, 2])),
            ("an empty object", http(body={})),
        ):
            for run in (self.ask, lambda: gemini.embed("search", "x")):
                with self.subTest(name):
                    self.fails(run, reply)
                    self.assertEqual(self.rows[0]["cost_usd"], 0)

    def test_bad_vectors_raise(self):
        self.fails(lambda: gemini.embed("search", "x"), http(body=embedded(size=10)))
        self.assertEqual(self.rows[0]["input_tokens"], 12)

    def test_must_a_request_over_200_kb_is_not_sent(self):
        for text in ("x" * 200_000, "है" * 20_000):  # in the request, one Hindi letter needs six bytes
            with self.subTest(text=text[:2]), self.assertRaises(gemini.GeminiError):
                gemini.generate("write", "Answer.", text)
        self.server.assert_not_called()


class BusyAndBroken(FakeServer):
    def test_must_waits_and_tries_again_when_busy(self):
        self.answer(http(429, MINUTE_LIMIT), http(502, text="<html>Bad gateway</html>"), http(body=written("Hi")))
        self.assertEqual(self.ask(), "Hi")
        waits = [call.args[0] for call in self.sleep.call_args_list]
        self.assertTrue(3 <= waits[0] < 4 and 10 <= waits[1] < 11, waits)
        self.assertEqual(len(self.rows), 1)

    def test_must_gives_up_with_one_clear_error_for_each_cause(self):
        tries = len(settings.GEMINI_WAITS_SECONDS) + 1
        for name, status, body, kind, count in (
            ("requests per minute", 429, MINUTE_LIMIT, gemini.TooManyRequests, tries),
            ("budget", 429, USED_UP, gemini.BudgetUsedUp, 1),  # waiting cannot help
            ("budget, other format", 429, {"detail": "Monthly budget used up"}, gemini.BudgetUsedUp, 1),
            ("502", 502, {"error": "Google did not reply"}, gemini.Unavailable, tries),
            ("503", 503, {}, gemini.Unavailable, tries),
        ):
            with self.subTest(name):
                self.server.reset_mock()
                self.server.side_effect = lambda request: http(status, body)
                with self.assertRaises(gemini.Unavailable) as caught:
                    self.ask()
                self.assertIs(type(caught.exception), kind)
                self.assertEqual((caught.exception.status, self.server.call_count), (status, count))

    def test_must_the_words_for_the_visitor_are_friendly_and_different(self):
        words = [kind.for_visitor for kind in (gemini.Unavailable, gemini.TooManyRequests, gemini.BudgetUsedUp)]
        self.assertEqual(len(set(words)), 3)
        for text, part in zip(words, ("does not answer", "Many questions", "budget")):
            with self.subTest(text=text):
                self.assertIn(part, text)
                self.assertNotRegex(text, r"(?i)knowledge base|not find|HTTP|\d{3}|Gemini")

    def test_does_not_wait_when_waiting_cannot_help(self):
        for name, status in (("wrong key", 401), ("wrong request", 400), ("unknown address", 404)):
            with self.subTest(name):
                self.answer(http(status, {"error": {"code": status, "message": SECRET_TEXT}}))
                with self.assertRaises(gemini.GeminiError) as caught:
                    self.ask()
                self.assertNotIsInstance(caught.exception, gemini.Unavailable)
                self.assertNotIn(SECRET_TEXT, log_text(caught.exception))
        self.sleep.assert_not_called()

    def test_must_a_lost_connection_is_tried_again(self):
        for problem in (httpx2.RemoteProtocolError("closed"), httpx2.ConnectError("offline"), httpx2.ReadError("reset")):
            with self.subTest(problem=type(problem).__name__):
                self.answer(problem, http(body=written("Hi")))
                self.assertEqual(self.ask(), "Hi")

    def test_must_time_limit_and_lost_connection_raise_the_same_error(self):
        tries = len(settings.GEMINI_WAITS_SECONDS) + 1
        for problem, count in ((httpx2.ReadTimeout("slow"), 1), (httpx2.ConnectError("offline"), tries),
                               (httpx2.LocalProtocolError(SECRET_TEXT), tries)):
            with self.subTest(problem=type(problem).__name__):
                self.server.reset_mock()
                self.server.side_effect = problem
                with self.assertRaises(gemini.Unavailable) as caught:
                    self.ask()
                self.assertNotIn(SECRET_TEXT, log_text(caught.exception))
                self.assertEqual(self.server.call_count, count)
        self.assertEqual(self.request().extensions["timeout"]["read"], settings.GEMINI_TIME_LIMIT_SECONDS)


class Pace(FakeServer):
    """Alumnx allows 30 requests a minute for the whole app."""

    def setUp(self):
        super().setUp()
        self.now = 1000.0
        self.times = []
        self.replace("time.monotonic", side_effect=lambda: self.now)
        self.sleep.side_effect = self.move_on
        self.server.side_effect = self.reply

    def move_on(self, seconds):
        self.now += seconds

    def reply(self, request):
        self.times.append(self.now)
        return http(body=embedded() if "Embed" in str(request.url) else written("Hi"))

    def test_must_never_30_requests_in_one_minute(self):
        for number in range(100):  # writing and searching share the limit
            self.now += 0.5
            gemini.embed("load knowledge", "x", "title") if number % 3 else self.ask_patiently()
        busiest = max(sum(start <= time < start + 60 for time in self.times) for start in self.times)
        self.assertEqual((len(self.times), busiest), (100, settings.REQUESTS_PER_MINUTE))
        self.assertLess(busiest, 30)

    def ask_patiently(self):
        with mock.patch("gemini.LONGEST_WAIT_FOR_A_TURN_SECONDS", 300):
            self.ask()

    def test_must_tries_after_an_error_count_too(self):
        self.server.side_effect = lambda request: http(502, {})
        with self.assertRaises(gemini.Unavailable):
            self.ask()
        self.assertEqual(len(gemini.turns), len(settings.GEMINI_WAITS_SECONDS) + 1)

    def test_must_a_visitor_waits_a_little_and_then_reads_that_it_is_busy(self):
        for _ in range(settings.REQUESTS_PER_MINUTE):
            self.ask()
        with self.assertRaises(gemini.TooManyRequests):  # the next turn is a whole minute away
            self.ask()
        self.assertEqual(len(self.times), settings.REQUESTS_PER_MINUTE)  # so it was not sent
        self.now += 40
        self.ask()  # now the next turn is near enough to wait for it
        self.assertEqual(self.now, 1000 + gemini.MINUTE)

    def test_must_many_visitors_at_the_same_time_share_the_limit(self):
        def visitor(_):
            try:
                return self.ask()
            except gemini.TooManyRequests:
                return "busy"

        with ThreadPoolExecutor(20) as pool:
            results = list(pool.map(visitor, range(60)))
        self.assertEqual(results.count("Hi"), settings.REQUESTS_PER_MINUTE)


class Budget(FakeServer):
    def show(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            print("\n".join(budget.lines(gemini.budget(), fake_gemini.KEY)))
        return output.getvalue()

    def test_must_the_budget_is_shown_without_the_key(self):
        self.answer(http(body={"key": fake_gemini.KEY, "budget": {"left_usd": 0.41}, "resets": "2027-01-01"}))
        self.assertEqual(self.show().split("\n")[:2], ["left_usd: 0.41", "resets: 2027-01-01"])
        self.assertEqual(str(self.request().url), "https://gemini.invalid/v1/usage")
        self.assertEqual(self.request().headers["authorization"], f"Bearer {fake_gemini.KEY}")

    def test_must_every_problem_is_one_error_without_the_key(self):
        for problem in (http(401, {"error": f"bad key {fake_gemini.KEY}"}), http(text="<html>"), httpx2.ConnectError("x")):
            self.answer(problem)
            with self.assertRaises(gemini.GeminiError) as caught:
                gemini.budget()
            self.assertNotIn(fake_gemini.KEY, str(caught.exception))


class Saving(unittest.TestCase):
    def test_must_row_is_saved_with_its_links(self):
        """Uses the real database with a made-up reply, and undoes everything."""
        connection = database.connect()
        self.addCleanup(connection.close)
        visitor = connection.execute("insert into visitors default values returning id").fetchone()[0]
        chat = connection.execute(
            "insert into conversations (visitor_id) values (%s) returning id", [visitor]
        ).fetchone()[0]
        message = connection.execute(
            "insert into messages (conversation_id, role, text) values (%s, 'user', 'Hi') returning id", [chat]
        ).fetchone()[0]

        @contextmanager
        def same_connection():
            yield connection

        fake_gemini.start(self, lambda request: http(body=written("Hi", cachedContentTokenCount=800)))
        with mock.patch("database.connect", same_connection):
            gemini.generate("write", "Answer.", "Hi", conversation_id=chat, message_id=message)
        row = connection.execute(
            "select conversation_id, step, model, input_tokens, cached_tokens, output_tokens, cost_usd"
            " from model_calls where message_id = %s", [message]
        ).fetchone()
        self.assertEqual(row, (chat, "write", "gemini-3.1-flash-lite", 1000, 800, 100, Decimal("0.0002200000")))


class OneFile(unittest.TestCase):
    def test_must_only_one_file_talks_to_gemini(self):
        files = [
            file.name for file in (ROOT / "backend").glob("*.py")
            if any(sign in file.read_text(encoding="utf-8")
                   for sign in ("generativelanguage", "google.genai", "from google", "httpx2", "onrender.com"))
        ]
        self.assertEqual(files, ["gemini.py"])

    def test_must_the_old_models_and_the_old_key_are_gone(self):
        files = [*(ROOT / "backend").glob("*.py"), ROOT / "backend" / ".env.example", ROOT / "backend" / "schema.sql"]
        for file in files:
            with self.subTest(file=file.name):
                self.assertNotRegex(
                    file.read_text(encoding="utf-8"),
                    re.compile(r"GEMINI_API_KEY|decision-2|3\.5-flash|3\.6-flash|helium|hydrogen|STRONG_|/interactions|decide\("),
                )


if __name__ == "__main__":
    unittest.main()
