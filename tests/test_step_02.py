"""Step 2 checks: accounts and secrets. All values here are made up; backend/.env is never opened."""

import contextlib
import io
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import check_setup  # noqa: E402

NAMES = ["DATABASE_URL", "GEMINI_API_KEY", "ALUMNX_MCP_URL", "DASHBOARD_PASSWORD", "APP_ENV", "LIVE_URL"]
FAKE = {
    "DATABASE_URL": "postgresql://fakeuser:fakedbpass@127.0.0.1:1/fakedb",
    "GEMINI_API_KEY": "fakekey\nfakekeyline2",
    "ALUMNX_MCP_URL": "https://example.invalid/fakemcp",
    "DASHBOARD_PASSWORD": "fakedashpass",
    "APP_ENV": "fakeenv",
    "LIVE_URL": "",
}
PIECES = ["fakeuser", "fakedbpass", "127.0.0.1", "fakedb", "fakekey", "fakemcp", "fakedashpass", "fakeenv"]


def report(values):
    output = io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        ok = check_setup.run(values)
    return ok, output.getvalue()


class Step02(unittest.TestCase):
    def test_example_has_six_commented_empty_names(self):
        text = (ROOT / "backend" / ".env.example").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"(?m)^#.*\n([A-Z_]+)=$", text), NAMES)
        self.assertEqual(re.findall(r"(?m)^[A-Z_]+=.+$", text), [])

    def test_must_no_env_file_in_git(self):
        files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
        env_files = [name for name in files if Path(name).name.startswith(".env")]
        self.assertEqual([name for name in env_files if not name.endswith(".env.example")], [])

    def test_must_real_errors_never_show_a_value(self):
        ok, text = report(FAKE)
        self.assertFalse(ok)
        self.assertIn("Database: failed", text)
        self.assertIn("Gemini: failed", text)
        for piece in PIECES:
            with self.subTest(piece=piece):
                self.assertNotIn(piece, text)

    def test_must_malformed_address_never_shows_a_value(self):
        _, text = report({**FAKE, "DATABASE_URL": "fakedbpass not an address"})
        self.assertIn("Database: failed", text)
        self.assertNotIn("fakedbpass", text)

    def test_empty_file_says_missing_and_connects_to_nothing(self):
        with mock.patch("psycopg.connect") as database, mock.patch("httpx.get") as web:
            ok, text = report({})
        self.assertFalse(ok)
        for name in NAMES:
            self.assertIn(f"{name}: missing", text)
        database.assert_not_called()
        web.assert_not_called()

    def test_success_when_both_connect(self):
        with mock.patch("psycopg.connect"), mock.patch("gemini.key_status", return_value=200):
            ok, text = report(FAKE)
        self.assertTrue(ok)
        self.assertIn("Database: connected", text)
        self.assertIn("Gemini: connected", text)


if __name__ == "__main__":
    unittest.main()
