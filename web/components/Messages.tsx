import { Fragment, type ReactNode } from "react";
import type { Message } from "@/lib/api";
import { day } from "@/lib/format";
import Bubble from "./Bubble";

type Props<M extends Message> = { messages: M[]; underAnswer: (answer: M) => ReactNode };

/** All messages of a chat, with the day above the first message of each day. */
export default function Messages<M extends Message>({ messages, underAnswer }: Props<M>) {
  return messages.map((message, number) => {
    const today = day(message.created_at);
    const before = messages[number - 1];
    return (
      <Fragment key={message.id}>
        {(!before || day(before.created_at) !== today) && <p className="day">{today}</p>}
        <Bubble message={message}>{message.role === "assistant" && underAnswer(message)}</Bubble>
      </Fragment>
    );
  });
}
