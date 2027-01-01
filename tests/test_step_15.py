"""Step 15 checks: the dashboard and its login. Free: no test calls Gemini.

The numbers are counted by the real database, but in temporary tables that hide the real ones. So every test starts with an
empty database, knows every row in it, and cannot touch the data of a visitor.
"""

import json
import os
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from uuid import uuid4

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import dashboard  # noqa: E402
import login  # noqa: E402
import main  # noqa: E402
import settings  # noqa: E402
import test_step_08  # noqa: E402

PASSWORD = "a made-up password"
HOME = "/api/dashboard"
TABLES = ("visitors", "conversations", "messages", "model_calls", "feedback", "job_matches")


class WithPassword(unittest.TestCase):
    environment = {"DASHBOARD_PASSWORD": PASSWORD, "PAGE_SECRET": "", "APP_ENV": "development"}

    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(os.environ, self.environment)
        patch.start()
        self.addCleanup(patch.stop)
        login.tries.clear()
        self.addCleanup(login.tries.clear)
        self.browser = TestClient(main.app)

    def log_in(self, password=PASSWORD, browser=None, **headers):
        return (browser or self.browser).post(f"{HOME}/login", json={"password": password}, headers=headers)


class Login(WithPassword):
    def setUp(self):
        super().setUp()
        used = mock.patch("database.connect", side_effect=AssertionError("The database was used"))
        used.start()
        self.addCleanup(used.stop)
        numbers = mock.patch("dashboard.overview", return_value={"numbers": "secret"})
        numbers.start()
        self.addCleanup(numbers.stop)

    def is_in(self, cookie=None):
        browser = TestClient(main.app, cookies={main.TEAM_COOKIE: cookie}) if cookie is not None else self.browser
        reply = browser.get(HOME)
        if reply.status_code != 200:
            self.assertEqual((reply.status_code, reply.json()), (401, {"error": "Please log in."}))
        return reply.status_code == 200

    def cookie(self):
        self.assertEqual(self.log_in().status_code, 200)
        return self.browser.cookies[main.TEAM_COOKIE]

    def test_must_without_a_login_nothing_is_sent(self):
        for cookies in ({}, {"visitor": str(uuid4())}, {main.TEAM_COOKIE: ""}, {main.TEAM_COOKIE: PASSWORD}):
            for path in (HOME, f"{HOME}/chats/{uuid4()}"):
                with self.subTest(cookies=cookies, path=path):
                    reply = TestClient(main.app, cookies=cookies).get(path)
                    self.assertEqual((reply.status_code, reply.json()), (401, {"error": "Please log in."}))

    def test_must_the_right_password_gives_a_signed_cookie_that_no_script_can_read(self):
        self.assertFalse(self.is_in())
        reply = self.log_in(f" {PASSWORD}\n")  # copied with a space or a line end
        self.assertEqual((reply.status_code, reply.json()), (200, {"status": "ok"}))
        header = reply.headers["set-cookie"].lower()
        for word in ("httponly", "samesite=strict", f"path={HOME}", f"max-age={settings.LOGIN_SECONDS}"):
            self.assertIn(word, header)
        self.assertNotIn("secure", header)  # your own computer has no https
        self.assertNotIn(PASSWORD, header)
        self.assertTrue(self.is_in())
        with mock.patch.dict(os.environ, {"APP_ENV": "production"}):
            self.assertIn("secure", self.log_in().headers["set-cookie"].lower())

    def test_must_nobody_can_make_up_change_or_keep_a_cookie(self):
        good = self.cookie()
        until, signature = good.split(".")
        self.assertTrue(self.is_in(good))
        changed = ("", ".", until, f"{int(until) + 1}.{signature}", f"{until}.{signature[:-1]}", f"{until}.{'0' * 64}",
                   f"{until}.", f"-1.{signature}", f"9999999999.{signature}", f"{'9' * 5000}.{signature}", "x.y", good + "x")
        for cookie in changed:
            with self.subTest(cookie[:40]):
                self.assertFalse(self.is_in(cookie))
        with mock.patch("time.time", return_value=time.time() + settings.LOGIN_SECONDS + 1):
            self.assertFalse(self.is_in(good))
        for name in ("DASHBOARD_PASSWORD", "PAGE_SECRET"):  # a new password ends every login
            with self.subTest(name), mock.patch.dict(os.environ, {name: "another one"}):
                browser = TestClient(main.app, cookies={main.TEAM_COOKIE: good}, headers={"x-page-secret": os.environ["PAGE_SECRET"]})
                self.assertEqual(browser.get(HOME).status_code, 401)

    def test_must_after_five_wrong_tries_also_the_right_password_has_to_wait(self):
        for _ in range(settings.TRIES_PER_ADDRESS):
            reply = self.log_in("a guess")
            self.assertEqual((reply.status_code, reply.json()), (401, {"error": "This password is wrong."}))
            self.assertNotIn("set-cookie", reply.headers)
        reply = self.log_in()
        self.assertEqual((reply.status_code, reply.json()), (429, {"error": login.TOO_MANY[1]}))
        self.assertNotIn("set-cookie", reply.headers)
        with mock.patch("time.monotonic", return_value=time.monotonic() + settings.LOGIN_WINDOW_SECONDS + 1):
            self.assertEqual(self.log_in().status_code, 200)

    def test_must_many_tries_at_the_same_moment_do_not_slip_through(self):
        with ThreadPoolExecutor(20) as pool:
            replies = list(pool.map(lambda _: self.log_in("a guess", TestClient(main.app)).status_code, range(40)))
        self.assertEqual((replies.count(401), replies.count(429)), (settings.TRIES_PER_ADDRESS, 40 - settings.TRIES_PER_ADDRESS))

    def test_must_every_address_has_its_own_limit_and_all_together_have_one_too(self):
        with mock.patch.dict(os.environ, {"APP_ENV": "production"}):
            for _ in range(settings.TRIES_PER_ADDRESS):
                self.log_in("a guess", **{"x-forwarded-for": "1.1.1.1"})
            self.assertEqual(self.log_in(**{"x-forwarded-for": "1.1.1.1"}).status_code, 429)
            self.assertEqual(self.log_in(**{"x-forwarded-for": "2.2.2.2"}).status_code, 200)
            codes = [self.log_in("a guess", **{"x-forwarded-for": f"3.3.3.{number}"}).status_code for number in range(40)]
            self.assertEqual(codes.count(401), settings.TRIES_FROM_ALL - settings.TRIES_PER_ADDRESS)
            self.assertEqual(self.log_in(**{"x-forwarded-for": "4.4.4.4"}).status_code, 429)
        self.assertTrue(self.is_in(login.signed(int(time.time()) + 60)))  # whoever is in stays in

    def test_a_right_password_does_not_count_as_a_try(self):
        for _ in range(settings.TRIES_PER_ADDRESS * 2):
            self.assertEqual(self.log_in().status_code, 200)

    def test_must_without_a_password_in_the_settings_nobody_gets_in(self):
        for empty in ("", "  "):
            with self.subTest(repr(empty)), mock.patch.dict(os.environ, {"DASHBOARD_PASSWORD": empty}):
                for typed in ("", " ", "a guess"):
                    self.assertEqual(self.log_in(typed).status_code, 503)
                self.assertFalse(self.is_in(login.signed(int(time.time()) + 60)))

    def test_log_out_ends_the_login(self):
        self.cookie()
        reply = self.browser.post(f"{HOME}/logout")
        self.assertEqual((reply.status_code, reply.json()), (200, {"status": "ok"}))
        self.assertFalse(self.is_in())

    def test_must_online_only_our_page_reaches_the_login(self):
        with mock.patch.dict(os.environ, {"PAGE_SECRET": "made-up"}):
            self.assertEqual(self.log_in().status_code, 403)
            self.assertEqual(self.log_in(**{"x-page-secret": "made-up"}).status_code, 200)

    def test_must_neither_the_password_nor_the_cookie_gets_into_a_log(self):
        with self.assertNoLogs(level="WARNING"):
            self.log_in("a guess")
            self.cookie()


class OnlyOurRows(WithPassword, test_step_08.OneConnection):
    """The real database with empty tables. PostgreSQL looks at a temporary table first."""

    def setUp(self):
        super().setUp()
        self.db.execute(";".join(f"create temporary table {table} (like public.{table} including all)" for table in TABLES))
        self.log_in()
        self.visitor = self.one("insert into visitors default values returning id")[0]

    def overview(self):
        reply = self.browser.get(HOME)
        self.assertEqual(reply.status_code, 200)
        return reply.json()

    def chat(self, title="A chat"):
        return self.one("insert into conversations (visitor_id, title) values (%s, %s) returning id", self.visitor, title)[0]

    def ask(self, chat, text="What does it cost?", topic="fees", answered=True, human=None, ai=None, cost=0):
        """A question with its answer, its ratings and one AI call. No topic: a question that got no answer."""
        question = self.one("insert into messages (conversation_id, role, text) values (%s, 'user', %s) returning id", chat, text)[0]
        self.call("write", cost, conversation_id=chat, message_id=question)
        if topic is None:
            return question
        answer = self.one(
            "insert into messages (conversation_id, role, text, topic, answered, answer_to)"
            " values (%s, 'assistant', 'An answer', %s, %s, %s) returning id", chat, topic, answered, question)[0]
        for source, rating, confidence in (("human", human, None), ("ai", ai, 0.9)):
            if rating:
                self.db.execute("insert into feedback (message_id, source, rating, confidence) values (%s, %s, %s, %s)",
                                [answer, source, rating, confidence])
        return answer

    def call(self, step, cost, tokens=(100, 10), at="now", **belongs_to):
        row = {"conversation_id": None, "message_id": None, "visitor_id": None, **belongs_to}
        self.db.execute(
            "insert into model_calls (conversation_id, message_id, visitor_id, step, model, input_tokens, output_tokens, cost_usd,"
            " ms, created_at) values (%(conversation_id)s, %(message_id)s, %(visitor_id)s, %(step)s, 'a model', %(read)s,"
            " %(written)s, %(cost)s, 5, %(at)s)", {**row, "step": step, "cost": cost, "read": tokens[0], "written": tokens[1], "at": at})


class Numbers(OnlyOurRows):
    def test_must_the_four_numbers(self):
        first, second = self.chat(), self.chat()
        self.ask(first, cost=0.004)
        self.ask(first, answered=False, cost=0.002)
        self.ask(first, "Hello", "other", None)  # no question about Alumnx, or we could not check
        self.ask(second, cost=0.001)
        self.ask(second, topic=None, cost=0.0005)  # the answer failed
        self.call("load knowledge", 5)  # it belongs to nobody
        self.assertEqual(self.overview()["numbers"], {
            "chats": 2, "questions": 5, "without_reply": 1, "about_alumnx": 3, "answered": 2, "cost_usd": 0.0075,
            "other_cost_usd": 5, "total_cost_usd": 5.0075, "cost_per_question": 0.0015,
        })

    def test_must_unanswered_questions_by_topic_and_the_same_question_once(self):
        first, second = self.chat(), self.chat()
        self.ask(first, "Do you have a hostel?", "other", False)
        self.ask(first, "Is there a job guarantee?", "placement", False)
        self.ask(first, "Which companies hired?", "placement", False)
        self.ask(second, "  is there a JOB  guarantee ", "placement", False)
        self.ask(second, "An answered one", "placement", True)
        self.ask(second, "One that we could not check", "placement", None)
        self.ask(second, "One without a reply", None)
        found = self.overview()["unanswered"]
        self.assertEqual([(topic["topic"], topic["times"]) for topic in found], [("placement", 3), ("other", 1)])
        self.assertEqual([(one["text"].strip(), one["times"], one["chat_id"]) for one in found[0]["questions"]],
                         [("is there a JOB  guarantee", 2, str(second)), ("Which companies hired?", 1, str(first))])

    def test_must_topics_are_sorted_and_other_stands_last(self):
        chat = self.chat()
        for topic in ("other", "fees", "other", "dates", "fees", "other", "careers"):
            self.ask(chat, topic=topic)
        self.ask(chat, topic=None)
        self.assertEqual(self.overview()["topics"], [
            {"topic": "fees", "questions": 2}, {"topic": "careers", "questions": 1}, {"topic": "dates", "questions": 1},
            {"topic": "other", "questions": 3},
        ])

    def test_must_human_and_ai_are_never_mixed_and_agree_only_where_both_exist(self):
        chat = self.chat()
        for human, ai in (("happy", "happy"), ("happy", "neutral"), ("not_happy", "not_happy"), (None, "happy"), (None, "neutral"),
                          ("neutral", None)):
            self.ask(chat, human=human, ai=ai)
        self.assertEqual(self.overview()["sentiment"], {
            "human": {"happy": 2, "neutral": 1, "not_happy": 1}, "ai": {"happy": 2, "neutral": 2, "not_happy": 1},
            "both": 3, "same": 2,
        })

    def test_must_tokens_and_cost_per_step(self):
        chat = self.chat()
        self.call("write", 0.002, (500, 40), conversation_id=chat)
        self.call("write", 0.003, (600, 60), conversation_id=chat)
        self.call("understand", 0.001, (300, 20), conversation_id=chat)
        self.call("profile", 0.004, (900, 90), visitor_id=self.visitor)  # a resume that still waits for its chat
        self.call("key check", 9, (9999, 9999))
        self.assertEqual(self.overview()["steps"], [
            {"step": "write", "calls": 2, "input_tokens": 1100, "output_tokens": 100, "cost_usd": 0.005},
            {"step": "profile", "calls": 1, "input_tokens": 900, "output_tokens": 90, "cost_usd": 0.004},
            {"step": "understand", "calls": 1, "input_tokens": 300, "output_tokens": 20, "cost_usd": 0.001},
        ])

    def test_must_a_day_is_a_day_in_india_and_an_empty_day_is_shown(self):
        chat = self.chat()
        india = timezone(timedelta(hours=5, minutes=30))
        midnight = datetime.now(india).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=2)
        self.call("write", 0.001, at=midnight - timedelta(minutes=1), conversation_id=chat)
        self.call("write", 0.002, at=midnight + timedelta(minutes=1), conversation_id=chat)
        self.call("key check", 9, at=midnight + timedelta(days=1))  # not for a visitor, so this day stays empty
        days = self.overview()["days"]
        expected = [str((midnight + timedelta(days=number)).date()) for number in (-1, 0, 1, 2)]
        self.assertEqual([day["day"] for day in days], expected)
        self.assertEqual([day["cost_usd"] for day in days], [0.001, 0.002, 0, 0])
        self.assertEqual(days[2], {"day": expected[2], "calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0})

    def test_only_the_last_30_days(self):
        chat = self.chat()
        for days_ago in (100, 29, 0):
            self.call("write", 1, at=datetime.now(timezone.utc) - timedelta(days=days_ago), conversation_id=chat)
        days = self.overview()["days"]
        self.assertEqual((len(days), days[0]["cost_usd"], days[-1]["cost_usd"]), (30, 1, 1))

    def test_must_each_chat_with_topic_both_sentiments_and_cost(self):
        old, new, silent = self.chat("Old"), self.chat("New"), self.chat("Silent")
        for chat, hours in ((old, 2), (new, 1), (silent, 3)):
            self.db.execute("update conversations set last_message_at = now() - %s * interval '1 hour' where id = %s", [hours, chat])
        self.ask(old, topic="other", ai="neutral")
        self.ask(old, topic="other", ai="neutral")
        self.ask(old, topic="fees", human="happy", ai="not_happy", cost=0.002)
        self.ask(old, topic="other", ai="happy", cost=0.003)
        self.ask(new, topic="other", human="neutral")
        self.ask(silent, topic=None)
        rows = self.overview()["chats"]
        self.assertEqual([(row["title"], row["topic"], row["human"], row["ai"], row["cost_usd"], row["questions"]) for row in rows], [
            ("New", "other", "neutral", None, 0, 1), ("Old", "fees", "happy", "happy", 0.005, 4), ("Silent", None, None, None, 0, 1),
        ])

    def test_must_a_chat_of_our_own_tests_changes_nothing_but_our_own_cost(self):
        for with_test_chat in (False, True):
            if with_test_chat:
                before = self.overview()
                chat = self.chat("The 40 questions")
                self.db.execute("update conversations set is_test = true where id = %s", [chat])
                self.ask(chat, "Is there a hostel?", "placement", False, human="happy", ai="not_happy", cost=0.5)
                self.ask(chat, topic=None)
                self.call("profile", 0.25, conversation_id=chat, visitor_id=self.visitor)
            else:
                self.ask(self.chat("A visitor"), human="happy", ai="happy", cost=0.001)
        after = self.overview()
        self.assertEqual((after["numbers"].pop("other_cost_usd"), after["numbers"].pop("total_cost_usd")), (0.75, 0.751))
        self.assertEqual((before["numbers"].pop("other_cost_usd"), before["numbers"].pop("total_cost_usd")), (0, 0.001))
        self.assertEqual(after, before)
        self.assertEqual(self.browser.get(f"{HOME}/chats/{chat}").status_code, 200)  # but the team can still read it

    def test_only_the_newest_chats_are_listed_but_all_are_counted(self):
        self.db.execute("insert into conversations (visitor_id) select %s from generate_series(1, 105)", [self.visitor])
        found = self.overview()
        self.assertEqual((found["numbers"]["chats"], len(found["chats"])), (105, settings.CHATS_LISTED))

    def test_must_an_empty_database_gives_zeros_and_no_error(self):
        self.assertEqual(self.overview(), {
            "numbers": {"chats": 0, "questions": 0, "without_reply": 0, "about_alumnx": 0, "answered": 0, "cost_usd": 0,
                        "other_cost_usd": 0, "total_cost_usd": 0, "cost_per_question": None},
            "unanswered": [], "topics": [], "sentiment": {"human": None, "ai": None, "both": 0, "same": 0}, "steps": [], "days": [],
            "chats": [],
        })


class OneChat(OnlyOurRows):
    def test_must_the_team_can_open_any_chat_with_both_ratings(self):
        chat = self.chat("Fees")
        self.ask(chat, human="happy", ai="not_happy", cost=0.002)
        self.ask(chat, topic=None, cost=0.001)
        opened = self.browser.get(f"{HOME}/chats/{chat}").json()
        self.assertEqual((opened["title"], opened["total"]["cost_usd"]), ("Fees", 0.003))
        self.assertEqual([(one["role"], one["rating"], one["ai_rating"]) for one in opened["messages"]],
                         [("user", None, None), ("assistant", "happy", "not_happy"), ("user", None, None)])

    def test_must_the_login_opens_nothing_for_the_visitor_page_and_the_other_way_round(self):
        chat = self.chat()
        answer = self.ask(chat, ai="happy")
        self.assertEqual(self.browser.get(f"/api/chats/{chat}").status_code, 404)  # the team is not the visitor
        self.assertEqual(self.browser.put(f"/api/messages/{answer}/rating", json={"rating": "happy"}).status_code, 404)
        visitor = TestClient(main.app, cookies={"visitor": str(self.visitor)})
        self.assertNotIn("ai_rating", visitor.get(f"/api/chats/{chat}").text)
        self.assertEqual(visitor.get(f"{HOME}/chats/{chat}").status_code, 401)

    def test_a_chat_that_does_not_exist(self):
        self.assertEqual(self.browser.get(f"{HOME}/chats/{uuid4()}").status_code, 404)
        self.assertEqual(self.browser.get(f"{HOME}/chats/abc").status_code, 422)


class RealData(unittest.TestCase):
    """The real rows, only read. Every number is counted a second time, in another way."""

    @classmethod
    def setUpClass(cls):
        cls.found = dashboard.overview()
        with dashboard.database.connect() as connection:
            tests = {chat for chat, in connection.execute("select id from conversations where is_test")}  # our own test chats
            cls.messages = [row for chat, *row in connection.execute(
                "select conversation_id, role, answered, topic from messages") if chat not in tests]
            cls.calls = [(*row, chat not in tests and bool(chat or visitor)) for chat, visitor, *row in connection.execute(
                "select conversation_id, visitor_id, cost_usd, input_tokens, output_tokens from model_calls")]

    def test_must_the_numbers_are_those_of_the_database(self):
        numbers = self.found["numbers"]
        self.assertEqual(numbers["questions"], sum(role == "user" for role, _, _ in self.messages))
        self.assertEqual(numbers["answered"], sum(answered is True for _, answered, _ in self.messages))
        self.assertEqual(sum(topic["times"] for topic in self.found["unanswered"]), numbers["about_alumnx"] - numbers["answered"])
        self.assertEqual(sum(topic["questions"] for topic in self.found["topics"]), sum(topic is not None for *_, topic in self.messages))

    def test_must_no_cost_is_lost_or_counted_twice(self):
        numbers = self.found["numbers"]
        self.assertAlmostEqual(numbers["cost_usd"], float(sum(cost for cost, _, _, ours in self.calls if ours)), places=9)
        self.assertAlmostEqual(numbers["cost_usd"] + numbers["other_cost_usd"], float(sum(cost for cost, *_ in self.calls)), places=9)
        for name in ("steps", "days"):
            self.assertAlmostEqual(sum(row["cost_usd"] for row in self.found[name]), numbers["cost_usd"], places=9)
            for tokens, place in (("input_tokens", 1), ("output_tokens", 2)):
                self.assertEqual(sum(row[tokens] for row in self.found[name]), sum(call[place] for call in self.calls if call[3]))


    def test_must_the_total_equals_all_cost_rows_and_the_steps_add_up_to_it(self):
        """Check 3 of step 15. The steps are those of the chats. Our own tests are one more row beside them."""
        numbers = self.found["numbers"]
        self.assertAlmostEqual(numbers["total_cost_usd"], float(sum(cost for cost, *_ in self.calls)), places=9)
        rows = [step["cost_usd"] for step in self.found["steps"]] + [numbers["other_cost_usd"]]
        self.assertAlmostEqual(sum(rows), numbers["total_cost_usd"], places=9)


class Page(unittest.TestCase):
    def test_must_the_made_up_numbers_of_the_browser_tests_have_the_form_of_the_real_ones(self):
        script = "import('./web/tests/dashboard-data.mjs').then(({ OVERVIEWS }) => console.log(JSON.stringify(OVERVIEWS)))"
        made_up = json.loads(subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True, encoding="utf-8").stdout)
        real = dashboard.overview()
        for name, overview in made_up.items():
            with self.subTest(name):
                self.assertEqual(set(overview), set(real))
                self.assertEqual(set(overview["numbers"]), set(real["numbers"]))
                self.assertEqual(set(overview["sentiment"]), set(real["sentiment"]))
        for name in ("topics", "steps", "days", "chats"):
            with self.subTest(name):
                self.assertEqual(set(made_up["full"][name][0]), set(real[name][0]))


if __name__ == "__main__":
    unittest.main()
