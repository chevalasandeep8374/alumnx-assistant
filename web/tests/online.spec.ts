/** Step 10 checks: what the page does with a backend that sleeps, is slow or stays away, and with the secret. */

import { type Page, expect, test } from "@playwright/test";
import { BACKEND, SECRET } from "../playwright.config";

const answers = (page: Page) => page.locator('.bubble[data-role="assistant"]:not(.typing)');
const banner = (page: Page) => page.locator(".banner");
const FROM_VERCEL = { status: 504, json: { error: { code: "504", message: "An error occurred with this application." } } };
const FROM_RENDER = { status: 502, contentType: "text/html", body: "<h1>Bad gateway</h1>" };

async function send(page: Page, text: string) {
  await page.getByLabel("Message", { exact: true }).fill(text);
  await page.getByRole("button", { name: "Send" }).click();
}

/** Every call of the page to the backend, such as "GET health". */
function callsOf(page: Page) {
  const calls: string[] = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (path.startsWith("/api/")) calls.push(`${request.method()} ${path.slice(5)}`);
  });
  return calls;
}

async function mustBeSavedOnce(page: Page, text: string) {
  const [chat, ...others] = await (await page.request.get("/api/chats")).json();
  expect(others).toEqual([]);
  const { messages } = await (await page.request.get(`/api/chats/${chat.id}`)).json();
  expect(messages.map((message: { text: string }) => message.text)).toEqual([text, `Answer to: ${text}`]);
}

test("MUST: only this page can call the backend, and a visitor cannot see or change the secret", async ({ page }) => {
  expect((await page.request.get(`http://127.0.0.1:${BACKEND}/api/chats`)).status()).toBe(403);
  const reply = await page.request.get("/api/chats", { headers: { "x-page-secret": "a guess" } });
  expect(reply.status()).toBe(200);
  const received: string[] = [JSON.stringify(reply.headers())];
  page.on("response", async (response) => {
    received.push(JSON.stringify(await response.allHeaders()), await response.text().catch(() => ""));
  });
  await page.goto("/");
  await send(page, "hello");
  await expect(answers(page)).toHaveCount(1);
  expect(received.length).toBeGreaterThan(10);
  expect(received.filter((text) => text.includes(SECRET))).toEqual([]);
});

test("MUST: a message that finds the backend asleep waits, and is then answered by itself and only once", async ({ page }) => {
  let asleep = true;
  await page.goto("/");
  await expect(page.getByText("Your chats will appear here.")).toBeAttached();
  for (const path of ["messages", "health"]) {
    await page.route(`**/api/${path}`, (route) => (asleep ? route.fulfill(FROM_RENDER) : route.continue()));
  }
  await send(page, "good morning");
  await expect(banner(page)).toHaveText("The assistant is waking up. This can take up to a minute.");
  await expect(page.getByRole("button", { name: "Try again" })).toHaveCount(0);
  asleep = false;
  await expect(answers(page)).toContainText("Answer to: good morning", { timeout: 10_000 });
  await expect(banner(page)).toHaveCount(0);
  await mustBeSavedOnce(page, "good morning");
});

test("MUST: when Vercel stops waiting for a long answer, the answer still arrives and is made only once", async ({ page }) => {
  await page.goto("/");
  await page.route("**/api/messages", async (route) => {
    route.fetch().catch(() => {}); // the backend goes on with the message
    await new Promise((done) => setTimeout(done, 500));
    await route.fulfill(FROM_VERCEL);
  }, { times: 1 });
  const calls = callsOf(page);
  await send(page, "a slow one");
  await expect(answers(page)).toContainText("Answer to: a slow one", { timeout: 12_000 });
  expect(calls.filter((call) => call === "POST messages").length).toBeGreaterThan(1);
  await mustBeSavedOnce(page, "a slow one");
});

test("MUST: after 15 quiet minutes the page wakes the backend before it sends the message", async ({ page }) => {
  await page.clock.install();
  await page.goto("/");
  await send(page, "first");
  await expect(answers(page)).toHaveCount(1);
  const calls = callsOf(page);
  await send(page, "second");
  await expect(answers(page)).toHaveCount(2);
  expect(calls).not.toContain("GET health"); // an awake backend needs no extra call
  await page.clock.fastForward("15:00");
  calls.length = 0;
  await send(page, "third");
  await expect(answers(page)).toHaveCount(3);
  expect(calls.slice(0, 2)).toEqual(["GET health", "POST messages"]);
});

test("a backend that stays away is not called waking up forever, and a message is not sent endlessly", async ({ page }) => {
  await page.clock.install();
  await page.goto("/");
  await expect(page.getByText("Your chats will appear here.")).toBeAttached();
  let away = true;
  const calls = callsOf(page);
  await page.route("**/api/messages", (route) => route.fulfill(FROM_RENDER));
  await page.route("**/api/health", (route) => (away ? route.fulfill(FROM_RENDER) : route.continue()));
  await send(page, "anybody there?");
  await expect(banner(page)).toContainText("waking up");
  await page.clock.fastForward("02:05");
  await expect(banner(page)).toHaveText("The assistant does not answer at the moment. We keep trying.");
  away = false;
  await page.clock.fastForward("00:05");
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
  expect(calls.filter((call) => call === "POST messages")).toHaveLength(4);
});
