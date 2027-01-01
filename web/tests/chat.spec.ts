/** Step 9 checks: the chat page, on a desktop and on a phone 360 pixels wide. Start them in the folder web: npm test */

import AxeBuilder from "@axe-core/playwright";
import { type Page, expect, test } from "@playwright/test";

const answers = (page: Page) => page.locator('.bubble[data-role="assistant"]:not(.typing)');
const mine = (page: Page) => page.locator('.bubble[data-role="user"]');
const field = (page: Page) => page.getByLabel("Message", { exact: true });
const rows = (page: Page) => page.locator(".list li"); // a phone hides this side while a chat is open
const alert = (page: Page) => page.getByRole("log").getByRole("alert");
const isPhone = (page: Page) => page.viewportSize()!.width < 760;

async function send(page: Page, text: string) {
  await field(page).fill(text);
  await page.getByRole("button", { name: "Send" }).click();
}

async function ask(page: Page, text: string) {
  const before = await answers(page).count();
  await send(page, text);
  await expect(answers(page)).toHaveCount(before + 1);
}

/** What the backend saved for this visitor: every chat with the roles and texts of its messages. */
async function saved(page: Page): Promise<string[][]> {
  const chats: { id: string }[] = await (await page.request.get("/api/chats")).json();
  return Promise.all(chats.map(async ({ id }) => {
    const { messages } = await (await page.request.get(`/api/chats/${id}`)).json();
    return messages.map((message: { role: string; text: string }) => `${message.role}: ${message.text}`);
  }));
}

async function toList(page: Page) {
  if (isPhone(page)) await page.getByRole("button", { name: "Back to your chats" }).click();
}

async function mustBeAccessible(page: Page) {
  const { violations } = await new AxeBuilder({ page }).analyze(); // contrast, names, order of headings and more
  expect(violations.map((found) => `${found.id}: ${found.nodes.map((node) => node.target).join(", ")}`)).toEqual([]);
}

async function mustFitTheWidth(page: Page) {
  const [page_, messages] = await page.evaluate(() => {
    const box = document.querySelector(".messages")!;
    return [document.documentElement.scrollWidth - window.innerWidth, box.scrollWidth - box.clientWidth];
  });
  expect([page_, messages]).toEqual([0, 0]);
}

test("MUST: an empty chat shows 4 questions, and a tap brings the answer with sources, time and cost", async ({ page }) => {
  await page.goto("/");
  const examples = page.locator(".welcome").getByRole("button");
  await expect(examples).toHaveCount(4);
  const question = (await examples.first().innerText()).split("\n").at(-1)!;
  await examples.first().click();
  await expect(mine(page)).toContainText(question);
  await expect(page.getByRole("log").getByText("typing…")).toBeVisible();
  await expect(answers(page)).toContainText(`Answer to: ${question}`);
  await expect(page.getByText("typing…")).toHaveCount(0);
  await expect(answers(page)).toContainText("Sources: The two plans · Our programs and curriculum");
  await expect(answers(page).locator("time")).toHaveText(/^\d\d:\d\d$/);

  await expect(page.getByRole("table")).toBeHidden();
  await page.getByText("Details").click();
  await expect(page.getByRole("row", { name: /^write.* 1,900 80 \$0\.000770$/ })).toBeVisible();
  await expect(page.getByRole("row", { name: "Total 3,830 90 $0.001034" })).toBeVisible();
  await ask(page, "And then?");
  await expect(page.locator(".total")).toContainText("$0.0021"); // both answers together
  await expect(page.locator(".total")).toContainText("7,840 tokens");
});

test("MUST: after a reload the same chat is open, with its sources and details", async ({ page }) => {
  await page.goto("/");
  await ask(page, "first chat");
  await toList(page);
  await page.getByRole("button", { name: "New chat" }).click();
  await expect(answers(page)).toHaveCount(0);
  await ask(page, "second chat");
  await page.reload();
  await expect(answers(page)).toContainText("Answer to: second chat");
  await expect(page.locator(".total")).toContainText("$0.0010");
  await page.getByText("Details").click();
  await expect(page.getByRole("table")).toContainText("complete question");
});

test("a reload while the answer is on its way still brings the answer", async ({ page }) => {
  await page.goto("/");
  await ask(page, "hello");
  await send(page, "a slow one");
  await expect(page.getByRole("log").getByText("typing…")).toBeVisible();
  await page.reload();
  await expect(page.getByRole("log").getByText("typing…")).toBeVisible();
  await expect(answers(page)).toHaveCount(2, { timeout: 12_000 });
});

test("MUST: a new visitor has the cookie before the first message, and a reload before the first answer loses nothing", async ({ page, context }) => {
  await page.goto("/");
  await expect(page.getByText("Your chats will appear here.")).toBeAttached();
  const visitor = (await context.cookies()).find((cookie) => cookie.name === "visitor");
  expect(visitor?.httpOnly).toBe(true);
  await send(page, "my first slow one");
  await expect(rows(page)).toHaveCount(0); // the page does not know the new chat yet
  await expect.poll(() => saved(page)).toEqual([["user: my first slow one"]]);
  await page.reload();
  await expect(mine(page)).toHaveText(/my first slow one/);
  await expect(page.getByRole("log").getByText("typing…")).toBeVisible();
  await expect(rows(page)).toHaveText(/my first slow one/, { useInnerText: false });
  await expect(answers(page)).toContainText("Answer to: my first slow one", { timeout: 12_000 });
  await expect(page).toHaveURL(/chat=[\w-]{36}$/);
  expect(await saved(page)).toEqual([["user: my first slow one", "assistant: Answer to: my first slow one"]]);
  expect((await context.cookies()).find((cookie) => cookie.name === "visitor")?.value).toBe(visitor?.value);
});

test("MUST: a reload even before the backend has the first message loses nothing", async ({ page }) => {
  let asleep = true;
  const messages: unknown[] = [];
  await page.route("**/api/chats", (route) => asleep ? route.fulfill({ status: 502, body: "starting" }) : route.continue());
  page.on("request", (request) => request.method() === "POST" && messages.push(request.postDataJSON()));
  await page.goto("/?chat=new");
  await send(page, "am I too early?");
  await expect(page.getByRole("log").getByText("typing…")).toBeVisible();
  await page.reload();
  await expect(mine(page)).toHaveText(/am I too early\?/);
  expect(messages).toEqual([]); // without the cookie, the chat would belong to nobody
  asleep = false;
  await expect(answers(page)).toContainText("Answer to: am I too early?", { timeout: 10_000 });
  expect(await saved(page)).toEqual([["user: am I too early?", "assistant: Answer to: am I too early?"]]);
  await toList(page);
  await page.getByRole("button", { name: "New chat" }).click();
  await expect(page.locator(".welcome")).toBeVisible(); // the answered question does not come back
  await page.reload();
  await expect(page.locator(".welcome")).toBeVisible();
  await expect(mine(page)).toHaveCount(0);
});

test("MUST: Try again never saves or answers the same question twice", async ({ page }) => {
  const once = (text: string) => [`user: ${text}`, `assistant: Answer to: ${text}`];
  const ids: string[] = [];
  page.on("request", (request) => request.method() === "POST" && ids.push(request.postDataJSON().sent_id));
  const tryAgain = page.getByRole("button", { name: "Try again" });
  await page.goto("/");

  await send(page, "broken"); // saved, but the answer failed
  await tryAgain.click();
  await expect(answers(page)).toHaveCount(1);
  expect(await saved(page)).toEqual([once("broken")]);
  expect(ids).toEqual([ids[0], ids[0]]);

  for (const [number, text] of ["the answer got lost", "a slow one, sent again too early"].entries()) {
    await page.route("**/api/messages", async (route) => {
      const answered = route.fetch(); // the backend gets the message, but the page does not get the answer
      if (number === 0) await answered;
      else answered.catch(() => {});
      await route.abort();
    }, { times: 1 });
    await send(page, text);
    await tryAgain.click();
    await expect(answers(page)).toHaveCount(number + 2, { timeout: 12_000 });
    await expect(mine(page)).toHaveCount(number + 2);
  }
  const all = ["broken", "the answer got lost", "a slow one, sent again too early"].flatMap(once);
  expect(await saved(page)).toEqual([all]);
  expect(new Set(ids).size).toBe(3);
  await page.reload();
  await expect(page.locator(".bubble .text")).toHaveCount(6);
  await expect(page.locator(".total")).toContainText("$0.0031"); // three answers, each one counted once
});

test("MUST: the list shows the chats, newest first, and a phone shows one side at a time", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".chat")).toBeVisible(); // somebody without chats sees the new chat, also on a phone
  await ask(page, "first chat");
  await toList(page);
  await page.getByRole("button", { name: "New chat" }).click();
  await expect(answers(page)).toHaveCount(0); // otherwise ask() could still count the answer of the first chat
  await ask(page, "second chat");
  await expect(page.getByRole("navigation")).toBeVisible({ visible: !isPhone(page) });
  await toList(page);
  await expect(page.locator(".chat")).toBeVisible({ visible: !isPhone(page) });
  await expect(rows(page)).toHaveText([/second chat/, /first chat/]);
  await rows(page).last().getByRole("button").click();
  await expect(answers(page)).toHaveText(/first chat/);
  await page.goBack();
  await expect(isPhone(page) ? page.getByRole("navigation") : answers(page)).toContainText("second chat");
});

test("a late answer lands in its own chat, and a half-typed message stays", async ({ page }) => {
  await page.goto("/");
  await send(page, "a slow one");
  await field(page).fill("half a mess");
  await expect(answers(page)).toHaveCount(1, { timeout: 8000 });
  await expect(field(page)).toHaveValue("half a mess");
  await field(page).fill("");

  await send(page, "another slow one");
  await toList(page);
  await page.getByRole("button", { name: "New chat" }).click();
  await expect(answers(page)).toHaveCount(0);
  await ask(page, "quick");
  await expect(rows(page).first()).toContainText("slow", { timeout: 8000, useInnerText: false });
  await expect(answers(page)).toHaveText(/quick/); // the other answer did not come in here
  await toList(page);
  await rows(page).filter({ hasText: "slow" }).getByRole("button").click();
  await expect(answers(page)).toHaveCount(2);
});

test("a phone stays on the list when the first answer of a new chat arrives", async ({ page }) => {
  test.skip(!isPhone(page), "a desktop shows both sides");
  await page.goto("/");
  await ask(page, "quick");
  await toList(page);
  await page.getByRole("button", { name: "New chat" }).click();
  await send(page, "a slow one");
  await toList(page);
  await expect(rows(page)).toHaveText([/a slow one/, /quick/], { timeout: 8000 });
  await expect(page.getByRole("navigation")).toBeVisible();
  await expect(page).toHaveURL(/\/$/);
});

test("MUST: answers and messages are text, never HTML, and links are safe", async ({ page }) => {
  await page.goto("/");
  await ask(page, "html");
  await expect(answers(page)).toContainText('<img src=x onerror="window.hacked = true"><b>bold</b>');
  await ask(page, "<b>me too</b>");
  await expect(mine(page).last()).toContainText("<b>me too</b>");
  await expect(page.locator(".messages :is(img, b, script)")).toHaveCount(0);
  await page.reload();
  await expect(answers(page)).toHaveCount(2);
  await expect(page.locator(".messages :is(img, b, script)")).toHaveCount(0);
  expect(await page.evaluate(() => "hacked" in window)).toBe(false);
  await ask(page, "links");
  const links = await answers(page).last().getByRole("link").evaluateAll((all) => all.map((a) => a.getAttribute("href")));
  expect(links).toEqual(["https://alumnx.com/jobs?a=1", "https://alumnx.com/fde-talent-hunt", "mailto:support@alumnx.com"]);
});

test("MUST: clear words while loading and while the server is waking up, and it goes on by itself", async ({ page }) => {
  let calls = 0;
  await page.route("**/api/chats", async (route) => {
    calls += 1;
    if (calls === 1) await new Promise((done) => setTimeout(done, 6500)); // the server holds the call while it starts
    if (calls <= 2) return route.fulfill({ status: 502, contentType: "text/html", body: "<h1>Bad gateway</h1>" });
    return route.continue();
  });
  await page.goto("/?chat=new");
  await expect(page.getByText("Loading your chats…")).toBeAttached();
  await expect(page.getByRole("status").getByText("The assistant is waking up.")).toBeVisible({ timeout: 6000 });
  await expect(page.getByText("Your chats will appear here.")).toBeAttached({ timeout: 10_000 });
  await expect(page.getByText("waking up")).toHaveCount(0);
});

test("MUST: clear words without a connection, and the message can be sent again", async ({ page, context }) => {
  await page.goto("/");
  await ask(page, "hello");
  await context.setOffline(true);
  await expect(page.locator(".banner")).toHaveText("No connection. Please check your internet.");
  await send(page, "are you there?");
  await expect(alert(page).getByText("No connection. Please check your internet.")).toBeVisible();
  await context.setOffline(false);
  await expect(page.locator(".banner")).toHaveCount(0);
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(answers(page).last()).toContainText("Answer to: are you there?");
  await expect(mine(page)).toHaveCount(2); // and not three
});

test("MUST: clear words for too many messages and for a failed answer", async ({ page }) => {
  await page.goto("/");
  await send(page, "limit");
  await expect(alert(page)).toContainText("Please wait a few minutes");
  await toListIfThere(page);
  await page.goto("/?chat=new");
  await send(page, "broken");
  await expect(alert(page)).toContainText("something went wrong on our side");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(answers(page)).toContainText("Answer to: broken");
  await expect(alert(page)).toHaveCount(0);
});

test("MUST: when the AI budget is used up, the visitor reads how to reach Alumnx", async ({ page }) => {
  await page.goto("/");
  await send(page, "the budget is used up");
  await expect(alert(page)).toContainText("The monthly budget for AI answers is used up. It starts again on the 1st.");
  await expect(alert(page)).toContainText("+91 99490 14298");
  await expect(alert(page)).toContainText("support@alumnx.com");
  await expect(answers(page)).toHaveCount(0); // it is no answer
});

async function toListIfThere(page: Page) {
  await expect(page.getByRole("button", { name: "Back to your chats" })).toHaveCount(0); // there is no chat yet
}

test("a chat that does not exist leads to a new one", async ({ page }) => {
  await page.goto("/?chat=made-up");
  await expect(page.locator(".banner")).toHaveText("This chat does not exist. You can start a new one.");
  await expect(page.locator(".welcome")).toBeVisible();
  await ask(page, "hello");
  await expect(page.locator(".banner")).toHaveCount(0);
});

test("MUST: good contrast and names for a screen reader on every view", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".welcome")).toBeVisible();
  await mustBeAccessible(page);
  await send(page, "a slow one");
  await mustBeAccessible(page);
  await expect(answers(page)).toHaveCount(1, { timeout: 8000 });
  await page.getByText("Details").click();
  await send(page, "limit");
  await expect(alert(page)).toBeVisible();
  await mustBeAccessible(page);
  await toList(page);
  await mustBeAccessible(page);
});

test("MUST: works with the keyboard alone", async ({ page }) => {
  test.skip(isPhone(page), "a phone has no Tab key");
  await page.goto("/");
  await expect(field(page)).toBeFocused();
  await page.keyboard.type("one");
  await page.keyboard.press("Shift+Enter");
  await page.keyboard.type("two");
  await page.keyboard.press("Enter");
  await expect(mine(page)).toContainText("one\ntwo", { useInnerText: true });
  await expect(answers(page)).toHaveCount(1);
  await expect(field(page)).toBeFocused();
  for (const word of ["Not happy", "Neutral", "Happy"]) { // the buttons under the answer, from the last to the first
    await page.keyboard.press("Shift+Tab");
    await expect(page.getByRole("button", { name: word, exact: true })).toBeFocused();
  }
  await page.keyboard.press("Shift+Tab");
  await expect(page.locator("summary")).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("table")).toBeVisible();
  for (let step = 0; step < 3; step += 1) await page.keyboard.press("Shift+Tab"); // the messages, the chat, "New chat"
  await expect(page.getByRole("button", { name: "New chat" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator(".welcome")).toBeVisible();
  await expect(field(page)).toBeFocused();
});

test("MUST: nothing is wider than the screen, also with long words and open details", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".welcome")).toBeVisible();
  await mustFitTheWidth(page);
  await ask(page, "https://example.com/" + "x".repeat(300));
  await page.getByText("Details").click();
  await mustFitTheWidth(page);
  const room = await page.evaluate(() => {
    const right = (selector: string) => document.querySelector(selector)!.getBoundingClientRect().right;
    return right('.bubble[data-role="assistant"]') - right("table");
  });
  expect(room).toBeGreaterThanOrEqual(10); // the table stays inside its bubble
  const sizes = await page.evaluate(() =>
    [...document.querySelectorAll(".chat *")].filter((element) => element.checkVisibility() && element.textContent)
      .map((element) => parseFloat(getComputedStyle(element).fontSize)));
  expect(Math.min(...sizes)).toBeGreaterThanOrEqual(12);
});

test("empty and too long messages cannot be sent", async ({ page }) => {
  await page.goto("/");
  const button = page.getByRole("button", { name: "Send" });
  await field(page).fill("   ");
  await expect(button).toBeDisabled();
  await field(page).fill("x".repeat(2001));
  await expect(button).toBeDisabled();
  await expect(page.getByText("2001 of 2000: please make it shorter")).toBeVisible();
  await field(page).fill("x".repeat(2000));
  await expect(button).toBeEnabled();
});
