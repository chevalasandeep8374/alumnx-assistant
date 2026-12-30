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
const NO_ANSWER = "The assistant does not answer at the moment. We keep trying.";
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
 * The same message can be sent again, because its id stays the same. So we send it again by ourselves when the backend
 * was asleep, and when Vercel stopped waiting after 2 minutes. Then the backend says that it still works on it, or
 * sends the finished answer.
 */
export async function sendMessage({ text, sent_id }: Message, chatId: string | null, tell: Tell): Promise<Reply> {
  await hasCookie;
  if (Date.now() - lastReplyAt > ASLEEP_AFTER_MS) await wakeUp(tell);
  const body = JSON.stringify({ text, sent_id, chat_id: chatId });
  let sent = 1;
  while (true) {
    try {
      return await call<Reply>("messages", { method: "POST", body });
    } catch (error) {
      const { kind } = error as Problem;
      if (kind === "working") await new Promise((done) => setTimeout(done, NEXT_TRY_MS));
      else if (kind === "waking" && sent++ < MOST_TIMES_SENT) await wakeUp(tell);
      else throw error;
    }
  }
}

/** Wait until the backend answers. Asking for its health costs nothing. */
function wakeUp(tell: Tell) {
  return new Promise<void>((done) => keepTrying((signal) => call("health", { signal }), () => done(), tell));
}

/** crypto.randomUUID() does not exist on a page without https, for example on a phone that opens the laptop's address. */
export function newId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  const digits = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return digits.replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/, "$1-$2-$3-$4-$5");
}

const HEADERS = { accept: "application/json", "content-type": "application/json" };
let lastReplyAt = 0;

async function call<T>(path: string, options: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/${path}`, { ...options, headers: HEADERS });
  } catch {
    throw offline();
  }
  const body = await response.json().catch(() => null);
  // Our backend explains an error in one text, and 422 is a broken id. Anything else comes from Vercel or Render.
  const ours = response.ok || response.status === 422 || typeof body?.error === "string";
  if (body === null || !ours) throw waking();
  lastReplyAt = Date.now();
  if (response.ok) return body;
  if (response.status === 404 || response.status === 422) throw new Problem("missing", MISSING);
  throw new Problem(response.status === 409 ? "working" : "refused", body.error, body.chat_id ?? null);
}

const SLOW_AFTER_MS = 5000;
const NEXT_TRY_MS = 3000;
const ASLEEP_AFTER_MS = 14 * 60_000; // the free backend goes to sleep after 15 quiet minutes
const AWAKE_WITHIN_MS = 2 * 60_000; // it needs about one minute. After two, something else is wrong
const MOST_TIMES_SENT = 4;

type Tell = (problem: Problem | null) => void;

/**
 * Load something, and try again until it works. "tell" gets the problem, or null when it is over.
 * Returns a function that stops everything, also the call itself: its late reply could bring another cookie.
 */
export function keepTrying<T>(
  load: (signal: AbortSignal) => Promise<T>,
  done: (result: T) => void,
  tell: Tell,
) {
  let timer: ReturnType<typeof setTimeout>;
  const stop = new AbortController();
  const started = Date.now();
  const noReply = () => (Date.now() - started < AWAKE_WITHIN_MS ? waking() : new Problem("waking", NO_ANSWER));

  async function attempt() {
    timer = setTimeout(() => tell(noReply()), SLOW_AFTER_MS);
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
      tell(problem.kind === "waking" ? noReply() : problem);
      if (problem.kind !== "missing") timer = setTimeout(attempt, NEXT_TRY_MS);
    }
  }

  attempt();
  return () => {
    stop.abort();
    clearTimeout(timer);
  };
}
