import { Fragment, useEffect, useRef, useState } from "react";
import { count, day, dollars } from "@/lib/format";
import type { Ratings } from "@/lib/ratings";
import type { Talk } from "./Assistant";
import Bubble from "./Bubble";
import Composer from "./Composer";
import Logo from "./Logo";

const EXAMPLES = [
  { topic: "Fees", question: "What does the AI FDE Accelerator cost?" },
  { topic: "Curriculum", question: "What will I learn in the 6 weeks of the accelerator?" },
  { topic: "Talent Hunt", question: "How do I join the FDE Talent Hunt?" },
  { topic: "Careers", question: "What does a Forward Deployed Engineer do?" },
];
const LONG_WAIT_MS = 12_000;

type Props = {
  talk: Talk | null; // null: still loading
  ratings: Ratings;
  onBack: (() => void) | null;
  onSend: (text: string) => void;
  onSendAgain: () => void;
};

export default function Conversation({ talk, ratings, onBack, onSend, onSendAgain }: Props) {
  const end = useRef<HTMLDivElement>(null);
  const messages = talk?.messages ?? [];
  const waiting = !!talk?.waiting;

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [messages.length, waiting, talk?.problem]);

  return (
    <section className="chat" aria-label="Open chat">
      <header className="top">
        {onBack && (
          <button className="back" type="button" aria-label="Back to your chats" onClick={onBack}>
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="m15 5-7 7 7 7" />
            </svg>
          </button>
        )}
        <Logo />
        <div>
          <h1>Alumnx Assistant</h1>
          <p>{waiting ? "typing…" : "AI assistant"}</p>
        </div>
        {!!talk?.total.cost_usd && (
          <p className="total">
            <span>Total</span>
            <strong>{dollars(talk.total.cost_usd, 4)}</strong>
            <span>{count(talk.total.input_tokens + talk.total.output_tokens)} tokens</span>
          </p>
        )}
      </header>

      <div className="messages" role="log" aria-label="Messages" tabIndex={0}>
        {!talk && <p className="quiet">Loading this chat…</p>}
        {talk && !messages.length && <Welcome onAsk={onSend} />}
        {messages.map((message, number) => {
          const today = day(message.created_at);
          const before = messages[number - 1];
          return (
            <Fragment key={message.id}>
              {(!before || day(before.created_at) !== today) && <p className="day">{today}</p>}
              <Bubble message={message} ratings={ratings} />
            </Fragment>
          );
        })}
        {waiting && <Typing />}
        {talk?.problem && (
          <div className="problem" role="alert">
            <p>{talk.problem.message}</p>
            <button type="button" onClick={onSendAgain}>
              Try again
            </button>
          </div>
        )}
        <div ref={end} />
      </div>

      <Composer blocked={!talk || waiting} onSend={onSend} />
    </section>
  );
}

function Welcome({ onAsk }: { onAsk: (question: string) => void }) {
  return (
    <section className="welcome">
      <h2>What would you like to know?</h2>
      <p>
        I answer from the Alumnx Knowledge Base. If something is not in there, I tell you. With your resume I can also find
        jobs for you.
      </p>
      <ul>
        {EXAMPLES.map(({ topic, question }) => (
          <li key={topic}>
            <button type="button" onClick={() => onAsk(question)}>
              <span>{topic}</span>
              {question}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** An answer can take up to a minute, and longer while the backend wakes up. So after a while we say more. */
function Typing() {
  const [long, setLong] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setLong(true), LONG_WAIT_MS);
    return () => clearTimeout(timer);
  }, []);
  return (
    <div className="bubble typing" data-role="assistant">
      <span className="dots" aria-hidden="true">
        <i />
        <i />
        <i />
      </span>
      {long ? "Still working on my answer, one moment…" : "typing…"}
    </div>
  );
}
