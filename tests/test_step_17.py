"""Step 17 checks: nobody uses Gemini credits by accident, and the README and the video script are true.

No test here calls the real AI: the network is replaced, so a call that gets through only reaches a made-up reply.
"""

import json
import os
import re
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
import settings  # noqa: E402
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


class Readme(unittest.TestCase):
    """Every number must come from a saved result or from the code."""

    SECTIONS = ["The problem", "Try it", "How it works", "Decisions", "Test results", "Cost", "Secrets and resumes",
                "Known limits", "How to run it", "How I used AI tools"]

    def setUp(self):
        self.text = (ROOT / "README.md").read_text(encoding="utf-8")
        self.parts = dict(part.split("\n", 1) for part in self.text.split("\n## ")[1:])

    def test_must_all_sections_are_there_in_the_right_order(self):
        self.assertEqual(list(self.parts), self.SECTIONS)
        self.assertIn("](docs/0-complete-architecture.png)", self.parts["How it works"])
        for words in ("Question 18", "7 May 2027"):
            self.assertIn(words, self.parts["Known limits"])
        self.assertIn(settings.MODEL, self.parts["Known limits"])

    def test_must_the_results_and_the_cost_are_those_of_the_saved_runs(self):
        for name in ("first", "second", "third"):
            results = json.loads((ROOT / f"tests/results_40/{name}.json").read_text(encoding="utf-8"))["results"]
            passed = {kind: sum(one["passed"] for one in results if one["kind"] == kind) for kind in ("known", "follow-up", "unknown")}
            cost = sum(one["cost_usd"] for one in results) / len(results)
            row, = [line for line in self.parts["Test results"].splitlines() if f"results_40/{name}.json" in line]
            self.assertEqual([cell.strip() for cell in row.split("|")[2:7]], [
                f"{passed['known']} of 25", f"{passed['follow-up']} of 5", f"{passed['unknown']} of 10",
                f"**{sum(passed.values())} of 40**", f"{cost:.4f} USD",
            ])
        self.assertIn(f"**{cost:.4f} USD**", self.parts["Cost"])
        self.assertIn(f"{cost * 1000:.2f} USD", self.parts["Cost"])
        self.assertIn(f"{sum(one['retried'] for one in results)} second tries", self.parts["Cost"])
        self.assertIn(f"about {cost * 40:.2f} USD", self.parts["How to run it"])
        self.assertEqual([one["number"] for one in results if not one["passed"]], [18])

    def test_must_every_file_that_it_names_exists(self):
        script = (ROOT / "docs/video-script.md").read_text(encoding="utf-8")
        links = re.findall(r"\]\((?!http)([^)]+)\)", self.text)
        commands = re.findall(r"[\w.]+[\\/][\w.\\/-]+\.(?:py|mjs|txt|example)", self.parts["How to run it"])
        self.assertGreater(len(links) + len(commands), 12)
        for name in [*links, *commands, "docs/0-complete-architecture.png"]:
            with self.subTest(name):
                self.assertTrue((ROOT / name.replace("\\", "/")).exists())
        self.assertIn("made_up_fresher.docx", script)

    def test_must_the_script_is_short_enough_to_speak(self):
        rows = (ROOT / "docs/video-script.md").read_text(encoding="utf-8").splitlines()
        spoken = [row.split("|")[2] for row in rows if row.startswith("|")][2:]
        self.assertLessEqual(len(" ".join(spoken).split()), 340)


class NoSecrets(unittest.TestCase):
    """It compares with the real values of backend/.env, but never shows one."""

    SECRET = [gemini.KEY, "DATABASE_URL", "ALUMNX_MCP_URL", "DASHBOARD_PASSWORD", "PAGE_SECRET"]

    def test_must_no_secret_is_in_the_files_or_in_the_git_history(self):
        history = subprocess.run(["git", "log", "--all", "-p", "--text", "--no-color"], cwd=ROOT, capture_output=True).stdout
        tracked = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=ROOT, capture_output=True).stdout
        files = b"\n".join((ROOT / name.decode()).read_bytes() for name in tracked.split(b"\0") if name)
        self.assertGreater(len(history), 100_000)
        values = {name: os.environ.get(name, "").strip() for name in self.SECRET}
        password = re.match(r"\w+://[^:]+:([^@]+)@", values["DATABASE_URL"])
        values["the password of the database"] = password[1] if password else ""
        for number, part in enumerate(re.split(r"[/?=&]", values["ALUMNX_MCP_URL"])):
            if len(part) > 15 and "." not in part:  # a piece of the secret link, not the public address of the server
                values[f"part {number} of ALUMNX_MCP_URL"] = part
        for name, value in values.items():
            for place, text in (("files", files), ("history", history)):
                if value and value.encode() in text:
                    self.fail(f"{name} is in the {place}")

    def test_must_nothing_that_looks_like_a_secret(self):
        history = subprocess.run(["git", "log", "--all", "-p", "--text", "--no-color"], cwd=ROOT, capture_output=True).stdout
        for name, pattern in (("a Google key", rb"AIza[\w-]{30,}|\bAQ\.[\w-]{30,}"), ("a private key", rb"-----BEGIN [A-Z ]*PRIVATE KEY"),
                              ("a GitHub token", rb"gh[pousr]_\w{30,}"), ("an Alumnx key", rb"\bfde[-_](?=[\w-]*\d)[\w-]{24,}")):
            found = set(re.findall(pattern, history))
            with self.subTest(name):
                self.assertEqual(len(found), 0)
        names = subprocess.run(["git", "log", "--all", "--name-only", "--format="], cwd=ROOT, capture_output=True, text=True).stdout
        self.assertEqual({name for name in names.split() if re.search(r"(^|/)(\.env(?!\.example)|\.mcp\.json)", name)}, set())


def without(names):
    return {name: value for name, value in os.environ.items() if name not in names}


if __name__ == "__main__":
    unittest.main()
