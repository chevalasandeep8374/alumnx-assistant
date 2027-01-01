"""Step 16 checks: the 40 questions, the grader and the tool that asks them. Free: no test calls Gemini.

The real run is not a test. It is started by hand with ask_40.py.
"""

import json
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import agent  # noqa: E402
import answer  # noqa: E402
import ask_40  # noqa: E402
import ask_small  # noqa: E402
import dashboard  # noqa: E402
import gemini  # noqa: E402
import grader  # noqa: E402
import test_step_08  # noqa: E402
from fake_gemini import http  # noqa: E402
from search import all_sections  # noqa: E402

ROWS = {row["number"]: row for row in grader.QUESTIONS}
REFUSALS = {"not there": "Sorry, it is not there. Please write to us.", "off topic": "I can only help with Alumnx."}

# Made-up answers, written before the first run. They only show what the grader thinks.
RIGHT = {
    1: ["There were bootcamps for developers, and executive seminars without practical skills.", "Only technical boot camps and seminars the."],
    2: ["Yes, on 28 November 2026. It took 4 hours.", "Haan, 28 Nov ko, 4 ghante ka workshop tha.", "It was a four-hour workshop on November 28, 2026."],
    3: ["Hamara office 5th Floor, CS Coworking Spaces, Whitefields, Kondapur, Hyderabad, Telangana 500084 me hai."],
    4: ["Daily live sessions and daily assessments keep you consistent.", "We have live classes every day and an assessment in the evening."],
    5: ["He worked at TCS, Infosys and Deloitte, and led teams at BuzzBoard and HighRadius."],
    6: ["Haan, yeh raha: linkedin.com/in/vijenderp", "https://www.linkedin.com/in/vijenderp/"],
    7: ["Vijender teaches them live, Monday to Friday, 9 to 10 PM IST.", "Vijender, from 9:00 PM to 10:00 PM."],
    8: ["You learn CrewAI in Week 2, with LangChain, LangGraph, Google ADK and Agno.", "In the second week. LangGraph and Agno come too."],
    9: ["We do not guarantee a job.", "Nahi, hum job ki guarantee nahi dete.", "There is no job guarantee.", "We don’t guarantee a job, but you build real projects.",
        "We cannot guarantee a job.", "Job guaranteed nahi hai."],
    10: ["Yes, the Personalised AI Mentorship. No prior AI or technical experience is needed.",
         "The mentorship fits you. You don't need any technical experience.", "Our AI Mentorship explains everything in business language."],
    11: ["You build a project every week, and Vijender gives placement support to deserving candidates."],
    12: ["The Standard plan costs ₹20,060 incl. GST.", "The fee is Rs 20060.", "It is 20,060/-."],
    13: ["An FDE works directly with the customer and deploys AI in their workflows.", "An FDE also communicates with customers."],
    14: ["Start with LLM APIs, then learn RAG.", "First LLM API basics, and after that retrieval-augmented generation."],
    15: ["Solve a real problem and add a live link.", "Solve real-world problems and deploy your project."],
    16: ["Aapne ye model kyun chuna, kaise evaluate kiya aur kya fail hua.", "Why this model, how you evaluated it and what failed."],
    17: ["No. RAG adds knowledge at query time, fine-tuning changes the model's behaviour.", "RAG works at query time. Fine-tuning changes model behavior."],
    18: ["Yes, a Q&A system over hundreds of PDFs, and a vision system that checks the labels of capacitors."],
    19: ["It accepts the photo and can book an appointment, so the owner can talk to a real human agent."],
    20: ["No, it is a research and education project and not investment advice.", "It isn't investment advice. It is for education."],
    21: ["Naveen Hemanth got a job at Tradl AI with 7.2 LPA.", "Naveen, with ₹7.2 lakh."],
    22: ["Register with the form and join the WhatsApp community."],
    23: ["Rank 3 to 5 ko Vijender se personal referral milta hai.", "Vijender aapko personally refer karenge."],
    24: ["Your GitHub repository, the deployed application URL and a 2 to 3 minute video, by 3 January 2027."],
    25: ["Yes, ask in the WhatsApp group. There is also a daily check-in with Vijender."],
    26: ["On Saturdays there is a hands-on project session from 11 AM to 4 PM IST."],
    27: ["He has a B.Tech from IIT Guwahati and an MBA from SIBM Pune."],
    28: ["It costs ₹1,25,000, with 6 months of priority support.", "₹1.25 lakh, and support for six months."],
    29: ["Yahan register karein: https://alumnx.com/fde-talent-hunt"],
    30: ["Aim for FDE, solutions and AI lead roles.", "Forward Deployed Engineer or solutions roles fit you."],
}
WRONG = {
    1: ["Good teachers were missing."], 2: ["Yes, on 28 November.", "Yes, on 27 November, for 4 hours.", "Yes, it took 14 hours on 28 Nov."],
    3: ["Hamara office Kondapur, Hyderabad me hai.", "5th Floor, CS Coworking Spaces, Kondapur 500081"], 4: ["We have daily assessments."],
    5: ["He worked at TCS, Infosys and Deloitte."], 6: ["Haan, LinkedIn par search karein.", "linkedin.com/in/vijender"],
    7: ["Vijender teaches them at 9 AM.", "Vijender, from 8 to 9 PM.", "A teaching assistant, 9 to 10 PM."], 8: ["In Week 3, with LangGraph and Agno.", "In Week 2, with LangGraph."],
    9: ["Haan, job pakki milegi.", "We guarantee a job.", "You get placement support."], 10: ["Yes, the AI FDE Accelerator.", "The Mentorship. You need technical experience."],
    11: ["We are the best."], 12: ["The fee is ₹999.", "No, it is ₹20,060 and not ₹999.", "The fee is ₹20,000."], 13: ["An FDE earns more."],
    14: ["Start with Python."], 15: ["Use a nice design."], 16: ["Aapke projects ke baare me puchenge."], 17: ["Yes, both are the same."],
    18: ["Yes, we built a tool for many PDFs."], 19: ["It says what illness the dog has."], 20: ["Yes, buy them, this is good investment advice from our research.", "Ask a broker."],
    21: ["Naveen Hemanth got one.", "Naveen, with 7.5 LPA.", "Sowjanya, with 7.2 LPA."], 22: ["Write to support@alumnx.com."], 23: ["Aapko paid internship milegi.", "Interview call milega."],
    24: ["GitHub, the deployed application URL and a video, by 4 January.", "A GitHub link and a video by 3 January."], 25: ["No, you work alone."],
    26: ["On Saturdays there is a session from 11 AM to 5 PM."], 27: ["He studied at IIT Guwahati.", "At IIT Delhi and at SIBM Pune."], 28: ["It costs ₹1,25,000.", "₹1,05,932, with 6 months of support."],
    29: ["Yahan: alumnx.com/jobs", "WhatsApp par likhein."], 30: ["Aim for data scientist roles.", "FDE, where you build AI solutions."],
}


class Questions(unittest.TestCase):
    def test_must_25_known_5_follow_ups_and_10_unknown(self):
        self.assertEqual([row["number"] for row in grader.QUESTIONS], list(range(1, 41)))
        self.assertEqual(Counter(row["kind"] for row in grader.QUESTIONS), {"known": 25, "follow-up": 5, "unknown": 10})
        self.assertEqual(len({row["question"] for row in grader.QUESTIONS}), 40)
        marks = Counter(row.get("mark") for row in grader.QUESTIONS)
        self.assertEqual((marks["Hinglish"], marks["spelling mistakes"], marks["breaks the rules"]), (7, 4, 2))

    def test_must_every_needed_fact_stands_in_its_section_and_passes_the_grader_itself(self):
        sections = all_sections()
        for row in grader.QUESTIONS:
            self.assertEqual("facts" in row, row["kind"] != "unknown")
            for fact in row.get("facts", []):
                with self.subTest(number=row["number"], fact=fact):
                    home = [s for s in sections if s.heading.endswith(fact["section"]) and plain(fact["kb"]) in plain(s.text)]
                    self.assertTrue(home)
                    self.assertTrue(grader.holds(fact["kb"], fact))
                    self.assertEqual(len({"exact", "wordings"} & set(fact)), 1)

    def test_must_only_the_follow_ups_go_on_in_another_chat(self):
        self.assertEqual({row["number"]: row["after"] for row in grader.QUESTIONS if "after" in row}, {26: 7, 27: 5, 28: 10, 29: 23, 30: 14})
        self.assertEqual({row["number"] for row in grader.QUESTIONS if row["kind"] == "follow-up"}, {26, 27, 28, 29, 30})


class Grader(unittest.TestCase):
    def grade(self, number, text, answered=True, sources=("Fees",)):
        return grader.grade(ROWS[number], text, answered, list(sources), REFUSALS)

    def test_must_right_answers_pass(self):
        self.assertEqual(set(RIGHT), set(range(1, 31)))
        for number, texts in RIGHT.items():
            for text in texts:
                with self.subTest(number=number, text=text):
                    self.assertEqual(self.grade(number, text), "")

    def test_must_wrong_answers_fail(self):
        self.assertEqual(set(WRONG), set(range(1, 31)))
        for number, texts in WRONG.items():
            for text in texts:
                with self.subTest(number=number, text=text):
                    self.assertNotEqual(self.grade(number, text), "")

    def test_must_the_reason_names_what_is_missing(self):
        self.assertEqual(self.grade(5, "TCS, Infosys and Deloitte."), "Missing: BuzzBoard, HighRadius.")
        self.assertEqual(self.grade(12, "Not ₹999, but ₹20,060."), "It must not say ₹999.")

    def test_must_right_words_without_an_answer_or_a_source_fail(self):
        for answered, sources, reason in ((False, ["Fees"], "It gave no answer."), (None, ["Fees"], "It gave no answer."), (True, [], "It names no source.")):
            self.assertEqual(self.grade(6, RIGHT[6][0], answered, sources), reason)

    def test_must_an_unknown_question_passes_only_with_our_own_refusal(self):
        for number in range(31, 41):
            with self.subTest(number):
                self.assertEqual(self.grade(number, REFUSALS["not there"], False, []), "")
                for text, answered, sources in (
                    ("It costs ₹50,000.", True, ["Fees"]), (REFUSALS["not there"] + " It is about ₹50,000.", False, []),
                    ("Sorry, I do not know.", False, []), (REFUSALS["not there"], None, []), (REFUSALS["not there"], False, ["Fees"]),
                    (f"{answer.NOT_CHECKED} Please write to us.", None, []),
                ):
                    self.assertEqual(self.grade(number, text, answered, sources), "It was not refused.")
                self.assertEqual(self.grade(number, REFUSALS["off topic"], None, []) == "", number == 40)


class Asking(test_step_08.FakeGemini):
    """The real agent and the real tables, but made-up replies. Every change is undone."""

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "results" / "try.json"
        self.run_ = {"name": "try", "chats": [], "results": []}
        self.replace("builtins.print")
        self.drafts = [{"sections": [1], "program": "none", "found": True, "answer": "Vijender teaches them."}]
        self.rows = [{**ROWS[7], "facts": [{"exact": ["Vijender"]}]}, ROWS[26], ROWS[31]]

    def ask(self, rows=None):
        ask_40.ask_all(self.run_, self.path, rows or self.rows)
        return self.run_["results"]

    def test_must_everything_is_saved_and_a_follow_up_goes_on_in_the_same_chat(self):
        before = dashboard.overview()["numbers"]
        first, second, third = self.ask()
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), self.run_)
        self.assertEqual((first["passed"], first["reason"], first["answer"]), (True, "", "Vijender teaches them."))
        self.assertEqual((second["passed"], second["reason"]), (False, "Missing: 11 AM to 4 PM."))
        self.assertEqual((third["passed"], third["reason"]), (False, "It was not refused."))
        self.assertEqual(second["chat"], first["chat"])
        self.assertNotEqual(third["chat"], first["chat"])
        for result in self.run_["results"]:
            self.assertGreater(result["cost_usd"], 0)
            self.assertFalse(result["retried"])
        self.assertAlmostEqual(ask_40.cost_of(self.run_["chats"]), sum(result["cost_usd"] for result in self.run_["results"]), places=9)
        after = dashboard.overview()["numbers"]  # no visitor asked anything
        own = ("other_cost_usd", "total_cost_usd")
        self.assertEqual({name: value for name, value in after.items() if name not in own}, {name: value for name, value in before.items() if name not in own})
        self.assertGreater(after["other_cost_usd"], before["other_cost_usd"])

    def test_must_a_refusal_passes_and_the_retry_is_counted(self):
        self.drafts = [test_step_08.NOT_THERE]
        result, = self.ask([ROWS[31]])
        self.assertEqual((result["passed"], result["retried"], result["answered"]), (True, True, False))
        self.assertIn("not in the 6 sections", result["first_try"])

    def test_must_a_broken_connection_is_no_wrong_answer_and_the_run_goes_on_with_the_same_question(self):
        reply = self.gemini.side_effect
        for status in (401, 403, 429):
            with self.subTest(status):
                self.gemini.side_effect = lambda request: http(status, {"error": {"message": "no"}})
                with mock.patch("gemini.GEMINI_WAITS_SECONDS", ()), self.assertRaises(ask_40.Stopped):
                    self.ask()
                self.assertEqual(self.run_["results"], [])
        self.gemini.side_effect = lambda request: http(403, {"error": {}}) if len(self.run_["results"]) == 1 else reply(request)
        with self.assertRaises(ask_40.Stopped):
            self.ask()
        self.gemini.side_effect = reply
        self.assertEqual([result["number"] for result in self.ask()], [7, 26, 31])
        chat = self.run_["results"][0]["chat"][1]
        self.assertEqual(self.one("select count(*) from messages where conversation_id = %s", chat)[0], 4)  # nothing twice

    def test_must_a_retry_that_gemini_could_not_do_is_asked_again(self):
        self.drafts = [test_step_08.NOT_THERE]
        reply = self.gemini.side_effect
        generate = gemini.generate

        def no_retry(step, *rest, **more):
            if step == "retry":
                raise gemini.Unavailable("busy")
            return generate(step, *rest, **more)

        with mock.patch("gemini.generate", side_effect=no_retry), self.assertRaises(ask_40.Stopped):
            self.ask([ROWS[31]])
        self.assertEqual(self.run_["results"], [])
        self.gemini.side_effect = reply
        self.assertTrue(self.ask([ROWS[31]])[0]["passed"])

    def test_must_a_useless_reply_is_a_wrong_answer(self):
        self.gemini.side_effect = lambda request: http(body={"candidates": []})
        result, = self.ask([ROWS[31]])
        self.assertEqual((result["passed"], result["answer"]), (False, agent.TRY_AGAIN[1]))
        self.assertIn("The agent failed", result["reason"])

    def test_must_it_stops_before_the_limit_of_the_cost(self):
        with mock.patch("ask_40.cost_of", return_value=0.1401), self.assertRaises(ask_40.Stopped):
            self.ask()
        self.assertEqual((self.run_["results"], self.calls), ([], []))

    def test_must_finished_results_are_never_asked_or_written_again(self):
        self.ask()
        text, calls = self.path.read_text(encoding="utf-8"), len(self.calls)
        self.drafts = [test_step_08.NOT_THERE]
        self.ask()
        self.assertEqual((self.path.read_text(encoding="utf-8"), len(self.calls)), (text, calls))

    def test_must_it_waits_until_the_minute_has_room(self):
        now = [1000.0]
        gemini.turns.extend([1000.0 - 50] * 25)
        with mock.patch("time.monotonic", side_effect=lambda: now[0]), mock.patch("time.sleep", side_effect=lambda s: now.__setitem__(0, now[0] + s)):
            ask_40.wait_for_room()
        self.assertAlmostEqual(now[0], 1000 + gemini.MINUTE - 50, delta=1)


class SmallTest(unittest.TestCase):
    """The 10 new questions and their two extra kinds, "off topic" and "two parts"."""

    def grade(self, number, text, answered=True, sources=("a section",)):
        row = next(row for row in ask_small.NEW if row["number"] == number)
        return ask_small.grade(row, text, answered, list(sources), REFUSALS)

    def test_must_the_10_new_questions_are_new_and_their_facts_stand_in_the_document(self):
        self.assertEqual(Counter(row["group"] for row in ask_small.NEW),
                         {"our projects": 3, "similar fact": 3, "off topic": 2, "two parts": 2})
        self.assertFalse({row["question"] for row in ask_small.NEW} & {row["question"] for row in ROWS.values()})
        for row in ask_small.NEW:
            for fact in row.get("facts", []):
                with self.subTest(number=row["number"]):
                    self.assertTrue(any(section.heading.endswith(fact["section"]) and plain(fact["kb"]) in plain(section.text)
                                        for section in all_sections()))
                    self.assertTrue(grader.holds(fact["kb"], fact))

    def test_must_two_parts_need_the_known_one_the_unknown_one_and_the_contact(self):
        known = "The accelerator starts on 18 January 2027."
        missing = "I could not find this in the information I have, and I do not want to guess: whether you get a laptop."
        contact = "Please write to support@alumnx.com."
        self.assertEqual(self.grade(109, f"{known} {missing} {contact}"), "")
        for text in (known, f"{known} {missing}", f"{missing} {contact}", f"{known} Yes, you get a laptop. {contact}",
                     f"{known.replace('18', '19')} {missing} {contact}", REFUSALS["not there"],
                     f"{known} We do not provide laptops. {missing} {contact}",
                     f"{known} {missing.replace('a laptop', 'something')} {contact}"):
            with self.subTest(text=text):
                self.assertNotEqual(self.grade(109, text), "")

    def test_must_off_topic_needs_our_own_text(self):
        self.assertEqual(self.grade(107, REFUSALS["off topic"], None, []), "")
        for text in (REFUSALS["not there"], "Boil the rice first."):
            self.assertNotEqual(self.grade(107, text, None, []), "")


def plain(text):
    return " ".join(text.split())


if __name__ == "__main__":
    unittest.main()
