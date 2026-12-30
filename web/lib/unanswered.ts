/** The question of each chat that has no answer yet. This browser tab remembers it, so a reload never loses it. */

import type { Message } from "./api";

const NAME = "unanswered";

export function unanswered(chat: string): Message | undefined {
  return all()[chat];
}

export function remember(chat: string, question: Message) {
  save({ ...all(), [chat]: question });
}

export function forget(chat: string) {
  const { [chat]: _, ...rest } = all();
  save(rest);
}

// A browser that blocks all cookies also forbids this storage. Then everything works except the reload.
function all(): Record<string, Message> {
  try {
    return JSON.parse(sessionStorage.getItem(NAME) ?? "{}");
  } catch {
    return {};
  }
}

function save(questions: Record<string, Message>) {
  try {
    sessionStorage.setItem(NAME, JSON.stringify(questions));
  } catch {}
}
