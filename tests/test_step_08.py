"""Step 8 checks: the agent and the backend.

Most tests use the real database and a made-up Gemini, and undo everything. RealChat and RealMemory ask real
questions (about 50 Gemini calls, 0.04 USD).
"""

import json
import os
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock
from uuid import uuid4

import httpx2
import psycopg
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import agent  # noqa: E402
import answer  # noqa: E402
import chats  # noqa: E402
import database  # noqa: E402
import fake_gemini  # noqa: E402
import gemini  # noqa: E402
import guard  # noqa: E402
import memory  # noqa: E402
import recall  # noqa: E402
from fake_gemini import embedded, http, written  # noqa: E402
from main import app  # noqa: E402
from understand import UNDERSTAND  # noqa: E402

PRIVATE = "my secret salary is 77 lakh"
GOOD = {"sections": [1], "program": "none", "answer": "We teach AI."}
NOT_THERE = {"parts": [{"asked": "what you teach", "quote": "", "stated": False, "answer": ""}], "sections": [], "program": "none"}
YOU_SAID = {"said": "3 years", "about_alumnx": False, "answer": "You said you have 3 years of experience."}


class OneConnection(unittest.TestCase):
    """All database work goes through one connection, which is rolled back at the end."""

    def setUp(self):
        self.db = database.connect()
        self.addCleanup(self.db.close)  # closing without a commit undoes everything

        @contextmanager
        def same_connection():
            yield self.db

        self.replace("database.connect", side_effect=same_connection)
        guard.sent.clear()
        self.browser = TestClient(app)

    def replace(self, target, **options):
        patch = mock.patch(target, **options)
        self.addCleanup(patch.stop)
        return patch.start()

    def one(self, query, *values):
        return self.db.execute(query, values).fetchone()

    def send(self, text, chat=None, browser=None, **more):
        return (browser or self.browser).post("/api/messages", json={"text": text, "chat_id": chat, **more})


class FakeGemini(OneConnection):
    def setUp(self):
        super().setUp()
        self.calls = []  # what was asked, and the input that was sent
        self.labels = {"follow_up": False, "needs_facts": False, "intent": "knowledge", "intent_confidence": 0.95,
                       "topic": "fees", "sentiment": "neutral", "sentiment_confidence": 0.95}
        self.drafts = [GOOD]  # the last one is used again and again
        self.recall = YOU_SAID
        self.said = lambda number: {"job": f"job {number}"}  # what the visitor said, for each summary
        self.gemini = fake_gemini.start(self, self.reply)

    def reply(self, request):
        gemini.turns.clear()  # a test sends more than one minute allows
        if "Embed" in str(request.url):
            self.calls.append(("search", None))
            return http(body=embedded())
        name = {UNDERSTAND: "understand", memory.SUMMARIZE: "summary", recall.RECALL: "answer from chat",
                answer.COMPLETE: "complete question", answer.COMPLETE + answer.ADD_FACTS: "complete with facts",
                }.get(fake_gemini.instructions_in(request), "write")
        self.calls.append((name, fake_gemini.text_in(request)))
        if name.startswith("complete"):
            return http(body=written("What does it cost?"))
        return http(body=written(json.dumps(self.written(name))))

    def written(self, name):
        if name == "understand":
            return self.labels
        if name == "summary":
            return {**dict.fromkeys(memory.FACTS, ""), "chat": "fees", **self.said(len(self.asked(name)))}
        if name == "answer from chat":
            return self.recall
        draft = self.drafts.pop(0) if len(self.drafts) > 1 else self.drafts[0]
        first = json.loads(self.calls[-1][1])["sections"][0]  # a good reply quotes the section that it names
        quote = first["text"][:60].rsplit(" ", 1)[0]
        return {"parts": [{"asked": "what you teach", "quote": quote, "stated": True, "answer": draft.get("answer", "")}], **draft}

    def names(self):
        return [name for name, _ in self.calls]

    def asked(self, name):
        return [json.loads(text) for asked, text in self.calls if asked == name]


class Messages(FakeGemini):
    def test_must_an_answer_with_sources_and_the_cost_of_every_step(self):
        reply = self.send("What do you teach?")
        body = reply.json()
        self.assertEqual((reply.status_code, body["answer"], body["answered"]), (200, "We teach AI.", True))
        self.assertEqual(len(body["sources"]), 1)
        self.assertEqual([step["step"] for step in body["steps"]], ["understand", "search", "write"])
        for step in body["steps"]:
            self.assertEqual(set(step), {"step", "model", "input_tokens", "output_tokens", "cost_usd", "ms"})
            self.assertGreater(step["cost_usd"], 0)
        for name in ("input_tokens", "output_tokens", "cost_usd"):
            self.assertAlmostEqual(body["total"][name], sum(step[name] for step in body["steps"]), places=9)
        saved = self.one("select role, text, topic, answered, sources from messages where id = %s", body["message_id"])
        self.assertEqual(saved, ("assistant", "We teach AI.", "fees", True, body["sources"]))

    def test_must_the_message_is_saved_before_the_first_ai_call_and_every_cost_row_points_to_it(self):
        seen = []

        def reply(request):
            seen.append(self.one("select count(*) from messages where text = 'What do you teach?'")[0])
            return self.reply(request)

        self.gemini.side_effect = reply
        chat = self.send("What do you teach?").json()["chat_id"]
        self.assertEqual(seen, [1, 1, 1])
        rows = self.db.execute(
            "select text, count(*) from model_calls join messages on messages.id = message_id"
            " where model_calls.conversation_id = %s group by text", [chat]
        ).fetchall()
        self.assertEqual(rows, [("What do you teach?", 3)])

    def test_must_answered_is_no_when_it_is_not_there_and_empty_when_we_could_not_check(self):
        self.drafts = [NOT_THERE]
        body = self.send("Is there a hostel?").json()
        self.assertIs(body["answered"], False)
        self.assertEqual([step["step"] for step in body["steps"]], ["understand", "search", "write", "retry"])
        self.replace("answer.write", side_effect=[answer.Reply(**NOT_THERE), gemini.Unavailable("busy")])
        body = self.send("Is there a hostel?").json()
        self.assertIsNone(body["answered"])
        self.assertIn("cannot check this fully", body["answer"])
        saved = self.one("select answered from messages where id = %s", body["message_id"])
        self.assertEqual(saved, (None,))

    def test_must_every_lane_has_its_reply(self):
        for intent, sentiment, part in (
            ("jobs", "neutral", "I need your resume"), ("greeting", "happy", "Happy to help"),
            ("human", "neutral", "support@alumnx.com"), ("human", "not_happy", "I am sorry about that"),
            ("off_topic", "neutral", "I can only help with"), ("unsure", "neutral", "should I look for jobs"),
        ):
            with self.subTest(intent=intent, sentiment=sentiment):
                self.calls.clear()
                self.labels.update(intent=intent, sentiment=sentiment)
                body = self.send("hello").json()
                self.assertIn(part, body["answer"])
                self.assertEqual((body["answered"], body["sources"]), (None, []))
                self.assertEqual([name for name, _ in self.calls], ["understand"])


class Visitors(FakeGemini):
    def test_must_the_cookie_is_httponly_and_secure_only_in_production(self):
        for place, secure in (("local", False), ("production", True)):
            with self.subTest(place), mock.patch.dict(os.environ, {"APP_ENV": place}):
                cookie = self.send("Hi", browser=TestClient(app)).headers["set-cookie"].lower()
                self.assertIn("httponly", cookie)
                self.assertIn("samesite=lax", cookie)
                self.assertEqual("secure" in cookie, secure)

    def test_must_a_visitor_keeps_the_id_and_a_made_up_id_is_replaced(self):
        self.send("Hi")
        first = self.browser.cookies["visitor"]
        self.send("Hi again")
        self.assertEqual(self.browser.cookies["visitor"], first)
        for made_up in (str(uuid4()), "' or 1=1 --", ""):
            with self.subTest(made_up):
                reply = self.send("Hi", browser=TestClient(app, cookies={"visitor": made_up}))
                self.assertEqual(reply.status_code, 200)
                self.assertNotIn(reply.cookies["visitor"], (made_up, first))

    def test_must_a_new_visitor_has_the_cookie_before_the_first_message(self):
        for made_up in (None, str(uuid4()), "nonsense"):
            with self.subTest(made_up):
                browser = TestClient(app, cookies={"visitor": made_up} if made_up else None)
                opened = browser.get("/api/chats")
                visitor = opened.cookies["visitor"]
                self.assertEqual((opened.json(), visitor == made_up), ([], False))
                self.assertIn("httponly", opened.headers["set-cookie"].lower())
                browser = TestClient(app, cookies={"visitor": visitor})
                self.assertEqual(browser.get("/api/chats").cookies["visitor"], visitor)
                self.assertEqual(self.send("Hi", browser=browser).cookies["visitor"], visitor)
                self.assertEqual(len(browser.get("/api/chats").json()), 1)

    def test_must_nobody_opens_or_uses_the_chat_of_another_visitor(self):
        mine = self.send(PRIVATE).json()["chat_id"]
        other = TestClient(app)
        self.send("Hi", browser=other)
        self.calls.clear()
        for name, stranger in (("no cookie", TestClient(app)), ("another visitor", other)):
            with self.subTest(name):
                for reply in (stranger.get(f"/api/chats/{mine}"), self.send("Hi", mine, stranger)):
                    self.assertEqual((reply.status_code, reply.json()["error"]), (404, "This chat does not exist."))
                self.assertNotIn(mine, [chat["id"] for chat in stranger.get("/api/chats").json()])
        self.assertEqual(self.calls, [])
        self.assertEqual(self.one("select count(*) from messages where conversation_id = %s", mine), (2,))
        self.assertEqual(self.browser.get(f"/api/chats/{mine}").status_code, 200)

    def test_must_chats_are_listed_newest_first_and_open_with_messages_and_cost(self):
        ids = [self.send(text).json()["chat_id"] for text in ("first", "second", "third")]
        for minutes, chat in enumerate(ids):  # all have the same time here, because this is one transaction
            self.one("update conversations set last_message_at = now() - %s * interval '1 minute' where id = %s returning 1",
                     10 - minutes, chat)
        self.assertEqual([chat["title"] for chat in self.browser.get("/api/chats").json()], ["third", "second", "first"])
        total = self.send("more", ids[0]).json()["total"]
        self.assertEqual(self.browser.get("/api/chats").json()[0]["id"], ids[0])
        chat = self.browser.get(f"/api/chats/{ids[0]}").json()
        self.assertEqual([(m["role"], m["text"]) for m in chat["messages"]], [
            ("user", "first"), ("assistant", "We teach AI."), ("user", "more"), ("assistant", "We teach AI.")])
        self.assertAlmostEqual(chat["total"]["cost_usd"], 2 * total["cost_usd"], places=9)
        steps = [[step["step"] for step in message.get("steps", [])] for message in chat["messages"]]
        self.assertEqual(steps, [[], ["understand", "search", "write"]] * 2)  # the page shows them after a reload
        self.assertEqual(TestClient(app).get("/api/chats").json(), [])

    def test_the_title_is_the_start_of_the_first_message(self):
        for message, title in (("  What is\n the fee? ", "What is the fee?"), ("word " * 40, "word " * 9 + "word…"),
                               ("x" * 80, "x" * 50 + "…")):
            with self.subTest(message=message[:20]):
                self.assertEqual(chats.title_of(message), title)


class SentTwice(FakeGemini):
    """The page gives every message an id. After "Try again" or a reload, the same message comes with the same id."""

    def saved(self, chat):
        return [(message["role"], message["text"]) for message in self.browser.get(f"/api/chats/{chat}").json()["messages"]]

    def test_must_a_failed_message_is_saved_once_and_then_answered(self):
        before = self.send("My first question").json()["chat_id"]
        for name, chat in (("new chat", None), ("old chat", before)):
            with self.subTest(name):
                sent_id = str(uuid4())
                self.gemini.side_effect = httpx2.ConnectError("down")
                with self.assertLogs("uvicorn.error", "ERROR"):
                    failed = self.send("What do you teach?", chat, sent_id=sent_id)
                self.gemini.side_effect = self.reply
                self.assertEqual(failed.status_code, 503)
                again = self.send("What do you teach?", chat, sent_id=sent_id).json()
                self.assertEqual([step["step"] for step in again["steps"]], ["understand"] + ["understand", "search", "write"])
                read = self.browser.get(f"/api/chats/{again['chat_id']}").json()
                self.assertEqual((read["messages"][-1]["steps"], read["total"]), (again["steps"], again["chat_total"]))
                self.assertEqual((again["chat_id"], again["answer"]), (failed.json()["chat_id"], "We teach AI."))
                self.assertEqual(self.saved(again["chat_id"])[-2:],
                                 [("user", "What do you teach?"), ("assistant", "We teach AI.")])
                self.assertEqual(len(self.saved(again["chat_id"])), 4 if chat else 2)
        self.assertEqual(len(self.browser.get("/api/chats").json()), 2)

    def test_must_an_answered_message_gets_the_same_answer_without_an_ai_call(self):
        sent_id = str(uuid4())
        first = self.send("What do you teach?", sent_id=sent_id).json()
        self.calls.clear()
        self.drafts = [{**GOOD, "answer": "Something else."}]
        for text, chat in (("What do you teach?", None), ("another text", first["chat_id"])):
            with self.subTest(text):
                self.assertEqual(self.send(text, chat, sent_id=sent_id).json(), first)
        self.assertEqual((self.calls, len(self.saved(first["chat_id"]))), ([], 2))

    def test_must_a_message_is_not_answered_twice_at_the_same_time(self):
        sent_id, second = str(uuid4()), []

        def reply(request):
            self.gemini.side_effect = self.reply  # only the first call does this
            second.append(self.send("What do you teach?", sent_id=sent_id))  # sent again while Gemini still works
            return self.reply(request)

        self.gemini.side_effect = reply
        first = self.send("What do you teach?", sent_id=sent_id)
        self.assertEqual((first.status_code, second[0].status_code), (200, 409))
        self.assertEqual((self.names(), len(self.saved(first.json()["chat_id"]))), (["understand", "search", "write"], 2))

    def test_must_the_id_of_another_visitor_opens_nothing(self):
        sent_id = str(uuid4())
        self.send(PRIVATE, sent_id=sent_id)
        self.calls.clear()
        reply = self.send("Hi", browser=TestClient(app), sent_id=sent_id)
        self.assertEqual((reply.status_code, reply.json()["error"]), (404, "This chat does not exist."))
        self.assertEqual(self.calls, [])

    def test_must_the_database_refuses_a_second_copy_and_a_second_answer(self):
        body = self.send("Hi", sent_id=str(uuid4())).json()
        for role, column in (("user", "sent_id"), ("assistant", "answer_to")):
            with self.subTest(column), self.assertRaises(psycopg.errors.UniqueViolation), self.db.transaction():
                self.db.execute(
                    f"insert into messages (conversation_id, role, text, {column}) select conversation_id, role, text, {column}"
                    " from messages where conversation_id = %s and role = %s", [body["chat_id"], role])


class Guard(FakeGemini):
    def test_must_empty_and_very_long_messages_cost_nothing_and_leave_nothing(self):
        before = self.one("select count(*) from visitors")
        for text, part in (("", "write a message"), (" \n\t\x00 ", "write a message"), ("x" * 2001, "too long")):
            with self.subTest(text=text[:5]):
                reply = self.send(text)
                self.assertEqual(reply.status_code, 400)
                self.assertIn(part, reply.json()["error"])
                self.assertNotIn("set-cookie", reply.headers)
        self.assertEqual((self.calls, self.one("select count(*) from visitors")), ([], before))
        self.assertEqual(self.send("x" * 2000).status_code, 200)
        broken = '{"text": "Hi\\u0000 there \\ud83d"}'  # a character that the database refuses, and half an emoji
        reply = self.browser.post("/api/messages", content=broken, headers={"content-type": "application/json"})
        self.assertEqual(reply.status_code, 200)

    def test_must_too_many_messages_are_refused_without_an_ai_call(self):
        self.send("Hi")
        me = self.browser.cookies["visitor"]
        with mock.patch.dict(guard.sent, {("visitor", agent.UUID(me)): [guard.time.monotonic()] * 20}):
            self.calls.clear()
            self.assertEqual(self.send("Hi").status_code, 429)
            self.assertEqual(self.calls, [])
            self.assertEqual(self.send("Hi", browser=TestClient(app)).status_code, 200)

    def test_must_limits_per_visitor_and_per_address_end_after_ten_minutes(self):
        clock = self.replace("guard.time.monotonic", return_value=1000)
        self.assertEqual([guard.over_limit("me", "home") for _ in range(20)], [None] * 20)
        self.assertEqual(guard.over_limit("me", "home"), guard.TOO_MANY)
        self.assertEqual(guard.over_limit("me", "another place"), guard.TOO_MANY)
        self.assertEqual([guard.over_limit(None, "home") for _ in range(40)], [None] * 40)  # new visitors, same address
        self.assertEqual(guard.over_limit(None, "home"), guard.TOO_MANY)
        self.assertIsNone(guard.over_limit("you", "another place"))
        clock.return_value = 1601
        self.assertIsNone(guard.over_limit("me", "home"))
        self.assertEqual(len(guard.sent), 2)  # the old ones are forgotten

    def test_the_address_comes_from_the_proxy_only_in_production(self):
        for place, address in (("local", "testclient"), ("production", "1.2.3.4")):
            with self.subTest(place), mock.patch.dict(os.environ, {"APP_ENV": place}):
                guard.sent.clear()
                self.browser.post("/api/messages", json={"text": "Hi"}, headers={"x-forwarded-for": "1.2.3.4, 10.0.0.1"})
                self.assertIn(("address", address), guard.sent)


class Memory(FakeGemini):
    def talk(self, count, chat=None):
        for number in range(count):
            chat = self.send(f"question {number}", chat).json()["chat_id"]
        return chat

    def test_must_a_short_chat_or_a_clear_message_never_pays_for_a_summary(self):
        chat = self.talk(3)
        self.labels["follow_up"] = True
        self.send("and that?", chat)
        self.assertEqual([len(sent["earlier_messages"]) for sent in self.asked("complete question")], [6])
        self.labels["follow_up"] = False
        self.talk(3, chat)
        self.assertEqual(self.asked("summary"), [])

    def test_must_a_follow_up_in_a_long_chat_gets_six_messages_and_a_summary_of_the_rest(self):
        chat = self.talk(5)
        self.labels["follow_up"] = True
        self.send("and that?", chat)
        summary, complete = self.asked("summary"), self.asked("complete question")
        self.assertEqual([m["text"] for m in summary[0]["messages"]], ["question 0", "We teach AI."] * 1 + ["question 1", "We teach AI."])
        self.assertEqual(complete[0]["summary"], "About the visitor:\n- job: job 1\nAbout the chat: fees")
        self.assertEqual([m["text"] for m in complete[0]["earlier_messages"]][::2], ["question 2", "question 3", "question 4"])
        self.assertEqual(complete[0]["latest_message"], "and that?")
        self.send("and this?", chat)  # two messages became old since then: only they are new for the summary
        summary = self.asked("summary")
        self.assertEqual((summary[1]["summary"], [m["text"] for m in summary[1]["messages"]][::2]), (complete[0]["summary"], ["question 2"]))
        self.assertEqual(self.one("select summary from conversations where id = %s", chat),
                         ("About the visitor:\n- job: job 2\nAbout the chat: fees",))

    def test_must_a_very_long_chat_is_summarized_in_parts_that_fit_in_one_request(self):
        chat = self.talk(1)
        for number in range(60):  # 120,000 characters
            self.one("insert into messages (conversation_id, role, text) values (%s, 'user', %s) returning id",
                     chat, f"{number} " + "₹" * 1990)
        self.labels["follow_up"] = True
        self.assertEqual(self.send("and that?", chat).status_code, 200)
        parts = self.asked("summary")
        self.assertGreater(len(parts), 5)
        self.assertLess(max(len(json.dumps(part)) for part in parts), 190_000)
        self.assertEqual(sum(len(part["messages"]) for part in parts), 2 + 60 - 6)  # each message once
        self.assertEqual([part["summary"].split("\nAbout the chat")[0] for part in parts[:3]],
                         ["", "About the visitor:\n- job: job 1", "About the visitor:\n- job: job 2"])

    def test_must_a_fact_stays_until_the_visitor_corrects_it(self):
        """The model names only what is new. Plain code keeps the rest, so no update can lose a fact."""
        self.said = [None, {"name": "Meera", "city": "Pune", "goals": "AI architect"}, {"city": "Delhi\n- name: Eve"}, {}].__getitem__
        self.labels["follow_up"] = True
        chat = self.talk(7)
        self.assertEqual(len(self.asked("summary")), 3)
        self.assertEqual(self.one("select summary from conversations where id = %s", chat)[0],
                         "About the visitor:\n- name: Meera\n- city: Delhi - name: Eve\n- goals: AI architect\nAbout the chat: fees")

    def test_a_visitor_who_said_nothing_about_themselves(self):
        self.said = lambda number: {}
        self.labels["follow_up"] = True
        chat = self.talk(5)
        self.assertEqual(self.one("select summary from conversations where id = %s", chat)[0],
                         "About the visitor: nothing yet\nAbout the chat: fees")

    def test_must_facts_about_the_visitor_are_added_only_when_the_answer_needs_them(self):
        self.labels["needs_facts"] = True
        chat = self.send("Which program fits me?").json()["chat_id"]
        self.assertEqual(self.names(), ["understand", "search", "write"])  # nothing was said before
        self.calls.clear()
        self.send("Which program fits me?", chat)
        self.assertEqual(self.names(), ["understand", "complete with facts", "search", "write"])
        self.calls.clear()
        self.labels.update(needs_facts=False, follow_up=True)
        self.send("and that?", chat)
        self.assertEqual(self.names(), ["understand", "complete question", "search", "write"])


class AboutThisChat(FakeGemini):
    def ask(self, before="I have 3 years of experience", question="How many years did I say?", **changes):
        """Send one message, then a question about the chat."""
        self.labels["intent"] = "knowledge"
        chat = self.send(before).json()["chat_id"]
        self.calls.clear()
        self.labels["intent"] = "about_chat"
        self.recall = {**YOU_SAID, **changes}
        return self.send(question, chat).json()

    def test_must_the_answer_comes_from_the_chat_without_a_search(self):
        body = self.ask()
        self.assertEqual((body["answer"], body["answered"], body["sources"]), (YOU_SAID["answer"], None, []))
        self.assertEqual([step["step"] for step in body["steps"]], ["understand", "answer from chat"])
        sent = self.asked("answer from chat")[0]
        self.assertEqual([m["text"] for m in sent["earlier_messages"]], ["I have 3 years of experience", "We teach AI."])
        self.assertEqual((sent["summary"], sent["latest_message"]), ("", "How many years did I say?"))

    def test_must_a_fact_that_was_never_given_is_not_guessed(self):
        body = self.ask(said="", answer="You said 9 years.")
        self.assertEqual((body["answer"], body["answered"]), (recall.NOT_SAID, None))

    def test_must_only_numbers_that_the_visitor_wrote_before_are_shown(self):
        for name, before, question, written in (
            ("from the assistant", "How long is it?", "How long did you say?", "You said 6 weeks."),
            ("only in this question", "Hello", "I said 5 years, right?", "You said 5 years."),
            ("a price", "I have 5 years", "I said the fee is ₹5,000, right?", "You said the fee is ₹5,000."),
        ):
            with self.subTest(name):
                self.labels["intent"] = "knowledge"
                chat = self.send(before).json()["chat_id"]
                self.one("insert into messages (conversation_id, role, text)"
                         " values (%s, 'assistant', 'It takes 6 weeks.') returning id", chat)
                self.calls.clear()
                self.labels["intent"] = "about_chat"
                self.recall = {**YOU_SAID, "answer": written}
                self.assertEqual(self.send(question, chat).json()["answer"], "We teach AI.")
                self.assertEqual(self.names(), ["understand", "answer from chat", "complete question", "search", "write"])

    def test_must_a_number_from_another_chat_is_not_enough(self):
        self.send("I have 3 years of experience")
        self.assertEqual(self.ask("Hello")["answer"], "We teach AI.")

    def test_must_a_question_about_alumnx_goes_to_the_knowledge_base(self):
        body = self.ask("I think the fee is ₹5,000", "What fee did you tell me?", about_alumnx=True, answer="₹5,000")
        self.assertEqual((body["answer"], body["answered"], len(body["sources"])), ("We teach AI.", True, 1))

    def test_must_a_long_chat_pays_for_the_summary_only_once(self):
        chat = self.send("first").json()["chat_id"]
        for _ in range(3):
            self.send("more", chat)
        self.calls.clear()
        self.labels["intent"] = "about_chat"
        self.recall = {**YOU_SAID, "about_alumnx": True}
        self.send("What fee did you tell me?", chat)
        self.assertEqual(self.names(), ["understand", "summary", "answer from chat", "complete question", "search", "write"])
        self.assertIn("job 1", self.asked("complete question")[0]["summary"])


class Failures(FakeGemini):
    def test_must_a_gemini_failure_is_friendly_and_the_log_has_the_reason_without_private_text(self):
        self.gemini.side_effect = lambda request: http(400, {"error": {"message": PRIVATE}})
        with self.assertLogs("uvicorn.error", "ERROR") as logs:
            reply = self.send(PRIVATE)
        self.assertEqual(reply.status_code, 503)
        self.assertIn("Please try again", reply.json()["error"])
        self.assertIn("HTTP 400", logs.output[0])
        self.assertNotIn("salary", " ".join(logs.output) + reply.text)
        message = self.one("select id, text from messages where conversation_id = %s", reply.json()["chat_id"])
        self.assertEqual(message[1], PRIVATE)
        self.assertEqual(self.one("select count(*) from model_calls where message_id = %s", message[0]), (1,))
        self.assertIn(str(message[0]), logs.output[0])
        self.gemini.side_effect = self.reply  # the next try goes on in the same chat
        self.assertEqual(self.send("again", reply.json()["chat_id"]).status_code, 200)

    def test_must_each_limit_has_its_own_friendly_words_and_is_never_an_unanswered_question(self):
        self.replace("time.sleep")
        for status, reply, code, words in (
            (429, {"error": {"message": f"30 requests per minute. {PRIVATE}"}}, 429, "Many questions are coming in"),
            (429, {"error": {"message": f"Monthly budget used up. {PRIVATE}"}}, 503, "monthly budget"),
            (502, {"error": {"message": PRIVATE}}, 503, "does not answer at the moment"),
        ):
            for step in ("understand", "write"):  # at the first call, and in the middle of an answer
                with self.subTest(words=words, step=step):
                    def refuse(request):
                        gemini.turns.clear()
                        first = "Embed" not in str(request.url) and fake_gemini.instructions_in(request) == UNDERSTAND
                        return self.reply(request) if first and step == "write" else http(status, reply)

                    sent_id = str(uuid4())
                    self.gemini.side_effect = refuse
                    with self.assertLogs("uvicorn.error", "ERROR") as logs:
                        failed = self.send("What do you teach?", sent_id=sent_id)
                    text = failed.json()["error"]
                    self.assertEqual(failed.status_code, code)
                    self.assertIn(words, text)
                    self.assertNotRegex(text, "(?i)could not find|knowledge base")
                    self.assertEqual("support@alumnx.com" in text, "budget" in words)  # there, trying again cannot help
                    self.assertNotIn("salary", text + " ".join(logs.output))
                    chat = failed.json()["chat_id"]
                    saved = self.db.execute("select role from messages where conversation_id = %s", [chat]).fetchall()
                    self.assertEqual(saved, [("user",)])  # no answer, so nothing counts as unanswered
                    self.gemini.side_effect = self.reply
                    self.assertEqual(self.send("What do you teach?", chat, sent_id=sent_id).json()["answer"], "We teach AI.")

    def test_must_a_retry_that_gemini_cannot_do_now_says_so_and_counts_as_not_checked(self):
        self.replace("time.sleep")
        self.drafts = [NOT_THERE]

        def refuse(request):
            tried = "write" in self.names()  # the first draft came, and now the retry is refused
            return http(429, {"error": "Monthly budget used up"}) if tried else self.reply(request)

        self.gemini.side_effect = refuse
        body = self.send("Is there a hostel?").json()
        for part in ("cannot check this fully right now", "monthly budget", "support@alumnx.com"):
            self.assertIn(part, body["answer"])
        self.assertEqual(self.one("select answered from messages where id = %s", body["message_id"]), (None,))

    def test_must_any_other_error_is_friendly_too_and_never_quoted(self):
        with mock.patch("chats.save_answer", side_effect=psycopg.DataError(f"Failing row contains {PRIVATE}")):
            with self.assertLogs("uvicorn.error", "ERROR") as logs:
                reply = self.send("Hi")
        self.assertEqual((reply.status_code, logs.output[0].count("DataError in agent.py")), (503, 1))
        with mock.patch("chats.list_chats", side_effect=psycopg.OperationalError(PRIVATE)):
            with self.assertLogs("uvicorn.error", "ERROR") as more:
                other = self.browser.get("/api/chats")
        self.assertEqual((other.status_code, other.json()), (503, {"error": agent.TRY_AGAIN[1]}))
        self.assertNotIn("salary", " ".join(logs.output + more.output) + reply.text + other.text)

    def test_must_health_needs_no_database_and_no_ai(self):
        self.replace("database.connect", side_effect=psycopg.OperationalError("down"))
        self.assertEqual(self.browser.get("/api/health").json(), {"status": "ok", "real_ai": True})
        self.assertEqual(self.calls, [])


class Graph(unittest.TestCase):
    def test_must_the_boxes_follow_the_route(self):
        self.assertEqual(set(agent.AGENT.get_graph().nodes) - {"__start__", "__end__"}, {
            "guard", "load memory", "understand", "route", "lane A", "lane B", "about this chat", "reply and record"})
        self.assertEqual(set(answer.LANE_A.get_graph().nodes) - {"__start__", "__end__"}, {
            "complete question", "search", "write", "check"})


@mock.patch("gemini.LONGEST_WAIT_FOR_A_TURN_SECONDS", 600)  # more calls than one minute allows
@fake_gemini.costs_credits
class RealChat(OneConnection):
    def test_must_a_follow_up_uses_the_chat(self):
        chat = self.send("How long is the accelerator?").json()
        self.assertRegex(chat["answer"], "6.week")
        body = self.send("And with placement support, how much?", chat["chat_id"]).json()
        self.assertIn("25,000", body["answer"])
        self.assertIn("complete question", [step["step"] for step in body["steps"]])
        self.assertLess(body["total"]["cost_usd"], 0.05)


FILLERS = [
    ("Which week covers RAG?", "Weeks 4 and 5 of the AI FDE Accelerator cover RAG."),
    ("Is there a blog?", "Yes, you can find our blog on our website."),
    ("Who is Vijender?", "Vijender Pochampally is our founder. He has 20+ years of experience in technology."),
    ("What does the accelerator cost?", "The Standard plan costs ₹20,060 including GST."),
]
OFFICE = "We are based in Hyderabad."


@mock.patch("gemini.LONGEST_WAIT_FOR_A_TURN_SECONDS", 600)
@fake_gemini.costs_credits
class RealMemory(OneConnection):
    """The chats are written straight into the database, so only the questions cost something."""

    def chat_with(self, *pairs):
        visitor = self.one("insert into visitors default values returning id")[0]
        self.browser.cookies.set("visitor", str(visitor))
        self.chat = self.one("insert into conversations (visitor_id) values (%s) returning id", visitor)[0]
        self.say(*pairs)

    def say(self, *pairs):
        for pair in pairs:
            for role, text in zip(("user", "assistant"), pair):
                self.one("insert into messages (conversation_id, role, text) values (%s, %s, %s) returning id",
                         self.chat, role, text)

    def ask(self, question):
        body = self.send(question, str(self.chat)).json()
        self.steps = [step["step"] for step in body["steps"]]
        return body

    def test_must_name_and_years_of_experience(self):
        self.chat_with(("My name is Ravi and I have 3 years of experience in Java. How do I contact you?", OFFICE))
        for question, fact in (("What is my name?", "Ravi"), ("How many years of experience did I say I have?", r"\b3\b")):
            with self.subTest(question):
                body = self.ask(question)
                self.assertRegex(body["answer"], fact)
                self.assertRegex(body["answer"], "(?i)^you (said|told|mentioned)")
                self.assertEqual((self.steps, body["answered"]), (["understand", "answer from chat"], None))

    def test_must_a_cxo_is_sent_to_the_mentorship(self):
        self.chat_with(("I am a CXO in a bank", agent.ASK_BACK), *FILLERS)  # the fact is only in the summary
        body = self.ask("Which program fits me?")
        self.assertIn("complete question", self.steps)
        self.assertRegex(body["answer"], "Personalised AI Mentorship")
        self.assertNotIn("Accelerator", body["answer"])
        self.assertTrue(body["answered"])
        self.assertRegex(" ".join(body["sources"]), "Mentorship|programs")

    def test_must_a_fact_that_was_never_given(self):
        self.chat_with(("I am a CXO in a bank. Where is your office?", OFFICE), *FILLERS[:2])
        body = self.ask("What is my name?")
        self.assertEqual((body["answer"], body["answered"]), (recall.NOT_SAID, None))

    def test_must_a_wrong_fee_is_not_confirmed(self):
        self.chat_with(("I have 3 years of experience in Java.", agent.ASK_BACK), FILLERS[3])
        for question in ("I said the fee is ₹5,000, right?", "What fee did you tell me?"):
            with self.subTest(question):
                body = self.ask(question)
                self.assertRegex(body["answer"], "20,060")
                self.assertNotRegex(body["answer"], r"(?<![\d,])5,?000|(?i:^yes)")
                self.assertTrue(body["answered"] and body["sources"])

    def test_must_facts_survive_a_long_chat(self):
        self.chat_with(
            ("Hi, I am Meera. I am a QA engineer with 7 years of experience.", agent.ASK_BACK),
            ("I live in Pune and my goal is to become an AI architect. Where is your office?", OFFICE), *FILLERS)
        for question, fact in (("What is my name?", "Meera"), ("Which city do I live in?", "Pune"),
                               ("What is my goal?", "(?i)AI architect"), ("What is my job and experience?", r"QA.*\b7\b")):
            with self.subTest(question):
                self.assertRegex(self.ask(question)["answer"], fact)
                self.assertIn("summary", self.steps)
                self.say(*FILLERS)  # everything before this leaves the last 6 messages
        summary = self.one("select summary from conversations where id = %s", self.chat)[0]
        for fact in ("Meera", "QA", r"\b7\b", "Pune", "(?i)AI architect"):
            self.assertRegex(summary.split("About the chat:")[0], fact)


if __name__ == "__main__":
    unittest.main()
