"""Step 3 checks: the database.

They run on the real database, but every test undoes its own changes, so no made-up row stays behind.
"""

import sys
import unittest
from pathlib import Path
from uuid import uuid4

from psycopg import errors

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import create_tables  # noqa: E402
import database  # noqa: E402

COLUMNS = {
    "visitors": {"id"},
    "conversations": {"id", "visitor_id", "title", "summary", "last_message_at", "summarized_until", "is_test"},
    "messages": {"id", "conversation_id", "role", "text", "topic", "answered", "sources", "created_at",
                 "sent_id", "answer_to"},
    "kb_sections": {"id", "version", "position", "heading", "text", "embedding", "keywords"},
    "profiles": {"visitor_id", "skills", "years", "level", "roles", "city", "updated_at"},
    "job_needs": {"link", "must_have_skills", "nice_to_have_skills", "min_years", "level", "roles", "city", "read_at",
                  "work"},
    "job_matches": {"id", "message_id", "job_link", "title", "score", "skills_score", "experience_score",
                    "role_score", "city_score", "missing_skills", "company", "place", "experience", "matched_skills",
                    "reason"},
    "resume_readings": {"fingerprint", "skills", "years", "level", "roles", "city", "read_at"},
    "model_calls": {"id", "conversation_id", "message_id", "step", "model", "input_tokens", "cached_tokens",
                    "output_tokens", "cost_usd", "ms", "created_at", "visitor_id"},
    "feedback": {"id", "message_id", "source", "rating", "confidence", "created_at"},
}
LINK = "https://example.invalid/job"
MATCH = {"message_id": None, "job_link": LINK, "title": "Tester", "score": 80, "skills_score": 80,
         "experience_score": 80, "role_score": 80, "city_score": 80}
START = """
    with visitor as (insert into visitors values (%s)),
         chat as (insert into conversations (id, visitor_id) values (%s, %s))
    insert into messages (conversation_id, role, text) values (%s, 'assistant', 'Hi') returning id
"""
CALL = {"step": "test", "model": "test", "input_tokens": 1, "output_tokens": 1, "cost_usd": 0.0000068, "ms": 1}


class Step03(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.connection = database.connect()

    @classmethod
    def tearDownClass(cls):
        cls.connection.close()

    def setUp(self):
        self.visitor, self.chat = uuid4(), uuid4()
        self.message = self.connection.execute(START, [self.visitor, self.chat, self.visitor, self.chat]).fetchone()[0]

    def tearDown(self):
        self.connection.rollback()

    def add(self, table, row, returning):
        names = ", ".join(row)
        marks = ", ".join(["%s"] * len(row))
        values = f"({names}) values ({marks})" if row else "default values"
        query = f"insert into {table} {values} returning {returning}"
        return self.connection.execute(query, list(row.values())).fetchone()[0]

    def count(self, table, where, value):
        return self.connection.execute(f"select count(*) from {table} where {where} = %s", [value]).fetchone()[0]

    def refuse(self, error, table, row):
        with self.subTest(table=table, row=row), self.assertRaises(error), self.connection.transaction():
            self.add(table, row, "1")

    def section(self, numbers=768, position=0):
        return {"version": "test-version", "position": position, "heading": "Fees", "text": "Courses cost money",
                "embedding": str([0.5] * numbers)}

    def test_tables_have_the_planned_columns(self):
        rows = self.connection.execute(
            "select table_name, column_name from information_schema.columns where table_schema = 'public'"
        ).fetchall()
        found = {table: {column for name, column in rows if name == table} for table in COLUMNS}
        self.assertEqual(found, COLUMNS)

    def test_must_running_twice_keeps_data(self):
        create_tables.create_tables(self.connection)
        create_tables.create_tables(self.connection)
        self.assertEqual(self.count("messages", "id", self.message), 1)

    def test_must_wrong_values_are_refused(self):
        feedback = {"message_id": self.message, "source": "human", "rating": "happy"}
        match = {**MATCH, "message_id": self.message}
        self.refuse(errors.CheckViolation, "feedback", {**feedback, "rating": "angry"})
        self.refuse(errors.CheckViolation, "feedback", {**feedback, "source": "robot"})
        self.refuse(errors.CheckViolation, "feedback", {**feedback, "confidence": 0.9})
        self.refuse(errors.CheckViolation, "feedback", {**feedback, "source": "ai"})
        self.refuse(errors.CheckViolation, "feedback", {**feedback, "source": "ai", "confidence": 1.5})
        for name in ("score", "skills_score", "experience_score", "role_score", "city_score"):
            self.refuse(errors.CheckViolation, "job_matches", {**match, name: 120})
            self.refuse(errors.CheckViolation, "job_matches", {**match, name: -1})
        self.refuse(errors.CheckViolation, "job_matches", {**match, "job_link": "javascript:alert(1)"})
        self.refuse(errors.CheckViolation, "messages", {"conversation_id": self.chat, "role": "system", "text": "x"})
        self.refuse(errors.CheckViolation, "profiles", {"visitor_id": self.visitor, "years": -1})
        self.refuse(errors.CheckViolation, "profiles", {"visitor_id": self.visitor, "level": "wizard"})
        self.refuse(errors.CheckViolation, "job_needs", {"link": "not a link"})
        for name in ("input_tokens", "output_tokens", "cost_usd", "ms"):
            self.refuse(errors.CheckViolation, "model_calls", {**CALL, name: -1})
        self.refuse(errors.DataException, "kb_sections", self.section(numbers=767))

    def test_right_values_are_accepted(self):
        self.add("job_matches", {**MATCH, "message_id": self.message, "score": 100}, "id")
        self.add("job_needs", {"link": LINK, "must_have_skills": ["Python"]}, "link")
        self.add("profiles", {"visitor_id": self.visitor, "years": 2.5, "level": "junior"}, "visitor_id")
        cost = self.add("model_calls", CALL, "cost_usd")
        self.assertEqual(float(cost), 0.0000068)

    def test_must_one_human_and_one_ai_row_per_answer(self):
        human = {"message_id": self.message, "source": "human", "rating": "happy"}
        ai = {"message_id": self.message, "source": "ai", "rating": "not_happy", "confidence": 0.7}
        self.add("feedback", human, "id")
        self.add("feedback", ai, "id")
        self.assertEqual(self.count("feedback", "message_id", self.message), 2)
        self.refuse(errors.UniqueViolation, "feedback", human)
        self.refuse(errors.UniqueViolation, "feedback", ai)

    def test_must_one_profile_per_visitor(self):
        self.add("profiles", {"visitor_id": self.visitor}, "visitor_id")
        self.refuse(errors.UniqueViolation, "profiles", {"visitor_id": self.visitor})

    def test_must_deleting_a_visitor_keeps_only_the_cost(self):
        self.add("profiles", {"visitor_id": self.visitor}, "visitor_id")
        self.add("feedback", {"message_id": self.message, "source": "human", "rating": "happy"}, "id")
        self.add("job_matches", {**MATCH, "message_id": self.message}, "id")
        call = self.add("model_calls", {**CALL, "conversation_id": self.chat, "message_id": self.message}, "id")
        self.connection.execute("delete from visitors where id = %s", [self.visitor])
        for table, where, value in (
            ("conversations", "id", self.chat),
            ("messages", "id", self.message),
            ("profiles", "visitor_id", self.visitor),
            ("feedback", "message_id", self.message),
            ("job_matches", "message_id", self.message),
        ):
            with self.subTest(table=table):
                self.assertEqual(self.count(table, where, value), 0)
        kept = self.connection.execute(
            "select conversation_id, message_id, cost_usd from model_calls where id = %s", [call]
        ).fetchone()
        self.assertEqual((kept[0], kept[1], float(kept[2])), (None, None, 0.0000068))

    def test_search_by_keyword_and_by_vector(self):
        first = self.add("kb_sections", self.section(), "id")
        found = self.connection.execute(
            "select id from kb_sections where version = 'test-version' and keywords @@ to_tsquery('english', 'course')"
        ).fetchall()
        self.assertEqual(found, [(first,)])
        distance = self.connection.execute(
            "select embedding <=> %s::vector from kb_sections where id = %s", [str([0.5] * 768), first]
        ).fetchone()[0]
        self.assertAlmostEqual(distance, 0, places=5)
        self.refuse(errors.UniqueViolation, "kb_sections", self.section())

    def test_must_every_table_has_row_security_and_no_policy(self):
        tables = self.connection.execute(create_tables.TABLES).fetchall()
        self.assertEqual(sorted(name for name, _ in tables), sorted(COLUMNS))
        self.assertEqual([name for name, protected in tables if not protected], [])
        policies = self.connection.execute("select count(*) from pg_policies where schemaname = 'public'").fetchone()
        self.assertEqual(policies[0], 0)

    def test_must_public_roles_have_no_access_to_any_table(self):
        granted = self.connection.execute(
            """
            select role, relname, action from pg_class,
                unnest(array['anon', 'authenticated']) role,
                unnest(array['select', 'insert', 'update', 'delete']) action
            where relnamespace = 'public'::regnamespace and relkind = 'r' and has_table_privilege(role, oid, action)
            """
        ).fetchall()
        self.assertEqual(granted, [])

    def test_must_public_roles_see_and_write_nothing(self):
        self.add("kb_sections", self.section(), "id")
        self.add("profiles", {"visitor_id": self.visitor}, "visitor_id")
        self.add("job_needs", {"link": LINK}, "link")
        self.add("job_matches", {**MATCH, "message_id": self.message}, "id")
        self.add("model_calls", CALL, "id")
        self.add("resume_readings", {"fingerprint": "test", "skills": [], "roles": []}, "fingerprint")
        self.add("feedback", {"message_id": self.message, "source": "human", "rating": "happy"}, "id")
        count_all = "select " + ", ".join(f"(select count(*) from {table})" for table in COLUMNS)
        self.assertNotIn(0, self.connection.execute(count_all).fetchone())
        # Even if someone grants access by mistake, row level security alone must hide every row.
        self.connection.execute("grant select, insert on all tables in schema public to anon, authenticated")
        for role in ("anon", "authenticated"):
            with self.subTest(role=role):
                self.connection.execute(f"set local role {role}")
                self.assertEqual(set(self.connection.execute(count_all).fetchone()), {0})
                with self.assertRaises(errors.InsufficientPrivilege), self.connection.transaction():
                    self.connection.execute("insert into visitors default values")
                self.connection.execute("reset role")


if __name__ == "__main__":
    unittest.main()
