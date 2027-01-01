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
export type Job = {
  link: string;
  title: string;
  company: string | null;
  place: string | null;
  experience: string | null;
  reason: string;
  matched_skills: string[];
  missing_skills: string[];
  score: number; // the sum of its four parts
  skills_score: number;
  experience_score: number;
  role_score: number;
  city_score: number;
};
export type Rating = "happy" | "neutral" | "not_happy";
export type Message = {
  id: number | string;
  sent_id?: string | null; // the page gives every visitor's message this id, so the backend never takes it twice
  role: "user" | "assistant";
  text: string;
  created_at: string;
  sources?: string[] | null;
  jobs?: Job[];
  steps?: Step[];
  rating?: Rating | null; // what the visitor chose under this answer
};
export type ChatRow = { id: string; title: string; last_message_at: string };
export type Chat = { id: string; title: string; messages: Message[]; total: Total };
export type Reply = {
  chat_id: string;
  message_id: number;
  answer: string;
  sources: string[];
  jobs: Job[];
  steps: Step[];
  chat_total: Total;
};

/** What the dashboard of the Alumnx team shows. Every number comes from the database. */
export type Sentiment = Record<Rating, number>;
export type Question = { text: string; times: number; chat_id: string; asked_at: string };
export type Usage = { calls: number } & Total;
export type Overview = {
  numbers: {
    chats: number;
    questions: number;
    without_reply: number;
    about_alumnx: number; // the questions that we could check
    answered: number;
    cost_usd: number;
    other_cost_usd: number; // our own tests, the set-up and deleted chats
    total_cost_usd: number; // all AI calls, so the sum of both
    cost_per_question: number | null;
  };
  unanswered: { topic: string; times: number; questions: Question[] }[];
  topics: { topic: string; questions: number }[];
  sentiment: { human: Sentiment | null; ai: Sentiment | null; both: number; same: number };
  steps: ({ step: string } & Usage)[];
  days: ({ day: string } & Usage)[];
  chats: TeamRow[];
};
export type TeamRow = ChatRow & {
  questions: number;
  topic: string | null;
  human: Rating | null;
  ai: Rating | null;
  cost_usd: number;
};
export type TeamMessage = Message & { ai_rating: Rating | null };
export type TeamChat = Chat & { messages: TeamMessage[] };

type Kind = "offline" | "waking" | "missing" | "login" | "refused" | "working";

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
 * Send a message and wait for the answer. The same message can be sent again, because its id stays the same: the backend
 * says that it still works on it, or sends the finished answer.
 */
export function sendMessage({ text, sent_id }: Message, chatId: string | null, tell: Tell) {
  const body = JSON.stringify({ text, sent_id, chat_id: chatId });
  return persistently(() => call<Reply>("messages", { method: "POST", body }), tell);
}

export const readOverview = (signal: AbortSignal) => call<Overview>("dashboard", { signal });

export const readAnyChat = (id: string, signal: AbortSignal) =>
  call<TeamChat>(`dashboard/chats/${encodeURIComponent(id)}`, { signal });

export const logIn = (password: string) =>
  call<unknown>("dashboard/login", { method: "POST", body: JSON.stringify({ password }) });

export const logOut = () => call<unknown>("dashboard/logout", { method: "POST" });

/** Save what the visitor thinks of an answer. "keepalive": it arrives also when the visitor leaves the page at once. */
export function rateAnswer(id: Message["id"], rating: Rating, tell: Tell) {
  const body = JSON.stringify({ rating });
  return persistently(() => call<unknown>(`messages/${id}/rating`, { method: "PUT", body, keepalive: true }), tell);
}

/** Send only the file, without its name. The same file can be sent again, because a new profile replaces the old one. */
export function uploadResume(file: File, signal: AbortSignal, tell: Tell) {
  return persistently(() => call<unknown>("resume", { method: "POST", body: file, headers: FILE, signal }), tell);
}

/**
 * It waits for the cookie, so a reload still finds the chat. We send again by ourselves when the backend was asleep, and
 * when Vercel stopped waiting after 2 minutes.
 */
async function persistently<T>(send: () => Promise<T>, tell: Tell): Promise<T> {
  await hasCookie;
  if (Date.now() - lastReplyAt > ASLEEP_AFTER_MS) await wakeUp(tell);
  let sent = 1;
  while (true) {
    try {
      return await send();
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
const FILE = { "content-type": "application/octet-stream" };
let lastReplyAt = 0;

async function call<T>(path: string, options: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/${path}`, { ...options, headers: { ...HEADERS, ...options.headers } });
  } catch {
    throw offline();
  }
  const body = await response.json().catch(() => null);
  // Our backend explains an error in one text, and a 422 without a text is a broken id. Anything else comes from Vercel
  // or Render.
  const explained = typeof body?.error === "string";
  const ours = response.ok || response.status === 422 || explained;
  if (body === null || !ours) throw waking();
  lastReplyAt = Date.now();
  if (response.ok) return body;
  if (response.status === 401) throw new Problem("login", body.error);
  if (response.status === 404 || !explained) throw new Problem("missing", MISSING);
  throw new Problem(response.status === 409 ? "working" : "refused", body.error, body.chat_id ?? null);
}

const SLOW_AFTER_MS = 5000;
const NEXT_TRY_MS = 3000;
const ASLEEP_AFTER_MS = 14 * 60_000; // the free backend goes to sleep after 15 quiet minutes
const AWAKE_WITHIN_MS = 2 * 60_000; // it needs about one minute. After two, something else is wrong
const MOST_TIMES_SENT = 4;

export type Tell = (problem: Problem | null) => void;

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
      if (problem.kind !== "missing" && problem.kind !== "login") timer = setTimeout(attempt, NEXT_TRY_MS);
    }
  }

  attempt();
  return () => {
    stop.abort();
    clearTimeout(timer);
  };
}
