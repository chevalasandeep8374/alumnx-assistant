import Link from "next/link";
import { useEffect, useState } from "react";
import { type Tell, type TeamChat, type TeamMessage, keepTrying, readAnyChat } from "@/lib/api";
import { count, many, money } from "@/lib/format";
import { ratingWord } from "@/lib/words";
import Messages from "../Messages";

/** One chat, only to read. */
export default function OneChat({ id, tell }: { id: string; tell: Tell }) {
  const [chat, setChat] = useState<TeamChat | null>(null);
  const [missing, setMissing] = useState(false);

  useEffect(() => {
    const report: Tell = (problem) => (problem?.kind === "missing" ? setMissing(true) : tell(problem));
    return keepTrying((signal) => readAnyChat(id, signal), setChat, report);
  }, [id]);

  return (
    <article className="card one-chat">
      <Link href="/dashboard">Back to the dashboard</Link>
      {!chat && <p className="quiet">{missing ? "This chat does not exist." : "Loading this chat…"}</p>}
      {chat && (
        <>
          <h2>{chat.title}</h2>
          <p className="help">
            {many(chat.messages.filter((message) => message.role === "user").length, "question")}, cost{" "}
            {money(chat.total.cost_usd)}, {count(chat.total.input_tokens + chat.total.output_tokens)} tokens
          </p>
          <div className="transcript">
            <Messages messages={chat.messages} underAnswer={(answer) => <TwoRatings answer={answer} />} />
          </div>
        </>
      )}
    </article>
  );
}

function TwoRatings({ answer }: { answer: TeamMessage }) {
  return (
    <dl className="two-ratings">
      <dt>Human Provided</dt>
      <dd>{ratingWord(answer.rating) ?? "no rating"}</dd>
      <dt>AI Evaluated</dt>
      <dd>{ratingWord(answer.ai_rating) ?? "no rating"}</dd>
    </dl>
  );
}
