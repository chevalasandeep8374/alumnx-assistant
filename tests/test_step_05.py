"""Step 5 checks: load the Knowledge Base and search it.

Splitting and loading use a made-up document, and loading is always undone. Two tests use the real
document (free) and one asks real questions (8 tiny Gemini calls, about 0.00002 USD).
"""

import re
import sys
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import database  # noqa: E402
import fake_gemini  # noqa: E402
import gemini  # noqa: E402
import load_knowledge as knowledge  # noqa: E402
import search  # noqa: E402
import settings  # noqa: E402

DOCUMENT = r"""![A logo][image1]

Welcome to **Test**ville.

# **1\.  Courses**

We teach *“many”* things at [our site](https://example.invalid/a_b?x=1).

## **1.1  Fees**

| Plan | Fee |
| :---- | :---: |
| **Basic** | ₹20,060 (₹17,000 \+ 18% GST) |
| Agents \| Evals |  |

### **Dates**

* **Start.** 18 Jan 2027

* Research Q\&A, file\_name

# **2\.  Contact**

\+91 00000 00000

[image1]: <data:image/png;base64,iVBORw0KGgoAAAANSUhEUg==>
"""


def words(text):
    return Counter(re.findall(r"\w+", text))


class Splitting(unittest.TestCase):
    def setUp(self):
        self.sections = knowledge.split(DOCUMENT)

    def test_must_one_section_per_heading_with_its_parents(self):
        self.assertEqual([section.heading for section in self.sections], [
            "Introduction", "1. Courses", "1. Courses > 1.1 Fees", "1. Courses > 1.1 Fees > Dates", "2. Contact",
        ])

    def test_must_table_stays_with_its_heading_and_its_columns(self):
        self.assertEqual(
            self.sections[2].text, "Plan | Fee\nBasic | ₹20,060 (₹17,000 + 18% GST)\nAgents / Evals |"
        )

    def test_marks_are_cleaned_and_links_stay(self):
        self.assertEqual(self.sections[0].text, "Welcome to Testville.")
        self.assertEqual(self.sections[1].text, "We teach “many” things at our site (https://example.invalid/a_b?x=1).")
        self.assertEqual(self.sections[3].text, "- Start. 18 Jan 2027\n\n- Research Q&A, file_name")
        self.assertEqual(self.sections[4].text, "+91 00000 00000")

    def test_must_lost_words_are_noticed(self):
        self.assertEqual(knowledge.lost_words(DOCUMENT, self.sections), {})
        self.assertEqual(knowledge.lost_words(DOCUMENT + "\n\n499", self.sections), {"499": 1})


class RealDocument(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.markdown = knowledge.download()
        cls.sections = knowledge.split(cls.markdown)

    def test_must_nothing_is_lost_compared_with_googles_own_text_version(self):
        address = settings.KNOWLEDGE_BASE_URL.replace("format=md", "format=txt")
        text = httpx.get(address, follow_redirects=True, timeout=30).content.decode("utf-8-sig")
        body = text[text.index("COMPANY & PROGRAM OVERVIEW"):]  # above it are only the page header and the logo's name
        ours = words(" ".join(f"{s.heading.split(' > ')[-1]} {s.text}" for s in self.sections))
        lost = words(body) - ours
        page_footer = words("Alumnx AI Labs alumnx.com support@alumnx.com +91 99490 14298Page")
        self.assertEqual(lost - page_footer, {})

    def test_no_marks_or_picture_code_remain(self):
        self.assertEqual(len(self.sections), len(re.findall(r"(?m)^#{1,6} ", self.markdown)) + 1)
        for section in self.sections:
            with self.subTest(heading=section.heading):
                self.assertTrue(section.text)
                self.assertNotRegex(section.heading + section.text, r"\*|\\|:--|data:image|!\[|^#")


class Loading(unittest.TestCase):
    """Uses the real database, but every change is undone."""

    def setUp(self):
        self.connection = database.connect()
        self.addCleanup(self.connection.close)

        @contextmanager
        def same_connection():
            with self.connection.transaction():
                yield self.connection

        # The outer transaction is never committed, so closing the connection undoes everything.
        self.connection.execute("select 1")
        for target, new in (("database.connect", same_connection), ("gemini.embed", mock.Mock(return_value=[0.1] * 768))):
            patch = mock.patch(target, new)
            patch.start()
            self.addCleanup(patch.stop)

    def saved(self):
        return self.connection.execute("select version, position, heading from kb_sections order by position").fetchall()

    def test_must_load_replaces_and_an_unchanged_document_costs_nothing(self):
        knowledge.load(DOCUMENT)
        rows = self.saved()
        self.assertEqual([row[2] for row in rows], [section.heading for section in knowledge.split(DOCUMENT)])
        self.assertEqual(gemini.embed.call_count, 5)
        self.assertEqual(gemini.embed.call_args_list[0].args[0], "load knowledge")
        self.assertIn("Nothing to do", knowledge.load(DOCUMENT))
        self.assertEqual(gemini.embed.call_count, 5)
        knowledge.load(DOCUMENT.replace("20,060", "21,000"))
        self.assertEqual(len(self.saved()), 5)
        self.assertNotEqual(self.saved()[0][0], rows[0][0])

    def test_must_old_sections_stay_when_loading_fails(self):
        before = self.saved()
        gemini.embed.side_effect = [[0.1] * 768, gemini.GeminiError("busy")] + [[0.1] * 768] * 3
        with self.assertRaises(gemini.GeminiError):
            knowledge.load(DOCUMENT)
        with self.assertRaises(knowledge.LoadError):
            knowledge.load("<html>Please sign in</html>")
        gemini.embed.side_effect = None
        gemini.embed.return_value = [0.1] * 10  # the database refuses these during the swap
        with self.assertRaises(database.psycopg.Error):
            knowledge.load(DOCUMENT)
        self.assertEqual(self.saved(), before)
        self.assertGreater(len(before), 5)


class Searching(unittest.TestCase):
    def test_lists_are_joined_by_place(self):
        rows = {name: (name, f"heading {name}", "text") for name in "abcd"}
        joined = search.join_lists(meaning=[rows["a"], rows["b"]], keyword=[rows["c"], rows["b"], rows["d"]])
        self.assertEqual([section.id for section in joined], ["b", "a", "c", "d"])
        self.assertEqual(joined[0].places, {"meaning": 2, "keyword": 2})

    def test_must_best_meaning_result_is_never_pushed_out(self):
        meaning = [(number, "", "") for number in (1, 2, 3, 4, 5, 6)]
        keyword = [(number, "", "") for number in (9, 2, 3, 4, 5, 6)]
        joined = search.join_lists(meaning=meaning, keyword=keyword)[: search.SECTIONS_WANTED]
        self.assertIn(1, [section.id for section in joined])

    def test_strange_questions_do_not_break_the_search(self):
        with mock.patch("gemini.embed", return_value=[0.1] * 768) as embed:
            for question in ("'; drop table kb_sections; --", "& | ! ( ) :* <->", "???", "₹20,060 & a@b.c/?x=1&y=2", "है",
                             r"C:\new\file.txt don't re-train 'x' \\", "fee fee FEE"):
                with self.subTest(question=question):
                    self.assertEqual(len(search.search(question, "chat", 7)), 6)
        self.assertEqual(embed.call_args.kwargs, {"conversation_id": "chat", "message_id": 7})

    def test_must_a_rare_name_beats_common_words(self):
        values = {"question": "What did Sowjanya say about the program and the projects?", "wanted": 6}
        with database.connect() as connection:
            found = connection.execute(search.BY_KEYWORD, values).fetchall()
        self.assertTrue(found[0][1].endswith("Success stories"))

    @fake_gemini.costs_credits
    def test_must_real_questions_find_the_right_section(self):
        questions = {
            "Do you teach MCP?": "Curriculum, week by week",
            "Is AgriGPT your product?": "Background",
            "Will I get an API key?": "How to participate",
            "Can I take part as a team?": "Deliverables",
            "What salary did your students get?": "Success stories",
            "fees kitna hai bhai": "Our programs and curriculum",
            "What did Sowjanya say about the program?": "Success stories",
            "Which company hired Vishal Pund?": "Success stories",
        }
        with ThreadPoolExecutor(3) as pool:
            for (question, wanted), found in zip(questions.items(), pool.map(search.search, questions)):
                with self.subTest(question=question):
                    self.assertEqual(len(found), 6)
                    self.assertTrue(any(section.heading.endswith(wanted) for section in found))


if __name__ == "__main__":
    unittest.main()
