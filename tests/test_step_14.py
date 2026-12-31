"""Step 14 checks: the feedback of the visitor and of the AI.

The database is real and every test undoes its rows. The model is made up, so nothing costs money.
"""

import sys
import unittest
from pathlib import Path
from uuid import uuid4

import httpx2
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import test_step_08  # noqa: E402
from main import app  # noqa: E402

QUESTION = "What do you teach?"


class Feedback(test_step_08.FakeGemini):
    def ask(self, sentiment="neutral", confidence=0.95, chat=None, **more):
        """Send a message with this mood. Return the chat and the id of the answer."""
        self.labels.update(sentiment=sentiment, sentiment_confidence=confidence)
        body = self.send(QUESTION, chat, **more).json()
        return body.get("chat_id"), body.get("message_id")

    def rate(self, message, rating, browser=None):
        return (browser or self.browser).put(f"/api/messages/{message}/rating", json={"rating": rating})

    def rows(self, message):
        """The saved ratings of one answer, such as {"human": ("happy", None)}."""
        found = self.db.execute("select source, rating, confidence from feedback where message_id = %s", [message]).fetchall()
        self.assertEqual(len(found), len({source for source, _, _ in found}))
        return {source: (rating, confidence and round(confidence, 2)) for source, rating, confidence in found}

    def in_chat(self, chat):
        return self.browser.get(f"/api/chats/{chat}").json()["messages"]


class Human(Feedback):
    def test_must_the_visitor_can_choose_change_and_find_it_again(self):
        chat, answer = self.ask()
        self.assertIsNone(self.in_chat(chat)[1]["rating"])
        for rating in ("happy", "neutral", "not_happy", "not_happy"):
            with self.subTest(rating):
                reply = self.rate(answer, rating)
                self.assertEqual((reply.status_code, reply.json()), (200, {"rating": rating}))
                self.assertEqual(self.rows(answer)["human"], (rating, None))
                self.assertEqual([message["rating"] for message in self.in_chat(chat)], [None, rating])

    def test_must_only_the_visitor_of_the_chat_can_rate(self):
        chat, answer = self.ask()
        self.rate(answer, "happy")
        stranger = TestClient(app)
        stranger.get("/api/chats")  # a real visitor with a cookie of their own
        made_up = TestClient(app, cookies={"visitor": str(uuid4())})
        for name, browser in (("another visitor", stranger), ("without a cookie", TestClient(app)), ("a made-up cookie", made_up)):
            with self.subTest(name):
                reply = self.rate(answer, "not_happy", browser)
                self.assertEqual((reply.status_code, reply.json()), (404, {"error": "This answer does not exist."}))
        self.assertEqual(self.rows(answer)["human"], ("happy", None))

    def test_must_only_answers_and_only_the_three_words(self):
        chat, answer = self.ask()
        question = self.in_chat(chat)[0]["id"]
        for message in (question, 0, -1, 10 ** 30):
            with self.subTest(message):
                self.assertEqual(self.rate(message, "happy").status_code, 404)
        for rating in ("angry", "Happy", "", None, 5):
            with self.subTest(rating):
                self.assertEqual(self.rate(answer, rating).status_code, 422)
        self.assertEqual((self.rows(question), set(self.rows(answer))), ({}, {"ai"}))


class Ai(Feedback):
    def test_must_every_answer_gets_a_rating_without_an_extra_call(self):
        _, answer = self.ask("happy", 0.8)
        self.assertEqual(self.rows(answer), {"ai": ("happy", 0.8)})
        self.assertEqual(self.names(), ["understand", "search", "write"])
        for intent in ("greeting", "human", "jobs", "unsure"):  # also the replies that need no lane A
            with self.subTest(intent):
                self.labels["intent"] = intent
                self.assertEqual(self.rows(self.ask("not_happy", 0.7)[1]), {"ai": ("not_happy", 0.7)})

    def test_must_the_next_message_updates_the_rating_of_the_last_answer(self):
        chat, first = self.ask("neutral", 0.9)
        _, second = self.ask("not_happy", 0.75, chat)
        self.assertEqual((self.rows(first), self.rows(second)), ({"ai": ("not_happy", 0.75)},) * 2)
        _, third = self.ask("happy", 0.6, chat)
        self.assertEqual([self.rows(answer)["ai"] for answer in (first, second, third)],
                         [("not_happy", 0.75), ("happy", 0.6), ("happy", 0.6)])  # only the last answer changes

    def test_must_another_chat_changes_nothing(self):
        _, answer = self.ask("happy", 0.9)
        self.ask("not_happy", 0.9)
        self.assertEqual(self.rows(answer), {"ai": ("happy", 0.9)})

    def test_must_the_next_message_counts_also_when_its_own_answer_fails(self):
        chat, answer = self.ask("neutral", 0.9)
        self.gemini.side_effect = lambda request: self.fail_after_understand(request)
        sent_id = str(uuid4())
        with self.assertLogs("uvicorn.error", "ERROR"):
            self.assertEqual(self.ask("not_happy", 0.8, chat, sent_id=sent_id)[1], None)
        self.assertEqual(self.rows(answer), {"ai": ("not_happy", 0.8)})
        self.gemini.side_effect = self.reply
        _, later = self.ask("not_happy", 0.7, chat)  # maybe angry about the missing answer, so the old one keeps its rating
        self.assertEqual((self.rows(answer), self.rows(later)), ({"ai": ("not_happy", 0.8)}, {"ai": ("not_happy", 0.7)}))

    def fail_after_understand(self, request):
        reply = self.reply(request)
        if self.names()[-1] != "understand":
            raise httpx2.ConnectError("down")
        return reply

    def test_must_the_same_message_again_changes_nothing(self):
        chat, first = self.ask("happy", 0.9)
        sent_id = str(uuid4())
        _, second = self.ask("not_happy", 0.8, chat, sent_id=sent_id)
        before = (self.rows(first), self.rows(second))
        self.assertEqual(self.ask("happy", 0.5, chat, sent_id=sent_id), (chat, second))
        self.assertEqual((self.rows(first), self.rows(second)), before)

    def test_a_confidence_outside_0_and_1_does_not_cost_the_visitor_the_answer(self):
        for confidence, saved in ((95, 1.0), (-1, 0.0)):
            with self.subTest(confidence):
                self.assertEqual(self.rows(self.ask("happy", confidence)[1]), {"ai": ("happy", saved)})


class NeverMixed(Feedback):
    def test_must_both_ratings_are_separate_rows_and_never_change_each_other(self):
        chat, answer = self.ask("neutral", 0.9)
        self.rate(answer, "happy")
        self.assertEqual(self.rows(answer), {"ai": ("neutral", 0.9), "human": ("happy", None)})
        self.ask("not_happy", 0.8, chat)  # the AI changes its mind
        self.assertEqual(self.rows(answer), {"ai": ("not_happy", 0.8), "human": ("happy", None)})
        self.rate(answer, "neutral")  # and the visitor too
        self.assertEqual(self.rows(answer), {"ai": ("not_happy", 0.8), "human": ("neutral", None)})

    def test_must_the_page_never_shows_the_rating_of_the_ai_as_a_choice(self):
        chat, answer = self.ask("not_happy", 0.9)
        self.assertEqual([message["rating"] for message in self.in_chat(chat)], [None, None])
        self.assertNotIn("sentiment", self.browser.get(f"/api/chats/{chat}").text)


if __name__ == "__main__":
    unittest.main()
