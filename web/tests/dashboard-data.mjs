// Made-up numbers for the dashboard, in the form of backend/dashboard.py. The password chooses what the page gets.
import { randomUUID } from "node:crypto";

export const PASSWORDS = { "made-up-password": "full", "a new project": "empty" };
export const WAIT = "Too many wrong passwords. Please wait 15 minutes and try again.";

const at = (hoursAgo) => new Date(Date.now() - hoursAgo * 3600_000).toISOString();
const day = (daysAgo) => new Date(Date.now() - daysAgo * 24 * 3600_000).toISOString().slice(0, 10);
const usage = (calls, input_tokens, output_tokens, cost_usd) => ({ calls, input_tokens, output_tokens, cost_usd });

const OPEN_CHAT = "11111111-2222-4333-8444-555555555555";
const DANGER = '<img src=x onerror="window.hacked = true">';
const chat = (hoursAgo, title, topic, human, ai, cost_usd, id = randomUUID()) =>
  ({ id, title, topic, human, ai, cost_usd, questions: 2, last_message_at: at(hoursAgo) });
const question = (text, hoursAgo, times = 1) => ({ text, times, chat_id: OPEN_CHAT, asked_at: at(hoursAgo) });

const FULL = {
  numbers: { chats: 142, questions: 310, without_reply: 3, about_alumnx: 240, answered: 199, cost_usd: 0.2521,
    other_cost_usd: 1.9665, total_cost_usd: 2.2186, cost_per_question: 0.000813 },
  unanswered: [
    { topic: "placement", times: 11, questions: [
      question("Which companies hired from the last batch, and in which roles?", 5, 4), question("Is there a job guarantee in writing?", 30, 2),
      question("Do you help with a visa for jobs abroad?", 52), question("What was the lowest salary after the course?", 53),
      question("Can I talk to somebody who got placed?", 60), question("How many mock interviews do I get?", 75),
      question("Do referrals cost extra?", 90)] },
    { topic: "fees", times: 3, questions: [question("Do you have a hostel, and what does it cost?", 8, 2), question(DANGER, 28)] },
    { topic: "other", times: 1, questions: [question("Do you have an office in Dubai?", 100)] },
  ],
  topics: [["fees", 92], ["programs", 71], ["curriculum", 40], ["placement", 38], ["talent hunt", 25], ["careers", 14],
    ["dates", 9], ["success stories", 3], ["other", 15]].map(([topic, questions]) => ({ topic, questions })),
  sentiment: { human: { happy: 21, neutral: 6, not_happy: 9 }, ai: { happy: 48, neutral: 231, not_happy: 28 }, both: 36, same: 24 },
  steps: [
    { step: "write", ...usage(262, 520_000, 24_100, 0.1662) }, { step: "retry", ...usage(41, 80_500, 9_800, 0.0348) },
    { step: "understand", ...usage(310, 92_000, 7_600, 0.0344) }, { step: "read jobs", ...usage(6, 21_000, 4_100, 0.0114) },
    { step: "which program", ...usage(131, 13_000, 900, 0.0046) }, { step: "search", ...usage(240, 3_500, 0, 0.0007) },
    { step: "a step from tomorrow", ...usage(1, 10, 0, 0.0000025) },
  ],
  days: [
    { day: day(3), ...usage(200, 210_000, 13_000, 0.0711) }, { day: day(2), ...usage(0, 0, 0, 0) },
    { day: day(1), ...usage(560, 390_010, 25_500, 0.1362) }, { day: day(0), ...usage(231, 130_000, 8_000, 0.0448) },
  ],
  chats: [
    chat(1, "What does the AI FDE Accelerator cost?", "fees", "happy", "neutral", 0.0021, OPEN_CHAT),
    chat(3, DANGER, "placement", null, "not_happy", 0.0009), chat(30, "Hello", null, null, null, 0),
    chat(50, "Find jobs that fit my resume.", "jobs", "not_happy", "happy", 0.0164),
    chat(70, "I work in a bank and have 12 years of experience, which…", "programs", null, "happy", 0.00004),
  ],
};
const EMPTY = {
  numbers: { chats: 0, questions: 0, without_reply: 0, about_alumnx: 0, answered: 0, cost_usd: 0, other_cost_usd: 0, total_cost_usd: 0,
    cost_per_question: null },
  unanswered: [], topics: [], sentiment: { human: null, ai: null, both: 0, same: 0 }, steps: [], days: [], chats: [],
};
export const OVERVIEWS = { full: FULL, empty: EMPTY };

/** The chat behind the first row of the list. */
export function openChat(id, steps, sources) {
  if (id !== OPEN_CHAT) return null;
  const answer = { role: "assistant", sources, jobs: [], steps };
  return {
    id, title: "What does the AI FDE Accelerator cost?", total: { input_tokens: 7660, output_tokens: 180, cost_usd: 0.0021 },
    messages: [
      { id: 1, role: "user", text: "What does the AI FDE Accelerator cost?", created_at: at(2) },
      { id: 2, ...answer, text: "It costs ₹20,060.", rating: "happy", ai_rating: "not_happy", created_at: at(2) },
      { id: 3, role: "user", text: "Do you have a hostel, and what does it cost?", created_at: at(1) },
      { id: 4, ...answer, text: "I do not find that in the Knowledge Base.", rating: null, ai_rating: "neutral", created_at: at(1) },
    ],
  };
}
