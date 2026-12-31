import { useRef, useState } from "react";
import { type Message, type Rating, type Tell, rateAnswer } from "./api";

type Choice = { rating: Rating | null; failed: boolean };

/**
 * What the visitor chose since the page opened. It stands beside the chats and not inside them, because a new answer
 * replaces its chat, and the choice of a moment ago would be lost.
 */
export function useRatings(tell: Tell) {
  const [choices, setChoices] = useState<Record<string, Choice>>({});
  const wanted = useRef(new Map<Message["id"], Rating>()); // the last click on every answer that is being saved now

  const choiceOf = (message: Message): Choice => choices[message.id] ?? { rating: message.rating ?? null, failed: false };
  const mark = (id: Message["id"], choice: Choice) => setChoices((all) => ({ ...all, [id]: choice }));

  /** Mark the choice at once and save it. Two clicks are saved one after the other, so the last one always wins. */
  async function rate(message: Message, rating: Rating) {
    const { id } = message;
    let { rating: saved } = choiceOf(message);
    mark(id, { rating, failed: false });
    const busy = wanted.current.has(id);
    wanted.current.set(id, rating);
    if (busy) return; // the loop below also saves this one
    try {
      while (saved !== wanted.current.get(id)) {
        const next: Rating = wanted.current.get(id)!;
        await rateAnswer(id, next, tell);
        saved = next;
      }
    } catch {
      mark(id, { rating: saved, failed: true });
    }
    wanted.current.delete(id);
  }

  return { choiceOf, rate };
}

export type Ratings = ReturnType<typeof useRatings>;
