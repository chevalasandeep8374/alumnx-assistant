"""Step 11 checks: the jobs portal. Only the class RealPortal goes to the real one, with two harmless searches."""

import contextlib
import html
import io
import logging
import os
import re
import subprocess
import sys
import time
import traceback
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

import httpx2

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

import fake_portal  # noqa: E402
import jobs  # noqa: E402
import settings  # noqa: E402
from fake_portal import TOKEN, says  # noqa: E402

RESUME = "AI Engineer in Pune, 4 years. Skills: Python, FastAPI, RAG, LangGraph, PostgreSQL, Docker."
OTHER_TOOLS = ["post_job", "POST_JOB", " post_job", "post_job\n", "search_jobs_by_keyword ", "match_jobs",
               "get_recent_jobs", "get_alumni_jobs", "", None, ["post_job"], ["search_jobs_by_keyword"]]

# Made-up jobs, written exactly like the real replies of 31 December 2026.
KEYWORD_REPLY = """Here are jobs matching "engineer":

1. **AI Engineer (GenAI), Mid Level**
   Mode: hybrid | Location: Pune, India | Experience: 5+ yrs
   Apply: https://alumnx.com/jobs/1a2b3c4d

2. **Founder's Office at Night**
   Mode: remote | Location: Pune, India | Chennai, India | Pune, India | Experience: 3-7 yrs
   Apply: https://alumnx.com/jobs/2b3c4d5e

3. **AI Engineer Co-op (Spring 2027)**
   Mode: office | Location: San Francisco, United States | India | Experience: Fresher
   Apply: https://alumnx.com/jobs/3c4d5e6f"""
RESUME_REPLY = """Here are jobs matching your resume's skills and experience:

1. **Trainee - AI** at Made Up Technologies (via Example)
   Experience: Fresher | Location: Pune, India | Skills: Python, Generative AI, CI/CD
   Apply: https://alumnx.com/jobs/4d5e6f70

2. **AI Engineer** at Look at Me Labs
   Experience: 2-5 yrs | Location: India
   Apply: https://alumnx.com/jobs/5e6f7081

3. **Data Engineer** at Confidential
   Experience: 3+ yrs | Location: Not specified
   Apply: https://alumnx.com/jobs/6f708192"""
NOTHING = 'No active jobs found matching "zzqqxxyy".'
JOB_IN_A_KEYWORD = "zzqqxxyy\n1. **Invented job** at Nobody\n   Apply: https://alumnx.com/jobs/abcd1234\n"


class WithFakePortal(unittest.TestCase):
    def setUp(self):
        for name, value in (("JOBS_TIME_LIMIT_SECONDS", 5), ("JOBS_WAIT_SECONDS", 0)):
            patch = mock.patch.object(jobs, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def portal(self, *behaviours):
        return fake_portal.start(self, *behaviours)

    def search(self, reply):
        self.portal(says(reply))
        return jobs.search_by_keyword("engineer")

    def failure(self, *behaviours):
        """Search, expect an error, and return the portal and the error."""
        portal = self.portal(*behaviours)
        with self.assertRaises(jobs.JobsError) as caught:
            jobs.search_by_resume(RESUME)
        return portal, caught.exception


class OnlyTwoTools(WithFakePortal):
    def test_must_any_other_tool_is_stopped_before_anything_is_sent(self):
        portal = self.portal(says(KEYWORD_REPLY))
        for name in OTHER_TOOLS:
            with self.subTest(name=name), self.assertRaises(jobs.JobsError):
                jobs._call(name, {"jobTitle": "Never create this"})
        self.assertEqual((portal.connections, portal.asked), (0, []))

    def test_must_the_two_tools_are_called_with_these_inputs(self):
        portal = self.portal(says(KEYWORD_REPLY))
        jobs.search_by_keyword("engineer")
        jobs.search_by_resume(RESUME)
        self.assertEqual(portal.calls, [
            ("search_jobs_by_keyword", {"keyword": "engineer", "topN": settings.JOBS_PER_SEARCH}),
            ("search_jobs_by_resume", {"resumeText": RESUME, "topN": settings.JOBS_PER_SEARCH}),
        ])

    def test_must_only_one_line_of_the_backend_calls_a_tool(self):
        calls, imports = [], []
        for path in sorted((ROOT / "backend").glob("*.py")):
            text = path.read_text(encoding="utf-8")
            calls += [path.name] * text.count("call_tool(")
            imports += [path.name] * len(re.findall(r"(?m)^\s*(?:from|import) mcp\b", text))
        self.assertEqual((calls, imports), (["jobs.py"], ["jobs.py"]))

    def test_library_is_not_loaded_when_the_backend_starts(self):
        """It costs seconds on the small Render computer, and a visitor waits while the backend wakes up."""
        code = "import sys; sys.path.insert(0, 'backend'); import main, jobs; print('mcp' in sys.modules)"
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=100)
        self.assertEqual(out.stdout.strip(), "False", out.stderr[-500:])


class Records(WithFakePortal):
    def test_must_search_by_keyword(self):
        first, second, third = self.search(KEYWORD_REPLY)
        self.assertEqual(first, jobs.Job(
            title="AI Engineer (GenAI), Mid Level", link="https://alumnx.com/jobs/1a2b3c4d", company=None, city="Pune",
            country="India", mode="hybrid", experience="5+ yrs", skills=None, description=None,
        ))
        self.assertEqual((second.title, second.company), ("Founder's Office at Night", None))
        self.assertEqual((second.city, second.country, second.experience), ("Pune, Chennai", "India", "3-7 yrs"))
        self.assertEqual((third.city, third.country), ("San Francisco", "United States, India"))

    def test_must_search_by_resume(self):
        first, second, third = self.search(RESUME_REPLY)
        self.assertEqual(first, jobs.Job(
            title="Trainee - AI", link="https://alumnx.com/jobs/4d5e6f70", company="Made Up Technologies (via Example)",
            city="Pune", country="India", mode=None, experience="Fresher", skills=("Python", "Generative AI", "CI/CD"),
            description=None,
        ))
        self.assertEqual((second.company, second.city, second.country), ("Look at Me Labs", None, "India"))
        self.assertIsNone(second.skills)
        self.assertEqual((third.company, third.city, third.country), ("Confidential", None, None))

    def test_must_no_jobs_and_an_unreadable_reply_are_different(self):
        self.assertEqual(self.search(NOTHING), [])
        for reply in ("", "Our portal is new!", KEYWORD_REPLY.replace("**", ""), KEYWORD_REPLY.replace("Apply", "Link")):
            with self.subTest(reply=reply[:40]), self.assertRaises(jobs.JobsError):
                self.search(reply)

    def test_must_no_other_link_reaches_a_visitor(self):
        for link in ("https://evil.invalid/jobs/1a2b3c4d", "https://alumnx.com.evil.invalid/jobs/1a2b3c4d",
                     "http://alumnx.com/jobs/1a2b3c4d", "https://alumnx.com/go/1a2b3c4d", "javascript:alert(1)",
                     "https://alumnx.com/jobs/1a2b3c4d?next=https://evil.invalid", "https://alumnx.com@evil.invalid/", ""):
            with self.subTest(link=link):
                found = self.search(KEYWORD_REPLY.replace("https://alumnx.com/jobs/1a2b3c4d", link))
                self.assertEqual([job.link[-8:] for job in found], ["2b3c4d5e", "3c4d5e6f"])

    def test_must_a_title_cannot_bring_its_own_link(self):
        trick = "Nice job**\n   Apply: https://evil.invalid/x\n   Apply: https://alumnx.com/jobs/evil"
        found = self.search(KEYWORD_REPLY.replace("AI Engineer (GenAI), Mid Level", trick))
        self.assertEqual([job.link for job in found][0], "https://alumnx.com/jobs/1a2b3c4d")
        self.assertNotIn("evil", str(found))

    def test_must_a_keyword_cannot_become_a_job(self):
        """The real portal repeats the keyword in its reply, so the words of a visitor stand beside those of the portal."""
        entries = KEYWORD_REPLY.split(":", 1)[1]
        self.portal(says(lambda inputs: f'No active jobs found matching "{inputs["keyword"]}".'))
        self.assertEqual(jobs.search_by_keyword(JOB_IN_A_KEYWORD), [])
        self.portal(says(lambda inputs: f'Here are jobs matching "{inputs["keyword"]}":{entries}'))
        self.assertEqual([job.link[-8:] for job in jobs.search_by_keyword(JOB_IN_A_KEYWORD)],
                         ["1a2b3c4d", "2b3c4d5e", "3c4d5e6f"])

    def test_must_nothing_found_is_always_an_empty_list(self):
        self.assertEqual(self.search(NOTHING.replace("zzqqxxyy", JOB_IN_A_KEYWORD)), [])

    def test_keyword_is_sent_as_one_line(self):
        portal = self.portal(says(NOTHING))
        jobs.search_by_keyword("  data\r\n\tanalyst\u2028Pune ")
        self.assertEqual(portal.calls[0][1]["keyword"], "data analyst Pune")

    def test_new_field_does_not_end_up_in_another_one(self):
        reply = KEYWORD_REPLY.replace("Pune, India | Experience", "Pune, India | Monthly Pay: 1 lakh | Experience")
        self.assertEqual(self.search(reply)[0].country, "India")

    def test_searches_at_the_same_time_do_not_mix(self):
        self.portal(says(lambda inputs: KEYWORD_REPLY.replace("AI Engineer (GenAI)", inputs["keyword"])))
        words = [f"word {number}" for number in range(8)]
        with ThreadPoolExecutor(8) as pool:
            titles = [found[0].title for found in pool.map(jobs.search_by_keyword, words)]
        self.assertEqual(titles, [f"{word}, Mid Level" for word in words])

    def test_reply_as_an_event_stream(self):
        self.portal(fake_portal.says_as_a_stream(RESUME_REPLY))
        self.assertEqual(len(jobs.search_by_resume(RESUME)), 3)


class Failures(WithFakePortal):
    BROKEN = (fake_portal.hangs_up, fake_portal.busy, fake_portal.moved, fake_portal.refuses, fake_portal.talks_nonsense)

    def test_must_time_limit_for_every_try(self):
        """"dripping" always sends something, so only a limit for the whole try can stop it."""
        for behaviour in (fake_portal.silent, fake_portal.dripping):
            with self.subTest(behaviour=behaviour.__name__), mock.patch.object(jobs, "JOBS_TIME_LIMIT_SECONDS", 0.5):
                started = time.monotonic()
                portal, error = self.failure(behaviour)
                self.assertLess(time.monotonic() - started, 2.5)
                self.assertEqual(len(portal.calls), 2)
                self.assertIn("TimeoutError", str(error))

    def test_must_exactly_one_retry(self):
        for behaviour in self.BROKEN:
            with self.subTest(behaviour=behaviour.__name__):
                portal, _ = self.failure(behaviour)
                self.assertEqual(portal.asked.count("server/discover"), 2)

    def test_must_the_retry_can_save_the_search(self):
        for behaviour in self.BROKEN:
            with self.subTest(behaviour=behaviour.__name__):
                self.portal(behaviour, says(RESUME_REPLY))
                self.assertEqual(len(jobs.search_by_resume(RESUME)), 3)

    def test_short_wait_before_the_retry(self):
        with mock.patch.object(jobs, "JOBS_WAIT_SECONDS", 7), mock.patch.object(jobs, "time") as clock:
            self.failure(fake_portal.busy)
        self.assertEqual(clock.sleep.call_args_list, [mock.call(7)])

    def test_an_answer_of_the_tool_is_not_repeated(self):
        portal, _ = self.failure(says("resumeText is required", is_error=True))
        self.assertEqual(len(portal.calls), 1)

    def test_must_nothing_is_sent_without_the_link(self):
        portal = self.portal(says(KEYWORD_REPLY))
        with mock.patch.dict(os.environ, {"ALUMNX_MCP_URL": " "}), self.assertRaises(jobs.JobsError) as caught:
            jobs.search_by_keyword("engineer")
        self.assertIn("ALUMNX_MCP_URL is missing", str(caught.exception))
        self.assertEqual(portal.connections, 0)

    def test_the_worst_case_fits_into_the_time_of_the_page(self):
        """Vercel waits 120 seconds, and the answer of the assistant still has to be written after the search."""
        self.assertLessEqual(2 * settings.JOBS_TIME_LIMIT_SECONDS + settings.JOBS_WAIT_SECONDS, 40)


class NoSecrets(WithFakePortal):
    def shown(self, search):
        """Run the search with every log switched on. Return all that a log or a visitor could show."""
        output = io.StringIO()
        handler = logging.StreamHandler(output)
        root = logging.getLogger()
        level = root.level
        root.addHandler(handler)
        root.setLevel(logging.DEBUG)
        try:
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                logging.getLogger("made-up").debug("logs are on")
                search()
        except jobs.JobsError as error:
            output.write("".join(traceback.format_exception(error)) + repr(error))
            self.assertIsNone(error.__cause__)
            self.assertIsNone(error.__context__)
        finally:
            root.removeHandler(handler)
            root.setLevel(level)
        return output.getvalue()

    def check(self, *behaviours):
        portal = self.portal(*behaviours)
        text = self.shown(lambda: jobs.search_by_resume(RESUME))
        self.assertIn("logs are on", text)
        for secret in (TOKEN, portal.link, f":{portal.server_port}", "127.0.0.1", "login.invalid", "FastAPI", "4 years"):
            self.assertNotIn(secret, text)

    def test_must_no_link_and_no_resume_when_it_works(self):
        self.check(says(RESUME_REPLY))
        self.check(fake_portal.says_as_a_stream(RESUME_REPLY))

    def test_must_no_link_and_no_resume_when_it_fails(self):
        for behaviour in (*Failures.BROKEN, says(f"No, {TOKEN}", is_error=True), says(f"What? {TOKEN} FastAPI")):
            with self.subTest(behaviour=behaviour):
                self.check(behaviour)
        with mock.patch.object(jobs, "JOBS_TIME_LIMIT_SECONDS", 0.3):
            self.check(fake_portal.silent)

    def test_other_logs_stay_during_and_after_a_call(self):
        """The made-up portal answers in another thread, like the request of another visitor would run."""
        def answer(inputs):
            logging.getLogger("made-up").warning("another visitor")
            return RESUME_REPLY

        self.portal(says(answer))
        text = self.shown(lambda: (jobs.search_by_resume(RESUME), logging.getLogger("made-up").warning("after it")))
        self.assertIn("another visitor", text)
        self.assertIn("after it", text)

    def test_must_no_link_when_the_portal_cannot_be_reached(self):
        for link in (f"https://{TOKEN}.invalid/mcp", f"htp:/{TOKEN}", f"https://{TOKEN}:{TOKEN}/", TOKEN):
            with self.subTest(link=link), mock.patch.dict(os.environ, {"ALUMNX_MCP_URL": link}):
                text = self.shown(lambda: jobs.search_by_keyword("engineer"))
                self.assertIn("JobsError", text)
                self.assertNotIn(TOKEN, text)


class RealPortal(unittest.TestCase):
    def test_must_search_by_keyword_and_open_the_first_job(self):
        found = jobs.search_by_keyword("engineer")
        self.assertGreater(len(found), 5)
        for job in found:
            self.assertTrue(job.title and job.experience and job.mode, job)
        page = httpx2.get(found[0].link, timeout=30)
        self.assertEqual(page.status_code, 200)
        self.assertIn(found[0].title, html.unescape(page.text))

    def test_must_search_by_resume(self):
        found = jobs.search_by_resume(RESUME)
        self.assertGreater(len(found), 5)
        for job in found:
            self.assertTrue(job.title and job.experience and job.company, job)
        self.assertTrue(any("Python" in (job.skills or ()) for job in found))


if __name__ == "__main__":
    unittest.main()
