/** All calls to the backend, and one kind of error for everything that can go wrong. */

export type Step = {
  step: string;
  model: string;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  ms: number;
};
export type Total = { input_tokens: number; output_tokens: number; cost_usd: number };
export type Message = {
  id: number | string;
  role: "user" | "assistant";
  text: string;
  created_at: string;
  sources?: string[] | null;
  steps?: Step[];
};
export type ChatRow = { id: string; title: string; last_message_at: string };
export type Chat = { id: string; title: string; messages: Message[]; total: Total };
export type Reply = {
  chat_id: string;
  message_id: number;
  answer: string;
  sources: string[];
  steps: Step[];
  total: Total;
};

type Kind = "offline" | "waking" | "missing" | "refused";

const OFFLINE = "No connection. Please check your internet.";
const WAKING = "The assistant is waking up. This can take up to a minute.";
const MISSING = "This chat does not exist. You can start a new one.";

/** The message is written for the visitor. */
export class Problem extends Error {
  constructor(
    readonly kind: Kind,
    message: string,
    readonly chatId: string | null = null,
  ) {
    super(message);
  }
}

export const offline = () => new Problem("offline", OFFLINE);
export const waking = () => new Problem("waking", WAKING);

export const listChats = () => call<ChatRow[]>("chats");
export const readChat = (id: string) => call<Chat>(`chats/${encodeURIComponent(id)}`);
export const sendMessage = (text: string, chatId: string | null) =>
  call<Reply>("messages", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ text, chat_id: chatId }),
  });

async function call<T>(path: string, options?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/${path}`, options);
  } catch {
    throw offline();
  }
  const body = await response.json().catch(() => null);
  // Our backend always answers in JSON. Anything else comes from the servers in front of it, while it still sleeps.
  if (body === null) throw waking();
  if (response.ok) return body;
  if (response.status === 404 || response.status === 422) throw new Problem("missing", MISSING);
  throw new Problem("refused", body.error ?? WAKING, body.chat_id ?? null);
}

const SLOW_AFTER_MS = 5000;
const NEXT_TRY_MS = 3000;

/**
 * Load something, and try again until it works. "tell" gets the problem, or null when it is over.
 * When "done" returns true, the result was not final, so we ask again. Returns a function that stops everything.
 */
export function keepTrying<T>(
  load: () => Promise<T>,
  done: (result: T) => boolean | void,
  tell: (problem: Problem | null) => void,
) {
  let timer: ReturnType<typeof setTimeout>;
  let stopped = false;

  async function attempt() {
    timer = setTimeout(() => tell(waking()), SLOW_AFTER_MS);
    let again: boolean | void = false;
    try {
      const result = await load();
      if (stopped) return;
      tell(null);
      again = done(result);
    } catch (error) {
      if (stopped) return;
      const problem = error as Problem;
      tell(problem);
      again = problem.kind !== "missing";
    } finally {
      clearTimeout(timer);
    }
    if (again) timer = setTimeout(attempt, NEXT_TRY_MS);
  }

  attempt();
  return () => {
    stopped = true;
    clearTimeout(timer);
  };
}
