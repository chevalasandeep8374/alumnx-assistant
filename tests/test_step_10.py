"""Step 10 checks: online. The first part needs no internet and costs nothing.

Live asks the real app at LIVE_URL (one question, about 0.001 USD). It is skipped while LIVE_URL is empty.
"""

import json
import os
import re
import shlex
import socket
import subprocess
import sys
import time
import unittest
from importlib.metadata import version
from pathlib import Path
from unittest import mock

import httpx2
import yaml
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

import database  # noqa: E402  (loads backend/.env, so LIVE_URL is there too)
import fake_gemini  # noqa: E402
import main  # noqa: E402

SERVICE, = yaml.safe_load((ROOT / "render.yaml").read_text(encoding="utf-8"))["services"]
SETTINGS = {one["key"]: one for one in SERVICE["envVars"]}
FROM_OUTSIDE = ["DATABASE_URL", "GEMINI_FDE_TALENT_HUNT_KEY", "GEMINI_BASE_URL", "ALUMNX_MCP_URL", "DASHBOARD_PASSWORD"]
SECRET = "made-up-secret"
LIVE = os.environ.get("LIVE_URL", "").strip().rstrip("/")


def pinned(name):
    lines = (BACKEND / name).read_text(encoding="utf-8").splitlines()
    return dict(re.fullmatch(r"([\w.-]+)(?:\[\w+\])?==([\w.]+)", line).groups() for line in lines if line[:1] not in ("", "#"))


class Files(unittest.TestCase):
    def test_must_render_runs_the_backend_beside_the_database_and_for_free(self):
        self.assertEqual((SERVICE["type"], SERVICE["runtime"], SERVICE["plan"]), ("web", "python", "free"))
        self.assertEqual((SERVICE["region"], SERVICE["rootDir"], SERVICE["branch"]), ("frankfurt", "backend", "main"))
        self.assertEqual(SERVICE["healthCheckPath"], main.HEALTH)

    def test_must_python_and_node_are_fixed_and_the_tested_ones(self):
        self.assertEqual(SETTINGS["PYTHON_VERSION"]["value"], ".".join(map(str, sys.version_info[:3])))
        node = json.loads((ROOT / "web" / "package.json").read_text(encoding="utf-8"))["engines"]["node"]
        ours = subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip()
        self.assertEqual(node, f"{ours[1:].split('.')[0]}.x")

    def test_must_every_library_has_the_tested_version(self):
        self.assertIn("-c constraints.txt", SERVICE["buildCommand"])
        exact = pinned("constraints.txt")
        self.assertEqual({name: version(name) for name in exact}, exact)
        self.assertEqual({name: exact[name] for name in pinned("requirements.txt")}, pinned("requirements.txt"))

    def test_must_every_setting_is_there_and_no_secret_has_a_value(self):
        self.assertEqual(SETTINGS["APP_ENV"]["value"], "production")
        self.assertEqual(SETTINGS["PAGE_SECRET"], {"key": "PAGE_SECRET", "generateValue": True})
        for name in FROM_OUTSIDE:
            with self.subTest(name):
                self.assertEqual(SETTINGS[name], {"key": name, "sync": False})
        example = (BACKEND / ".env.example").read_text(encoding="utf-8")
        names = set(re.findall(r"(?m)^([A-Z_]+)=", example)) - {"LIVE_URL"}  # only our tests need the web address
        self.assertEqual(names - set(SETTINGS), set())

    def test_must_nothing_in_the_code_needs_this_computer(self):
        code = [*BACKEND.glob("*.py"), *(ROOT / "web").glob("*.ts"),
                *(file for name in ("app", "components", "lib") for file in (ROOT / "web" / name).rglob("*.ts*"))]
        self.assertGreater(len(code), 25)
        for file in code:
            text = file.read_text(encoding="utf-8")
            if file.name == "proxy.ts":  # the address for your own computer, only used without BACKEND_URL
                text = text.replace('process.env.BACKEND_URL || "http://127.0.0.1:8000"', "")
            if file.name == "playwright.config.ts":  # the browser tests
                continue
            with self.subTest(file.name):
                self.assertNotRegex(text, r"localhost|127\.0\.0\.1|(?<![A-Za-z])[A-Z]:[\\/]")


class OnlyOurPage(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.dict(os.environ, {"PAGE_SECRET": SECRET})
        patch.start()
        self.addCleanup(patch.stop)
        connect = mock.patch("database.connect", side_effect=AssertionError("The database was used"))
        connect.start()
        self.addCleanup(connect.stop)
        self.browser = TestClient(main.app)

    def test_must_a_call_without_the_secret_is_refused_before_anything_else(self):
        for headers in ({}, {"x-page-secret": ""}, {"x-page-secret": "a guess"}, {"x-forwarded-for": "1.2.3.4"}):
            for method, path in (("GET", "/api/chats"), ("POST", "/api/messages"), ("GET", "/docs"), ("GET", "/openapi.json")):
                with self.subTest(headers=headers, path=path):
                    reply = self.browser.request(method, path, headers=headers, json={"text": "Hi"})
                    self.assertEqual((reply.status_code, reply.json()), (403, {"error": main.NOT_FROM_THE_PAGE[1]}))
                    self.assertNotIn("set-cookie", reply.headers)

    def test_must_the_page_and_the_health_check_get_in(self):
        self.assertEqual(self.browser.get(main.HEALTH).json()["status"], "ok")
        self.assertEqual(self.browser.get("/docs", headers={"x-page-secret": SECRET}).status_code, 200)

    def test_must_no_server_on_the_way_may_store_a_reply(self):
        reply = self.browser.get("/docs", headers={"x-page-secret": SECRET})
        self.assertEqual(reply.headers["cache-control"], "no-store")


class LikeOnRender(unittest.TestCase):
    """Start the backend with the command and the settings of Render, on a free port of this computer."""

    @classmethod
    def setUpClass(cls):
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        command = shlex.split(SERVICE["startCommand"].replace("$PORT", str(port)))
        # Render sets the last three by itself. With 4 workers, each one would count its own 28 requests a minute. RENDER
        # alone switches the real AI on, so the server of this test has an address that does not exist.
        cls.settings = {**os.environ, "APP_ENV": "production", "PAGE_SECRET": SECRET, "ALLOW_REAL_AI": "",
                        "GEMINI_BASE_URL": "https://gemini.example", "FORWARDED_ALLOW_IPS": "*", "WEB_CONCURRENCY": "4",
                        "RENDER": "true"}
        cls.server = subprocess.Popen(
            [sys.executable, "-m", *command], cwd=BACKEND, env=cls.settings, stderr=subprocess.STDOUT,
            stdout=subprocess.PIPE, text=True,
        )
        cls.address = f"http://127.0.0.1:{port}"
        cls.host = command[command.index("--host") + 1]
        for _ in range(60):
            try:
                httpx2.get(cls.address + main.HEALTH)
                return
            except httpx2.HTTPError:
                time.sleep(0.5)

    @classmethod
    def tearDownClass(cls):
        cls.server.kill()
        cls.server.stdout.close()
        cls.server.wait()

    def test_must_it_starts_and_answers(self):
        self.assertEqual(self.host, "0.0.0.0")  # with 127.0.0.1, Render could not reach it
        self.assertEqual(httpx2.get(self.address + main.HEALTH).json(), {"status": "ok", "real_ai": True})
        self.assertEqual(httpx2.get(self.address + "/api/chats").status_code, 403)

    def test_must_one_process_and_no_visitor_address_in_the_log(self):
        httpx2.get(self.address + "/api/chats", headers={"x-forwarded-for": "1.2.3.4"})
        time.sleep(0.5)
        self.server.kill()
        log = self.server.stdout.read()
        self.assertIn("Started server process", log)  # with several workers it would be "Started parent process"
        self.assertNotIn("parent process", log)
        self.assertNotIn("1.2.3.4", log)


@unittest.skipUnless(LIVE, "LIVE_URL is empty in backend/.env")
class Live(unittest.TestCase):
    """The real app on the internet, used like a browser does. The visitor of this test is removed at the end."""

    @classmethod
    def setUpClass(cls):
        cls.browser = httpx2.Client(base_url=LIVE, timeout=150)  # a sleeping backend needs about a minute
        cls.opened = cls.browser.get("/api/chats")
        visitor = cls.browser.cookies.get(main.COOKIE)
        cls.addClassCleanup(cls.forget, visitor)

    @staticmethod
    def forget(visitor):
        with database.connect() as connection:
            connection.execute("delete from visitors where id = %s", [visitor])

    def test_must_the_page_opens_over_https(self):
        self.assertTrue(LIVE.startswith("https://"))
        page = self.browser.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Alumnx Assistant", page.text)

    def test_must_a_new_visitor_gets_a_safe_cookie(self):
        self.assertEqual((self.opened.status_code, self.opened.json()), (200, []))
        cookie = self.opened.headers["set-cookie"].lower()
        for word in ("httponly", "secure", "samesite=lax"):
            self.assertIn(word, cookie)
        self.assertIn("no-store", self.opened.headers["cache-control"])

    @fake_gemini.costs_credits
    def test_must_a_real_question_is_answered_saved_and_open_only_for_its_visitor(self):
        reply = self.browser.post("/api/messages", json={"text": "What does the AI FDE Accelerator cost?"}).json()
        self.assertTrue(reply["answered"], reply)
        self.assertTrue(reply["sources"])
        self.assertGreater(reply["total"]["cost_usd"], 0)
        address = f"/api/chats/{reply['chat_id']}"
        saved = self.browser.get(address).json()["messages"]
        self.assertEqual([message["role"] for message in saved], ["user", "assistant"])
        self.assertEqual(saved[1]["text"], reply["answer"])
        self.assertEqual(httpx2.get(LIVE + address, timeout=60).status_code, 404)


if __name__ == "__main__":
    unittest.main()
