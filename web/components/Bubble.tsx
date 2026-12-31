import type { ReactNode } from "react";
import type { Message, Step } from "@/lib/api";
import { clock, count, dollars, shortSources } from "@/lib/format";
import Jobs from "./Jobs";

const REST = String.raw`[^\s<>"]*[^\s<>".,;:!?')\]*]`; // a full stop after a link does not belong to it
const EMAIL = String.raw`[\w.+-]+@[\w-]+(?:\.[\w-]+)+`;
const SITE = String.raw`\b(?:[a-z0-9-]+\.)+(?:com|in|org|ai|io|net|me)\b(?:/${REST})?`; // alumnx.com/jobs
const ADDRESS = new RegExp(`(https?://${REST}|${EMAIL}|${SITE})`);

/** One message. "children" stand below it: the buttons in the chat, or the ratings in the dashboard. */
export default function Bubble({ message, children }: { message: Message; children?: ReactNode }) {
  const answer = message.role === "assistant";
  return (
    <div className="bubble" data-role={message.role}>
      <p className="text">
        <span className="hidden">{answer ? "Assistant: " : "You: "}</span>
        {answer ? withLinks(message.text) : message.text}
      </p>
      {!!message.jobs?.length && <Jobs jobs={message.jobs} />}
      <div className="foot">
        {!!message.sources?.length && <p className="sources">Sources: {shortSources(message.sources).join(" · ")}</p>}
        <time dateTime={message.created_at}>{clock(message.created_at)}</time>
      </div>
      {!!message.steps?.length && <Details steps={message.steps} />}
      {children}
    </div>
  );
}

/** The text stays text: React writes every part as plain characters, and only web and email addresses become links. */
function withLinks(text: string) {
  return text.split(ADDRESS).map((part, number) => {
    if (number % 2 === 0) return part; // split() puts the addresses at the odd places
    const start = part.includes("://") ? "" : part.includes("@") ? "mailto:" : "https://";
    return (
      <a key={number} href={start + part} target="_blank" rel="noopener noreferrer">
        {part}
      </a>
    );
  });
}

function Details({ steps }: { steps: Step[] }) {
  const sum = (name: "input_tokens" | "output_tokens" | "cost_usd") => steps.reduce((all, step) => all + step[name], 0);
  return (
    <details onToggle={(event) => event.currentTarget.scrollIntoView({ block: "nearest" })}>
      <summary>Details</summary>
      <table>
        <thead>
          <tr>
            <th scope="col">Step</th>
            <th scope="col">Tokens in</th>
            <th scope="col">Tokens out</th>
            <th scope="col">Cost</th>
          </tr>
        </thead>
        <tbody>
          {steps.map((step, number) => (
            <tr key={number}>
              <th scope="row">
                {step.step}
                <small>
                  {step.model}, {(step.ms / 1000).toFixed(1)} s
                </small>
              </th>
              <td>{count(step.input_tokens)}</td>
              <td>{count(step.output_tokens)}</td>
              <td>{dollars(step.cost_usd)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <th scope="row">Total</th>
            <td>{count(sum("input_tokens"))}</td>
            <td>{count(sum("output_tokens"))}</td>
            <td>{dollars(sum("cost_usd"))}</td>
          </tr>
        </tfoot>
      </table>
    </details>
  );
}
