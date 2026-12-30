"""Step 4 checks: Gemini and cost. No test here calls Gemini: every reply is made up."""

import json
import sys
import traceback
import unittest
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from unittest import mock

import httpx
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import database  # noqa: E402
import gemini  # noqa: E402
import settings  # noqa: E402

SECRET_TEXT = "my private resume text"
QUESTIONS = {
    "is_question": {"type": "noul", "instructions": "Is this a question?"},
    "topic": {"type": "choice", "instructions": "What is it about?", "criteria": {"fees": "Money", "other": "Else"}},
}


class Course(BaseModel):
    city: str
    days: int


def written(text, status="completed", **usage):
    usage = {"total_input_tokens": 1000, "total_cached_tokens": 0, "total_output_tokens": 100, **usage}
    steps = [{"type": "thought"}, {"type": "model_output", "content": [{"type": "text", "text": text}]}]
    return {"status": status, "steps": steps, "usage": usage}


def decided(topic="fees"):
    return {
        "answers": {
            "is_question": {"type": "noul", "noul": 0.2, "confidence": 0.8},
            "topic": {"type": "choice", "choice": topic, "confidence": 0.9},
        },
        "usage": {"total_input_tokens": 200, "total_output_tokens": 0},
    }


def embedded(size=768):
    return {"embedding": {"values": [0.1] * size}, "usageMetadata": {"promptTokenCount": 12}}


def log_text(error):
    """What a server log would show for this error."""
    return "".join(traceback.format_exception(error))


def http(status=200, body=None, text=None):
    return httpx.Response(status, text=json.dumps(body) if text is None else text)


class FakeGemini(unittest.TestCase):
    """Every test gets a fake Gemini, a fake wait and a list instead of the database."""

    def setUp(self):
        self.rows = []
        self.post = self.replace("httpx.post")
        self.sleep = self.replace("time.sleep")
        self.replace("database.save_model_call", side_effect=self.rows.append)
        self.used_up = self.replace("database.models_at_daily_limit", return_value=set())
        self.save_limit = self.replace("database.save_daily_limit")

    def replace(self, target, **options):
        patch = mock.patch(target, **options)
        self.addCleanup(patch.stop)
        return patch.start()

    def answer(self, *replies):
        self.post.side_effect = replies

    def sent(self):
        return self.post.call_args.kwargs["json"]

    def ask(self, **options):
        return gemini.generate("write", "Answer the question.", SECRET_TEXT, **options)


class Cost(FakeGemini):
    def test_must_cost_of_each_model(self):
        for model, tokens, expected in (
            (settings.DECISION_MODEL, (1_000_000, 0, 0), "0.10"),
            (settings.EMBEDDING_MODEL, (1_000_000, 0, 0), "0.20"),
            (settings.WRITING_MODEL, (1_000_000, 0, 1_000_000), "2.80"),
            *((model, (1_000_000, 0, 1_000_000), "9.00") for model in settings.STRONG_MODELS),
            ("gemini-helium", (1_000_000, 1_000_000, 0), "0.075"),
            ("gemini-4-hydrogen", (1_000_000, 1_000_000, 0), "0.075"),
            ("gemini-3.6-flash", (1_000_000, 1_000_000, 0), "0.15"),
        ):
            with self.subTest(model=model):
                self.assertEqual(gemini.cost_usd(model, *tokens), Decimal(expected))

    def test_must_cached_tokens_cost_less_and_are_not_counted_twice(self):
        # 200 normal x 0.30 + 800 cached x 0.03 + 100 output x 2.50 = 334 per million
        self.assertEqual(gemini.cost_usd(settings.WRITING_MODEL, 1000, 800, 100), Decimal("0.000334"))

    def test_must_thinking_tokens_count_as_output(self):
        self.answer(http(body=written("Hi", total_thought_tokens=250)))
        self.ask(strong=True)
        self.assertEqual(self.rows[0]["output_tokens"], 350)
        self.assertEqual(self.rows[0]["cost_usd"], Decimal("0.004125"))

    def test_prices_have_the_date_they_were_checked(self):
        self.assertRegex(settings.PRICES_CHECKED, r"^20\d\d-\d\d-\d\d$")
        used = {settings.DECISION_MODEL, settings.EMBEDDING_MODEL, settings.WRITING_MODEL, *settings.STRONG_MODELS}
        self.assertEqual(set(settings.PRICES), used)
        self.assertEqual(len(used), 6)


class GoodReplies(FakeGemini):
    def test_generate_returns_text_and_saves_one_row(self):
        self.answer(http(body=written("The fee is 100.", total_cached_tokens=800)))
        self.assertEqual(self.ask(conversation_id="chat", message_id=7), "The fee is 100.")
        self.assertEqual(len(self.rows), 1)
        row = self.rows[0]
        self.assertGreaterEqual(row.pop("ms"), 0)
        self.assertEqual(row, {
            "conversation_id": "chat", "message_id": 7, "step": "write", "model": "gemini-3.5-flash-lite",
            "input_tokens": 1000, "cached_tokens": 800, "output_tokens": 100, "cost_usd": Decimal("0.000334"),
        })

    def test_generate_returns_a_checked_object(self):
        self.answer(http(body=written('{"city": "Pune", "days": 12}')))
        self.assertEqual(self.ask(schema=Course), Course(city="Pune", days=12))
        self.assertIn("days", self.sent()["response_format"]["schema"]["properties"])

    def test_must_text_is_not_stored_and_is_apart_from_instructions(self):
        self.answer(http(body=written("Hi")))
        self.ask()
        self.assertIs(self.sent()["store"], False)
        self.assertEqual(self.sent()["input"], SECRET_TEXT)
        self.assertNotIn(SECRET_TEXT, self.sent()["system_instruction"])

    def test_decide_returns_labels_with_confidence(self):
        self.answer(http(body=decided()))
        labels = gemini.decide("understand", "The fee", QUESTIONS)
        self.assertEqual(labels, {"is_question": (False, 0.8), "topic": ("fees", 0.9)})
        self.assertEqual(self.rows[0]["cost_usd"], Decimal("0.00002"))

    def test_embed_uses_the_recommended_formats(self):
        for title, expected in (
            (None, "task: search result | query: the fee"),
            ("Fees", "title: Fees | text: the fee"),
            ("", "title: none | text: the fee"),
        ):
            with self.subTest(title=title):
                self.answer(http(body=embedded()))
                self.assertEqual(len(gemini.embed("search", "the fee", document_title=title)), 768)
                self.assertEqual(self.sent()["content"], {"parts": [{"text": expected}]})
                self.assertEqual(self.sent()["output_dimensionality"], 768)
                self.assertEqual(self.rows[-1]["input_tokens"], 12)


class BadReplies(FakeGemini):
    def fails(self, run, reply):
        """Check for one clear error without visitor text, and one saved row."""
        self.rows.clear()
        self.answer(reply)
        with self.assertRaises(gemini.GeminiError) as caught:
            run()
        self.assertNotIn(SECRET_TEXT, log_text(caught.exception))
        self.assertEqual(len(self.rows), 1)

    def test_must_useless_replies_raise_and_still_save_the_cost(self):
        for name, run, body in (
            ("empty text", self.ask, written("  ")),
            ("cut off", self.ask, written("The fee is", status="incomplete")),
            ("no steps", self.ask, {**written(""), "steps": []}),
            ("not json", lambda: self.ask(schema=Course), written(f"Sure! {SECRET_TEXT}")),
            ("wrong type", lambda: self.ask(schema=Course), written(json.dumps({"city": "Pune", "days": SECRET_TEXT}))),
            ("missing field", lambda: self.ask(schema=Course), written('{"city": "Pune"}')),
        ):
            with self.subTest(name):
                self.fails(run, http(body=body))
                self.assertEqual(self.rows[0]["cost_usd"], Decimal("0.00055"))

    def test_must_unreadable_replies_raise_and_still_save_a_row(self):
        for name, reply in (
            ("not json", http(text="<html>oops</html>")),
            ("empty body", http(text="")),
            ("a list", http(body=[1, 2])),
            ("an empty object", http(body={})),
        ):
            with self.subTest(name):
                self.fails(self.ask, reply)
                self.assertEqual(self.rows[0]["cost_usd"], 0)

    def test_bad_labels_and_vectors_raise(self):
        self.fails(lambda: gemini.decide("understand", "x", QUESTIONS), http(body=decided(topic="invented")))
        self.fails(lambda: gemini.decide("understand", "x", QUESTIONS), http(body={**decided(), "answers": {}}))
        self.fails(lambda: gemini.embed("search", "x"), http(body=embedded(size=10)))
        self.assertEqual(self.rows[0]["input_tokens"], 12)


class BusyAndBroken(FakeGemini):
    BUSY = {"error": {"code": "rate_limit_exceeded", "message": "slow down"}}

    def test_must_waits_and_tries_again_when_busy(self):
        self.answer(http(429, self.BUSY), http(503, self.BUSY), http(body=written("Hi")))
        self.assertEqual(self.ask(), "Hi")
        waits = [call.args[0] for call in self.sleep.call_args_list]
        self.assertTrue(2 <= waits[0] < 3 and 4 <= waits[1] < 5, waits)
        self.assertEqual(len(self.rows), 1)

    def test_must_gives_up_with_one_clear_error(self):
        self.post.side_effect = None
        self.post.return_value = http(429, self.BUSY)
        with self.assertRaises(gemini.GeminiError) as caught:
            self.ask()
        self.assertEqual(caught.exception.status, 429)
        self.assertEqual(self.post.call_count, 6)
        self.assertGreaterEqual(sum(settings.GEMINI_WAITS_SECONDS), 60)

    def test_does_not_wait_when_waiting_cannot_help(self):
        for name, status, code in (
            ("daily limit", 429, "quota_exceeded"),
            ("daily limit, older format", 429, "GenerateRequestsPerDayPerProjectPerModel-FreeTier"),
            ("wrong key", 401, "authentication"),
            ("wrong request", 400, "invalid_request"),
        ):
            with self.subTest(name):
                self.answer(http(status, {"error": {"code": code, "message": SECRET_TEXT}}))
                with self.assertRaises(gemini.GeminiError) as caught:
                    self.ask()
                self.assertNotIn(SECRET_TEXT, log_text(caught.exception))
        self.sleep.assert_not_called()

    def test_does_not_wait_for_the_daily_limit_of_the_free_tier(self):
        message = "Rate limit exceeded (limit: 20 requests per day on Free Tier). Please retry in 23h14m39s."
        self.answer(http(429, {"error": {"code": "too_many_requests", "message": message}}))
        with self.assertRaises(gemini.GeminiError):
            self.ask()
        self.sleep.assert_not_called()

    def test_must_time_limit_and_lost_connection_raise_the_same_error(self):
        for problem in (httpx.ReadTimeout("slow"), httpx.ConnectError("offline"), httpx.LocalProtocolError(SECRET_TEXT)):
            with self.subTest(problem=type(problem).__name__):
                self.answer(problem)
                with self.assertRaises(gemini.GeminiError) as caught:
                    self.ask()
                self.assertNotIn(SECRET_TEXT, log_text(caught.exception))
        self.assertEqual(self.post.call_args.kwargs["timeout"], settings.GEMINI_TIME_LIMIT_SECONDS)


class StrongModels(FakeGemini):
    """The retry goes to the next model when a model cannot answer now."""

    MODELS = settings.STRONG_MODELS

    def limit(self, reset=" Please retry in 22h56m9s or upgrade your tier."):
        message = f"Rate limit exceeded (limit: 20 requests per day on Free Tier).{reset}"
        return http(429, {"error": {"code": "too_many_requests", "message": message}})

    def called(self):
        return [call.kwargs["json"]["model"] for call in self.post.call_args_list]

    def test_must_a_daily_limit_moves_to_the_next_model_at_once(self):
        self.answer(self.limit(), self.limit(), http(body=written("Hi")))
        self.assertEqual(self.ask(strong=True), "Hi")
        self.assertEqual(self.called(), list(self.MODELS[:3]))
        self.sleep.assert_not_called()
        self.assertEqual([row["model"] for row in self.rows], list(self.MODELS[:3]))
        self.assertEqual([row["cost_usd"] for row in self.rows], [0, 0, Decimal("0.00225")])

    def test_must_the_limit_is_remembered_until_it_resets(self):
        for reset, seconds in (
            (" Please retry in 22h56m9s or upgrade", 22 * 3600 + 56 * 60 + 10), (" Please retry in 5m3.2s.", 304),
            (" Please retry in 0.4s.", 1), ("", settings.DAILY_LIMIT_WAIT_SECONDS),
        ):
            with self.subTest(reset=reset):
                self.answer(self.limit(reset), http(body=written("Hi")))
                self.ask(strong=True)
                self.assertEqual(self.save_limit.call_args.args, (self.MODELS[0], seconds))

    def test_must_a_remembered_model_is_not_called(self):
        self.used_up.return_value = set(self.MODELS[:2])
        self.answer(http(body=written("Hi")))
        self.ask(strong=True)
        self.assertEqual(self.called(), [self.MODELS[2]])

    def test_must_the_writing_model_is_the_last_resort(self):
        self.answer(*[self.limit()] * len(self.MODELS), http(body=written("Hi")))
        self.assertEqual(self.ask(strong=True), "Hi")
        self.assertEqual(self.called(), [*self.MODELS, settings.WRITING_MODEL])
        self.assertEqual(self.rows[-1]["model"], settings.WRITING_MODEL)
        self.assertEqual(self.rows[-1]["cost_usd"], Decimal("0.00055"))  # its own low price
        self.assertEqual(self.sent()["generation_config"], {"thinking_level": "medium"})
        self.assertIs(self.sent()["store"], False)
        self.assertNotIn("cache_control", self.sent())

    def test_must_the_last_resort_gets_a_few_quick_tries(self):
        self.used_up.return_value = set(self.MODELS)
        self.answer(http(503, {}), http(503, {}), http(503, {}), http(body=written("Hi")))
        self.assertEqual(self.ask(strong=True), "Hi")
        self.assertEqual(self.called(), [settings.WRITING_MODEL] * 4)
        self.assertLess(sum(call.args[0] for call in self.sleep.call_args_list), 18)

    def test_must_nobody_can_answer_is_its_own_error(self):
        self.post.side_effect = None
        self.post.return_value = http(503, {})
        with self.assertRaises(gemini.Unavailable):
            self.ask(strong=True)
        self.assertEqual(self.called(), [*self.MODELS, *[settings.WRITING_MODEL] * 4])

    def test_must_an_overloaded_or_slow_model_moves_to_the_next_at_once(self):
        for name, problem in (
            ("overloaded", http(503, {})), ("too slow", httpx.ReadTimeout("slow")), ("offline", httpx.ConnectError("x")),
            ("limit per minute", http(429, {"error": {"message": "5 requests per minute. Please retry in 31s."}})),
        ):
            with self.subTest(name):
                self.post.reset_mock()
                self.answer(problem, http(body=written("Hi")))
                self.assertEqual(self.ask(strong=True), "Hi")
                self.assertEqual(self.called(), list(self.MODELS[:2]))
        self.sleep.assert_not_called()
        self.save_limit.assert_not_called()  # it may work again for the next visitor

    def test_must_slow_models_together_take_about_a_minute_at_most(self):
        now = [0]

        def slow(*args, timeout, **options):
            now[0] += timeout
            raise httpx.ReadTimeout("slow")

        self.replace("time.perf_counter", side_effect=lambda: now[0])
        self.post.side_effect = slow
        with self.assertRaises(gemini.Unavailable):
            self.ask(strong=True)
        self.assertEqual(self.called(), [*self.MODELS[:2], settings.WRITING_MODEL])
        self.assertEqual([call.kwargs["timeout"] for call in self.post.call_args_list], [25, 15, 25])

    def test_must_a_wrong_request_does_not_change_the_model(self):
        """Another model would refuse it too, and switching would hide our own mistake."""
        self.answer(http(400, {}))
        with self.assertRaises(gemini.GeminiError) as caught:
            self.ask(strong=True)
        self.assertNotIsInstance(caught.exception, gemini.Unavailable)
        self.assertEqual(self.called(), [self.MODELS[0]])

    def test_must_every_strong_model_gets_the_same_request(self):
        requests = []
        for number, model in enumerate(self.MODELS):
            self.used_up.return_value = set(self.MODELS[:number])
            self.answer(http(body=written('{"city": "Pune", "days": 12}')))
            self.ask(strong=True, schema=Course)
            self.assertEqual(self.sent()["model"], model)
            self.assertEqual("cache_control" in self.sent(), model in settings.CHARGE_FOR_REMEMBERING)
            requests.append({k: v for k, v in self.sent().items() if k not in ("model", "cache_control")})
        self.assertEqual(requests, [requests[0]] * len(self.MODELS))
        self.assertIs(requests[0]["store"], False)
        self.assertEqual(requests[0]["generation_config"], {"thinking_level": "low"})

    def test_the_daily_limit_of_the_writing_model_uses_no_strong_model(self):
        self.answer(self.limit())
        with self.assertRaises(gemini.Unavailable):
            self.ask()
        self.assertEqual(self.called(), [settings.WRITING_MODEL])


class Saving(unittest.TestCase):
    def test_must_a_daily_limit_ends_at_its_reset(self):
        """Uses the real database with made-up model names, and undoes everything."""
        connection = database.connect()
        self.addCleanup(connection.close)

        @contextmanager
        def same_connection():
            yield connection

        with mock.patch("database.connect", same_connection):
            for wait in (0, 3600):  # the second save replaces the first
                database.save_daily_limit("test model", wait)
                self.assertEqual("test model" in database.models_at_daily_limit(), wait > 0)
            left = connection.execute(
                "select extract(epoch from resets_at - now()) from daily_limits where model = 'test model'"
            ).fetchall()
            self.assertEqual([round(row[0]) for row in left], [3600])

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

        reply = http(body=written("Hi", total_cached_tokens=800))
        with mock.patch("database.connect", same_connection), mock.patch("httpx.post", return_value=reply):
            gemini.generate("write", "Answer.", "Hi", conversation_id=chat, message_id=message)
        row = connection.execute(
            "select conversation_id, step, model, input_tokens, cached_tokens, output_tokens, cost_usd"
            " from model_calls where message_id = %s", [message]
        ).fetchone()
        self.assertEqual(row, (chat, "write", "gemini-3.5-flash-lite", 1000, 800, 100, Decimal("0.0003340000")))


class OneFile(unittest.TestCase):
    def test_must_only_one_file_talks_to_gemini(self):
        files = [
            file.name for file in (ROOT / "backend").glob("*.py")
            if any(sign in file.read_text(encoding="utf-8") for sign in ("generativelanguage", "google.genai", "from google"))
        ]
        self.assertEqual(files, ["gemini.py"])


if __name__ == "__main__":
    unittest.main()
