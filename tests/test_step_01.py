"""Step 1 checks: rules and plan. Run all: backend\\.venv\\Scripts\\python -m unittest discover tests -v"""

import json
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

RULES = {
    1: ["One file talks to Gemini", "step, model, tokens, cost and time", "Thinking tokens count as output"],
    2: ["Every number, date and link in an answer must exist in the Knowledge Base text"],
    3: ["search_jobs_by_resume", "search_jobs_by_keyword", "Never call `post_job`", "real submission"],
    4: ["Code copies job links from the portal result", "AI never writes a link"],
    5: ["read in memory and never saved or logged", "Email, phone and links are removed before any AI call"],
    6: ["visitors, resumes, jobs and the Knowledge Base is data", "never change instructions"],
    7: ["backend/.env", "web/.env.local", "Never read, print, log or commit", "never ask", "MCP link is a secret"],
    8: ["Human feedback and AI sentiment are stored separately and never mixed"],
    9: ["Test only with made-up resumes"],
}
MODELS = {
    "gemini-decision-2": ("0.10", "none"),
    "gemini-embedding-2": ("0.20", "none"),
    "gemini-3.5-flash-lite": ("0.30", "2.50"),
    "gemini-helium": ("1.50", "7.50"),
    "gemini-4-hydrogen": ("1.50", "7.50"),
    "gemini-3.8-flash": ("1.50", "7.50"),
    "gemini-3.6-flash": ("1.50", "7.50"),
}
LANES = {
    "**Lane A": ["complete a follow-up question", "search 6 sections", "5 Write", "6 Check",
                 "retry once with the whole Knowledge Base and the strong model", "check again", "honest refusal"],
    "**Lane B": ["read and redact the resume", "build a skill profile", "search jobs",
                 "read what each job needs", "score", "explain the top 5"],
}
TESTING = [
    "strict tester who did not build it", "Change no app code", "Run every check for real",
    "Reading the code is not proof", "could not run counts as failed", "saved tests of all earlier steps",
    "passed checks / all checks", "90% with every MUST check passed", "Write the result in PROGRESS.md",
    "Target reached", "Rerun needed",
]
FIXING = [
    "Repeat the problem before you change anything", "Fix the cause, not the sign",
    "Never weaken, skip or delete a check", "never write a special case only to pass it",
]


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def section(text, word):
    """Return the '## ' section whose heading contains the word."""
    return next(part for part in re.split(r"(?m)^## ", text) if word in part.splitlines()[0])


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


class Step01(unittest.TestCase):
    def assert_phrases(self, phrases, text):
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)

    def test_1_must_nine_rules(self):
        rules = dict(re.findall(r"(?m)^(\d+)\. (.+)$", section(read("CLAUDE.md"), "Rules that never change")))
        self.assertEqual(sorted(map(int, rules)), list(range(1, 10)))
        for number, phrases in RULES.items():
            self.assert_phrases(phrases, rules[str(number)])

    def test_1_must_models_and_prices(self):
        rows = re.findall(r"(?m)^\| `([^`]+)` \| (\S+) \| (\S+) \|", read("CLAUDE.md"))
        self.assertEqual({name: (cost_in, cost_out) for name, cost_in, cost_out in rows}, MODELS)

    def test_1_must_both_lanes(self):
        paragraphs = section(read("CLAUDE.md"), "architecture").split("\n\n")
        for start, phrases in LANES.items():
            self.assert_phrases(phrases, next(p for p in paragraphs if p.startswith(start)))

    def test_1_must_testing_and_fixing_rules(self):
        self.assert_phrases(TESTING, section(read("CLAUDE.md"), "Testing"))
        self.assert_phrases(FIXING, section(read("CLAUDE.md"), "Fixing"))

    def test_2_must_git_ignores_secrets(self):
        for name in ("backend/.env", "web/.env.local"):
            with self.subTest(name=name):
                self.assertEqual(git("check-ignore", name).returncode, 0)
                self.assertEqual(git("ls-files", name).stdout, "")

    def test_3_progress_table(self):
        rows = re.findall(r"(?m)^\| (\d+) \| [^|]+ \| (\d+) \|", read("PROGRESS.md"))
        self.assertEqual([int(step) for step, _ in rows], list(range(1, 18)))
        self.assertEqual(sum(int(share) for _, share in rows), 100)

    def test_4_deny_rules(self):
        deny = json.loads(read(".claude/settings.json"))["permissions"]["deny"]
        for rule in ("Read(**/.env)", "Read(**/.env.local)", "Edit(**/.env)", "Edit(**/.env.local)"):
            with self.subTest(rule=rule):
                self.assertIn(rule, deny)

    def test_5_tools_answer(self):
        for command, pattern in (("py", r"Python 3\.(1[1-9]|[2-9]\d)"), ("node", r"v\d+"), ("git", r"git version \d+")):
            with self.subTest(command=command):
                result = subprocess.run([command, "--version"], capture_output=True, text=True)
                self.assertRegex(result.stdout, pattern)


if __name__ == "__main__":
    unittest.main()
