"""Step 17 checks: nobody uses Gemini credits by accident.

No test here calls the real AI: the network is replaced, so a call that gets through only reaches a made-up reply.
"""

import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import check_setup  # noqa: E402
import fake_gemini  # noqa: E402
import gemini  # noqa: E402
import load_knowledge  # noqa: E402
import test_step_08  # noqa: E402
from fake_gemini import embedded, http, written  # noqa: E402

REAL = "https://a-real-server.example"  # not made up for our code, but it does not exist
USED_UP = {"error": {"code": 429, "message": "Monthly budget used up"}}
FREE = {"RealDocument", "RealPortal", "RealData"}  # the Google document, the jobs portal and our database cost nothing


class Permission(unittest.TestCase):
    def setUp(self):
        self.rows = []
        self.network = fake_gemini.start(self, lambda request: http(body=embedded() if "mbed" in str(request.url) else written("Hi")))
        rows = mock.patch("database.save_model_call", side_effect=self.rows.append)
        rows.start()
        self.addCleanup(rows.stop)

    def settings(self, server=REAL, **more):
        return mock.patch.dict(os.environ, {"RENDER": "", "ALLOW_REAL_AI": "", gemini.SERVER: server, **more})

    def test_must_a_local_run_is_refused_before_anything_is_sent_or_saved(self):
        for value in ("", "false", "1", "yes", "true1"):
            for call in (lambda: gemini.generate("write", "Answer.", "Hi"), lambda: gemini.embed("search", "Hi")):
                with self.subTest(value), self.settings(ALLOW_REAL_AI=value), self.assertRaises(gemini.NotAllowed):
                    call()
        self.network.assert_not_called()
        self.assertEqual(self.rows, [])

    def test_must_the_owner_and_render_can_call(self):
        for name in ("ALLOW_REAL_AI", "RENDER"):
            with self.subTest(name), self.settings(**{name: "true"}):
                self.assertEqual(gemini.generate("write", "Answer.", "Hi"), "Hi")
                self.assertEqual(len(gemini.embed("search", "Hi")), 768)
        self.assertEqual(len(self.rows), 4)

    def test_must_only_a_made_up_server_needs_no_permission(self):
        for server, allowed in (
            ("https://gemini.invalid", True), (REAL, False), ("https://gemini.invalid.example", False),
            ("https://gemini.invalid@a-real-server.example", False), ("http://127.0.0.1:8030", False), ("", False),
        ):
            with self.subTest(server), self.settings(server):
                self.assertEqual(gemini.may_call(), allowed)

    def test_must_the_settings_of_this_computer_refuse_too(self):
        """The real settings of backend/.env, in a new process, but without the permission."""
        code = "import sys; sys.path.insert(0, 'backend'); import gemini; print(gemini.may_call())"
        ran = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env={**without(fake_gemini.SETTINGS), "ALLOW_REAL_AI": ""},
                             capture_output=True, text=True)
        self.assertEqual(ran.stdout.strip(), "False")

    def test_must_the_commands_of_the_setup_are_free(self):
        with self.settings(), mock.patch.dict(os.environ):
            ok, text = check_setup.check_gemini("made-up", REAL)
            self.assertTrue(ok)
            self.assertIn("not tested", text)
            with mock.patch("load_knowledge.is_loaded", return_value=False), self.assertRaises(gemini.NotAllowed):
                load_knowledge.load("# One\n\nA new document.\n\n# Two\n\nWith two sections.\n")
        self.network.assert_not_called()


class RealTests(unittest.TestCase):
    def test_must_every_test_that_asks_the_real_ai_waits_for_the_permission(self):
        marked = {"test_must_rejected_key_fails_and_is_not_shown", "test_must_real_questions_find_the_right_section",
                  "test_must_a_real_question_is_answered_saved_and_open_only_for_its_visitor"}
        code = (
            "import sys, unittest; sys.path[:0] = ['tests', 'backend']\n"
            "def each(suite):\n"
            "    for one in suite:\n"
            "        if isinstance(one, unittest.TestSuite): yield from each(one)\n"
            "        else: yield one\n"
            "for one in each(unittest.defaultTestLoader.discover('tests')):\n"
            "    name = one.id().split('.')[-1]\n"
            "    skipped = any(getattr(part, '__unittest_skip__', False) for part in (type(one), getattr(one, name, None)))\n"
            "    print(type(one).__name__, name, skipped)\n"
        )
        ran = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env={**os.environ, "ALLOW_REAL_AI": ""},
                             capture_output=True, text=True)
        tests = [line.split() for line in ran.stdout.splitlines()]
        self.assertGreater(len(tests), 300, ran.stderr)
        real = [(kind, name, skipped) for kind, name, skipped in tests
                if kind.startswith("Real") and kind not in FREE | {"RealTests"} or name in marked]
        self.assertGreater(len(real), 15)
        for kind, name, skipped in real:
            with self.subTest(kind, name=name):
                self.assertEqual(skipped, "True")


class ForTheVisitor(test_step_08.FakeGemini):
    """The real database and the real agent. Every row is undone."""

    def test_must_a_used_up_budget_gives_a_friendly_message_with_the_contact(self):
        self.gemini.side_effect = lambda request: http(429, USED_UP)
        with self.assertLogs("uvicorn.error", "ERROR"):
            reply = self.send("What does the course cost?")
        self.assertEqual(reply.status_code, 503)
        for part in ("monthly budget", "1st", "support@alumnx.com", "+91 99490 14298"):
            self.assertIn(part, reply.json()["error"])

    def test_must_a_local_page_says_why_there_is_no_answer(self):
        sent = self.gemini.call_count
        with mock.patch.dict(os.environ, {"RENDER": "", "ALLOW_REAL_AI": "", gemini.SERVER: REAL}):
            with self.assertLogs("uvicorn.error", "ERROR"):
                reply = self.send("What does the course cost?")
        self.assertEqual((reply.status_code, reply.json()["error"]), (503, gemini.NotAllowed.for_visitor))
        self.assertEqual(self.gemini.call_count, sent)


def without(names):
    return {name: value for name, value in os.environ.items() if name not in names}


if __name__ == "__main__":
    unittest.main()
