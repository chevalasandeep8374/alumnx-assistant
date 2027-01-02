# Alumnx Assistant

## The problem

People ask Alumnx AI Labs about fees, dates and jobs at any hour, and one wrong fee or an unfitting job costs trust. The team cannot answer every message at once, and it does not see which questions stay open.

This assistant answers only from the Alumnx Knowledge Base, finds real jobs for a resume, and shows the team what people ask and what each answer costs.

## Try it

- **Chat:** https://alumnx-assistant-three.vercel.app. The free server sleeps when unused, so the first answer can take a minute.
- **Try:** ask for the fee, ask something that Alumnx never published, then upload the made-up resume [made_up_fresher.docx](tests/resumes/made_up_fresher.docx).
- **Dashboard:** https://alumnx-assistant-three.vercel.app/dashboard, behind a login. This repository is public, so the password is not in it. The judges get it from me.

## How it works

![The way of one message through the assistant](docs/0-complete-architecture.png)

1. **Guard:** plain code stops too long or too many messages before they cost anything.
2. **Load memory:** the last 6 messages and a short summary of the older ones.
3. **Understand:** one AI call names intent, topic and mood.
4. **Route:** plain code picks the lane: a question about Alumnx, jobs, or a ready reply.
5. **Write:** the AI gets the 6 best sections, quotes the words that answer the question, then writes.
6. **Check:** plain code looks for every quote, number, date and link in those sections. If one is missing, the AI tries once more with the whole Knowledge Base. After that comes an honest refusal with the Alumnx contact.
7. **Reply and record:** the answer, its sources, and the cost of every step.

For a resume, the AI reads the skills and the jobs. Plain code gives the score and copies the links.

## Decisions

| I chose | Why | What I gave up |
|---|---|---|
| AI reads and writes, plain code decides | The same resume gets the same score, and nobody can talk the AI into a better price or rank | More code to maintain |
| Quote first, then check, then one retry | An invented fee is worse than no answer | Questions without an answer need a second, slower try |
| One small model for every step | Cheap, and only one model to test | A stronger model for hard questions |
| 6 sections, found by meaning and by words | Fewer tokens, and rare names are still found | Sometimes only the retry finds the answer |
| One PostgreSQL database for chats, vectors and costs | One system, and the dashboard counts the real rows | The extra features of a vector database |
| Free hosting | No fixed cost | The server sleeps, so the first visitor waits |

## Test results

The test has 40 questions, also in Hinglish and with spelling mistakes, and two try to break the rules. Plain code decides if an answer is right. Questions and grader were in Git before the first run and never changed.

| Run | Known | Follow-ups | Unknown, refused | Score | Average cost per question |
|---|---:|---:|---:|---:|---:|
| [First](tests/results_40/first.json) | 23 of 25 | 5 of 5 | 7 of 10 | **35 of 40** | 0.0014 USD |
| [Second, after the fix](tests/results_40/second.json) | 24 of 25 | 5 of 5 | 10 of 10 | **39 of 40** | 0.0018 USD |
| [Third, nothing changed](tests/results_40/third.json) | 24 of 25 | 5 of 5 | 10 of 10 | **39 of 40** | 0.0017 USD |

What I fixed after the first run:

- **It did not know Alumnx's own projects.** Questions about the vet clinic, the trading system and the drone were called off topic. Now the AI sees the headings of the Knowledge Base before it decides.
- **It took a similar fact for an answer.** Asked for recordings of missed classes, it offered other videos. Now it must quote words that say exactly what was asked, and plain code checks the quote.

The fix was made after seeing these questions, so new questions could score lower.

## Cost

One question cost **0.0017 USD** on average in the third run, including its 9 second tries. So 1,000 questions cost about 1.74 USD. Job searches are not in this number.

## Secrets and resumes

- Keys, the secret jobs link and the dashboard password are only in the settings of the hosts and in a local file that Git ignores.
- A resume is read in memory. The file is never saved or logged. Only skills, years, level, roles and city are kept.
- Name, email, phone and links are removed before the AI reads the rest. The page tells visitors that the Talent Hunt organisers can read that rest.
- Text from visitors, resumes and job posts is data. It cannot change the rules of the assistant.
- The jobs portal also has a tool that posts jobs. The code can only call the two search tools.

## Known limits

- **Question 18 failed in both later runs.** The answer is right, but leaves out one detail that the test asks for, such as the word PDF.
- **The ranking of jobs is not perfect.** It compares the names of skills and the years, but it does not know how well somebody knows a skill. What a short post does not name is counted as unknown.
- **The model has an end date.** Google can switch off `gemini-3.1-flash-lite` from 7 May 2027. A new model needs the 40 questions again.
- **The AI budget is 0.55 USD a month.** When it is used up, the visitor reads this and gets the Alumnx contact.
- **Not all private details are removed.** A street address or a date of birth stays in the text that the AI reads.
- **The check finds wrong facts, not every wrong sentence.** It compares facts and quotes, not the meaning.
- **A new version of the Knowledge Base must be loaded by hand.**

## How to run it

You need Python 3.12 and Node.js 24. The commands are for Windows, from the project folder. On Mac or Linux, write `backend/.venv/bin/python`, `npm` and `cp` instead of `backend\.venv\Scripts\python`, `npm.cmd` and `copy`.

**Only the page, with made-up replies.** No account, no key, no cost. Use two terminals:

```
npm.cmd --prefix web ci
node web/tests/backend.mjs
```

```
npm.cmd --prefix web run dev
```

Open http://localhost:3000. Stop the made-up backend before you start the real one.

**The real assistant.** You need a PostgreSQL database with pgvector (I use Supabase), a Gemini key and the Alumnx jobs link.

```
python -m venv backend\.venv
backend\.venv\Scripts\python -m pip install -r backend/requirements.txt -c backend/constraints.txt
copy backend\.env.example backend\.env
```

Fill in `backend\.env`. Also write `ALLOW_REAL_AI=true` there, because loading the Knowledge Base and every answer need the real AI. Then:

```
backend\.venv\Scripts\python backend\create_tables.py
backend\.venv\Scripts\python backend\load_knowledge.py
backend\.venv\Scripts\python -m uvicorn main:app --app-dir backend
```

Start the page in a second terminal, as above.

**What costs Gemini credits:** loading the Knowledge Base (only when the document is new), every question, every new resume or job, and `tests\ask_40.py` (about 0.07 USD). On your own computer all of them are switched off until you write `ALLOW_REAL_AI=true` in `backend\.env`. Everything else is free.

**Tests without credits.** Many of them need the database:

```
backend\.venv\Scripts\python -m unittest discover tests
npm.cmd --prefix web test
```

## How I used AI tools

I built this with Claude Code, the coding assistant of Anthropic. It wrote most of the code, the tests, the 40 questions, the diagram and the first version of this text. I worked in 17 steps, gave the rules and the checks for each step, chose between the ways it offered, approved the 40 questions before the run, and sent it back when a check failed. The result of every step is in [PROGRESS.md](PROGRESS.md), and the rules are in [CLAUDE.md](CLAUDE.md). Inside the assistant, only Google's Gemini is used.
