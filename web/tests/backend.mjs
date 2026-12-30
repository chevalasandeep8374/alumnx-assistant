// A made-up backend with the same addresses and replies as backend/main.py. The text of a message chooses what happens.
import { createServer } from "node:http";
import { randomUUID } from "node:crypto";

const ANSWERS = {
  html: '<img src=x onerror="window.hacked = true"><b>bold</b> <script>window.hacked = true</script>',
  links: "See https://alumnx.com/jobs?a=1. Register at alumnx.com/fde-talent-hunt, or write to support@alumnx.com.",
};
const SOURCES = ["3. Our programs and curriculum > 3.1 AI FDE Accelerator > The two plans", "3. Our programs and curriculum"];
const STEPS = [
  { step: "understand", model: "gemini-decision-2", input_tokens: 1700, output_tokens: 0, cost_usd: 0.00017, ms: 900 },
  { step: "complete question", model: "gemini-3.5-flash-lite", input_tokens: 230, output_tokens: 10, cost_usd: 0.000094, ms: 1200 },
  { step: "write", model: "gemini-3.5-flash-lite", input_tokens: 1900, output_tokens: 80, cost_usd: 0.00077, ms: 2100 },
];
const visitors = new Map(); // the cookie -> the chats of this visitor
const inWork = new Set(); // the sent_id of every message that gets its answer now
let messageId = 0;

const total = (steps) => ({
  input_tokens: steps.reduce((sum, step) => sum + step.input_tokens, 0),
  output_tokens: steps.reduce((sum, step) => sum + step.output_tokens, 0),
  cost_usd: steps.reduce((sum, step) => sum + step.cost_usd, 0),
});
const wait = (ms) => new Promise((done) => setTimeout(done, ms));
const save = (chat, message) => {
  chat.messages.push({ id: ++messageId, created_at: new Date().toISOString(), ...message });
  chat.last_message_at = new Date().toISOString();
  return messageId;
};

// Like the real backend: a message with a known sent_id is not saved again, and its answer comes back a second time.
async function answer(text, sent_id, chat) {
  const steps = () => chat.messages.flatMap((message) => message.steps ?? []);
  const result = ({ id, text, sources }) =>
    [200, { chat_id: chat.id, message_id: id, answer: text, answered: true, sources, steps: STEPS, total: total(STEPS), chat_total: total(steps()) }];
  const known = chat.messages.findIndex((message) => message.sent_id === sent_id);
  if (known >= 0 && chat.messages[known + 1]) return result(chat.messages[known + 1]);
  if (known < 0) save(chat, { role: "user", text, sent_id });
  await wait(text.includes("slow") ? 4000 : 400);
  if (text.includes("broken") && !chat.broken) {
    chat.broken = true; // only the first time, so "Try again" works
    return [503, { error: "Sorry, something went wrong on our side. Please try again in a moment.", chat_id: chat.id }];
  }
  const reply = ANSWERS[text] ?? `Answer to: ${text}`;
  save(chat, { role: "assistant", text: reply, sources: SOURCES, steps: STEPS });
  return result(chat.messages.at(-1));
}

async function handle(request, body) {
  if (request.headers["x-page-secret"] !== process.argv[3]) return [403, { error: "Please use the web page." }];
  const cookie = request.headers.cookie?.match(/visitor=([\w-]+)/)?.[1];
  const visitor = visitors.has(cookie) ? cookie : randomUUID();
  const chats = visitors.get(cookie) ?? [];
  const path = request.url.replace("/api/", "");
  if (path === "health") return [200, { status: "ok" }];
  if (path === "chats") {
    visitors.set(visitor, chats);
    const rows = chats.map(({ id, title, last_message_at }) => ({ id, title, last_message_at }));
    return [200, rows.sort((a, b) => b.last_message_at.localeCompare(a.last_message_at)), visitor];
  }
  if (path.startsWith("chats/")) {
    const chat = chats.find((one) => one.id === path.slice(6));
    if (!chat) return [404, { error: "This chat does not exist." }];
    return [200, { ...chat, total: total(chat.messages.flatMap((message) => message.steps ?? [])) }];
  }
  const { text, sent_id, chat_id } = JSON.parse(body);
  if (inWork.has(sent_id)) return [409, { error: "I am still working on this message.", chat_id: null }];
  if (text.includes("limit")) {
    return [429, { error: "You sent many messages in a short time. Please wait a few minutes and try again.", chat_id: null }];
  }
  let chat = chats.find((one) => one.id === chat_id || one.messages.some((message) => message.sent_id === sent_id));
  if (!chat) {
    chat = { id: randomUUID(), title: text.slice(0, 50), messages: [] };
    visitors.set(visitor, [...chats, chat]);
  }
  inWork.add(sent_id);
  const reply = await answer(text, sent_id, chat);
  inWork.delete(sent_id);
  return [...reply, visitor];
}

createServer(async (request, response) => {
  let body = "";
  for await (const part of request) body += part;
  const [status, reply, visitor] = await handle(request, body);
  if (visitor) response.setHeader("set-cookie", `visitor=${visitor}; HttpOnly; Path=/; SameSite=lax`);
  response.writeHead(status, { "content-type": "application/json" }).end(JSON.stringify(reply));
}).listen(Number(process.argv[2]), "127.0.0.1");
