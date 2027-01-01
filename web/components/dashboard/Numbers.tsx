import Link from "next/link";
import type { ReactNode } from "react";
import type { Overview, Question, Sentiment, TeamRow } from "@/lib/api";
import { clockOrDay, count, day, dollars, many, money, percent } from "@/lib/format";
import { RATINGS, ratingWord, stepWord, topicWord } from "@/lib/words";
import { Bars, type ChartProps, Days, Figure, type Part, type Row } from "./Charts";

const COLOURS = { happy: "var(--blue)", neutral: "var(--grey)", not_happy: "var(--bad)" };
const COST: Part[] = [{ key: "cost_usd", name: "Cost", colour: "var(--blue)" }];
const TOKENS: Part[] = [
  { key: "output_tokens", name: "Written by the AI", colour: "var(--orange)" },
  { key: "input_tokens", name: "Read by the AI", colour: "var(--blue)" },
];
const FIRST_SHOWN = 5; // unanswered questions per topic. The others are one click away
const NO_CHATS = "Nothing to show yet. The first question of a visitor starts this chart.";

export default function Numbers({ overview }: { overview: Overview }) {
  const { numbers, unanswered, sentiment, chats } = overview;
  const topics = overview.topics.map(({ topic, ...row }) => ({ name: topicWord(topic), ...row }));
  const steps = overview.steps.map(({ step, ...row }) => ({ name: stepWord(step), ...row }));
  const more: [string, string][] = [
    ["Our own tests, the set-up and deleted chats", dollars(numbers.other_cost_usd, 4)],
    ["All AI calls together", dollars(numbers.total_cost_usd, 4)],
  ];
  const days = overview.days.map(({ day, ...row }) => ({ name: dayName(day), ...row }));
  return (
    <>
      <FourNumbers numbers={numbers} />
      <Unanswered topics={unanswered} asked={numbers.about_alumnx} />

      <Section title="Topics people ask about" help="The AI gives every question that gets a reply one topic. “Other” means greetings, contact and everything else.">
        <Figure
          title="Number of questions per topic"
          empty={NO_CHATS}
          rows={topics}
          first="Topic"
          columns={[["Questions", (row) => row.questions]]}
        >
          <Bars rows={topics} parts={[{ key: "questions", name: "Questions", colour: "var(--blue)" }]} show={count} />
        </Figure>
      </Section>

      <Section title="Sentiment: how visitors feel about the answers" help="Two separate sources that never change each other.">
        <div className="pair">
          <Mood
            title="Human Provided: what visitors clicked"
            help="Happy, Neutral or Not happy, chosen by the visitor under an answer."
            empty="No visitor has rated an answer yet. The three buttons stand under every answer."
            found={sentiment.human}
          />
          <Mood
            title="AI Evaluated: the mood the AI reads"
            help="Judged from what the visitor writes, also when nobody clicks."
            empty="No ratings yet. The AI rates every new answer by itself."
            found={sentiment.ai}
          />
        </div>
        <p className="agree">
          {sentiment.both ? (
            <>
              <strong>{percent(sentiment.same, sentiment.both)}</strong> Human and AI agree on {count(sentiment.same)} of{" "}
              {many(sentiment.both, "answer")} that {sentiment.both === 1 ? "has" : "have"} both ratings.
            </>
          ) : (
            "How often human and AI agree appears here when an answer has both ratings."
          )}
        </p>
      </Section>

      <Section
        title="Tokens and cost"
        help="The AI reads and writes text in tokens, pieces of about 4 letters, and every token costs money. The charts show only the chats."
      >
        <div className="pair">
          <Usage title="Cost per step of an answer" first="Step" rows={steps} parts={COST} show={money} chart={Bars} more={more} />
          <Usage title="Tokens per step of an answer" first="Step" rows={steps} parts={TOKENS} show={count} chart={Bars} />
          <Usage title="Cost per day" first="Day in India" rows={days} parts={COST} show={money} chart={Days} />
          <Usage title="Tokens per day" first="Day in India" rows={days} parts={TOKENS} show={count} chart={Days} />
        </div>
        {numbers.total_cost_usd > 0 && (
          <p className="all-costs">
            <strong>{dollars(numbers.total_cost_usd, 4)}</strong> All AI calls together: {dollars(numbers.cost_usd, 4)} for the chats
            and {dollars(numbers.other_cost_usd, 4)} for our own tests, the set-up and deleted
            chats.
          </p>
        )}
      </Section>

      <Chats rows={chats} all={numbers.chats} />
    </>
  );
}

function Section({ title, help, children }: { title: string; help?: string; children: ReactNode }) {
  return (
    <section className="card">
      <h2>{title}</h2>
      {help && <p className="help">{help}</p>}
      {children}
    </section>
  );
}

function FourNumbers({ numbers }: { numbers: Overview["numbers"] }) {
  const { chats, questions, without_reply, about_alumnx, answered, cost_per_question } = numbers;
  const tiles = [
    { name: "Chats", value: count(chats), note: "Conversations that visitors started" },
    {
      name: "Questions",
      value: count(questions),
      note: `All messages from visitors${without_reply ? `. ${count(without_reply)} got no reply because of a technical problem` : ""}`,
    },
    {
      name: "Answered from the Knowledge Base",
      value: about_alumnx ? percent(answered, about_alumnx) : "–",
      note: about_alumnx
        ? `${count(answered)} of ${many(about_alumnx, "question")} about Alumnx. Greetings and job searches do not count`
        : "No question about Alumnx yet",
    },
    {
      name: "Average cost per question",
      value: cost_per_question === null ? "–" : money(cost_per_question),
      note: cost_per_question ? `1,000 questions cost about ${dollars(cost_per_question * 1000, 2)}` : "No cost yet",
    },
  ];
  return (
    <dl className="numbers">
      {tiles.map(({ name, value, note }) => (
        <div key={name} className="card">
          <dt>{name}</dt>
          <dd>{value}</dd>
          <dd>{note}</dd>
        </div>
      ))}
    </dl>
  );
}

/** The most useful part: what to write into the Knowledge Base next. */
function Unanswered({ topics, asked }: { topics: Overview["unanswered"]; asked: number }) {
  return (
    <Section
      title="Questions we could not answer"
      help="The answer was not in the Knowledge Base, and the assistant said so. Write these answers into the Knowledge Base next. The topic with the most questions comes first."
    >
      {!topics.length && (
        <p className="empty">
          {asked
            ? "Nothing is missing. The Knowledge Base had an answer to every question about Alumnx so far."
            : "No visitor has asked about Alumnx yet. Questions without an answer will appear here."}
        </p>
      )}
      <ol className="missing">
        {topics.map(({ topic, times, questions }) => (
          <li key={topic}>
            <h3>
              {topicWord(topic)} <span>{many(times, "question")}</span>
            </h3>
            <div>
              <Questions rows={questions.slice(0, FIRST_SHOWN)} />
              {questions.length > FIRST_SHOWN && (
                <details>
                  <summary>
                    Show {questions.length - FIRST_SHOWN} more<span className="hidden"> about {topicWord(topic)}</span>
                  </summary>
                  <Questions rows={questions.slice(FIRST_SHOWN)} />
                </details>
              )}
            </div>
          </li>
        ))}
      </ol>
    </Section>
  );
}

function Questions({ rows }: { rows: Question[] }) {
  return (
    <ul>
      {rows.map(({ text, times, chat_id, asked_at }) => (
        <li key={chat_id + text}>
          <OpenChat id={chat_id}>{text}</OpenChat>
          <span>
            {times > 1 && <b>asked {times} times</b>} <time dateTime={asked_at}>{day(asked_at)}</time>
          </span>
        </li>
      ))}
    </ul>
  );
}

function OpenChat({ id, children }: { id: string; children: ReactNode }) {
  return (
    <Link href={`/dashboard?chat=${id}`} prefetch={false}>
      {children}
    </Link>
  );
}

function Mood({ title, help, empty, found }: { title: string; help: string; empty: string; found: Sentiment | null }) {
  const all = found ? RATINGS.reduce((sum, [value]) => sum + found[value], 0) : 0;
  const rows = found ? RATINGS.map(([value, name]) => ({ name, ratings: found[value], colour: COLOURS[value] })) : [];
  return (
    <Figure
      title={title}
      help={all ? `${help} ${many(all, "rating")}.` : help}
      empty={empty}
      rows={rows}
      first="Rating"
      columns={[["Answers", (row) => row.ratings], ["Share", (row) => percent(Number(row.ratings), all)]]}
    >
      <Bars rows={rows} parts={[{ key: "ratings", name: "Answers", colour: "var(--blue)" }]} show={count} most={all} />
    </Figure>
  );
}

/** "2026-12-31" is a day in India. Read as UTC and written as UTC, it stays the same day everywhere. */
function dayName(date: string) {
  return new Date(date).toLocaleDateString([], { day: "numeric", month: "short", timeZone: "UTC" });
}

type UsageProps = ChartProps & { title: string; first: string; chart: typeof Bars | typeof Days; more?: [string, string][] };

function Usage({ title, first, rows, parts, show, chart: Chart, more }: UsageProps) {
  const columns = parts.map(({ key, name }): [string, (row: Row) => string] => [name, (row) => show(Number(row[key]))]);
  return (
    <Figure title={title} empty={NO_CHATS} rows={rows} first={first} columns={columns} more={more}>
      <Chart rows={rows} parts={parts} show={show} />
    </Figure>
  );
}

function Chats({ rows, all }: { rows: TeamRow[]; all: number }) {
  return (
    <Section title="All chats" help={all > rows.length ? `The newest ${count(rows.length)} of ${count(all)} chats. Click on one to read it.` : "The newest first. Click on one to read it."}>
      {!rows.length && <p className="empty">No chats yet. Every chat of a visitor will appear here.</p>}
      {!!rows.length && (
        <table className="chats">
          <thead>
            <tr>
              <th scope="col">Chat</th>
              <th scope="col">Main topic</th>
              <th scope="col">Human Provided</th>
              <th scope="col">AI Evaluated</th>
              <th scope="col">Cost</th>
              <th scope="col">Last message</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                <th scope="row">
                  <OpenChat id={row.id}>{row.title}</OpenChat>
                </th>
                <td data-name="Main topic">{row.topic ? topicWord(row.topic) : "–"}</td>
                <td data-name="Human Provided">{ratingWord(row.human) ?? "–"}</td>
                <td data-name="AI Evaluated">{ratingWord(row.ai) ?? "–"}</td>
                <td data-name="Cost">{money(row.cost_usd)}</td>
                <td data-name="Last message">{clockOrDay(row.last_message_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Section>
  );
}
