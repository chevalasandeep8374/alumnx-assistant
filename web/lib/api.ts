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
  sent_id?: string | null; // the page gives every visitor's message this id, so the backend never takes it twice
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
  chat_total: Total;
};

type Kind = "offline" | "waking" | "missing" | "refused" | "working";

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

let cookieIsHere = () => {};
const hasCookie = new Promise<void>((done) => (cookieIsHere = done));

/** The page asks this first. The reply gives a new visitor the cookie. */
export async function listChats(signal?: AbortSignal) {
  const chats = await call<ChatRow[]>("chats", { signal });
  cookieIsHere();
  return chats;
}

export const readChat = (id: string, signal: AbortSignal) => call<Chat>(`chats/${encodeURIComponent(id)}`, { signal });

/**
 * Send a message and wait for the answer. It waits for the cookie, so a reload still finds the chat.
 * The same message can be sent again. While the backend still works on it, we ask again a little later.
 */
export async function sendMessage({ text, sent_id }: Message, chatId: string | null): Promise<Reply> {
  await hasCookie;
  const body = JSON.stringify({ text, sent_id, chat_id: chatId });
  while (true) {
    try {
      return await call<Reply>("messages", { method: "POST", headers: { "content-type": "application/json" }, body });
    } catch (error) {
      if ((error as Problem).kind !== "working") throw error;
      await new Promise((done) => setTimeout(done, NEXT_TRY_MS));
    }
  }
}

/** crypto.randomUUID() does not exist on a page without https, for example on a phone that opens the laptop's address. */
export function newId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  const digits = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return digits.replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/, "$1-$2-$3-$4-$5");
}

async function call<T>(path: string, options: RequestInit): Promise<T> {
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
  throw new Problem(response.status === 409 ? "working" : "refused", body.error ?? WAKING, body.chat_id ?? null);
}

const SLOW_AFTER_MS = 5000;
const NEXT_TRY_MS = 3000;

/**
 * Load something, and try again until it works. "tell" gets the problem, or null when it is over.
 * Returns a function that stops everything, also the call itself: its late reply could bring another cookie.
 */
export function keepTrying<T>(
  load: (signal: AbortSignal) => Promise<T>,
  done: (result: T) => void,
  tell: (problem: Problem | null) => void,
) {
  let timer: ReturnType<typeof setTimeout>;
  const stop = new AbortController();

  async function attempt() {
    timer = setTimeout(() => tell(waking()), SLOW_AFTER_MS);
    try {
      const result = await load(stop.signal);
      clearTimeout(timer);
      if (stop.signal.aborted) return;
      tell(null);
      done(result);
    } catch (error) {
      clearTimeout(timer);
      if (stop.signal.aborted) return;
      const problem = error as Problem;
      tell(problem);
      if (problem.kind !== "missing") timer = setTimeout(attempt, NEXT_TRY_MS);
    }
  }

  attempt();
  return () => {
    stop.abort();
    clearTimeout(timer);
  };
}
