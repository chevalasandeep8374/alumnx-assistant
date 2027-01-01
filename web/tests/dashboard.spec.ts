/** Step 15 checks on the page: the login and the dashboard. The backend and its numbers are made up (dashboard-data.mjs). */

import AxeBuilder from "@axe-core/playwright";
import { type Page, expect, test } from "@playwright/test";

const CHARTS = [
  "Number of questions per topic",
  "Human Provided: what visitors clicked",
  "AI Evaluated: the mood the AI reads",
  "Cost per step of an answer",
  "Tokens per step of an answer",
  "Cost per day",
  "Tokens per day",
];
const card = (page: Page, title: string) => page.locator(".card", { has: page.getByRole("heading", { name: title, exact: true }) });
const chart = (page: Page, title: string) => page.locator("figure", { has: page.getByRole("heading", { name: title, exact: true }) });
const home = (page: Page) => page.getByRole("heading", { name: "Questions we could not answer" });

async function logIn(page: Page, password = "made-up-password") {
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Log in" }).click();
}

async function open(page: Page, password?: string) {
  await page.goto("/dashboard");
  await logIn(page, password);
  await expect(home(page)).toBeVisible();
}

async function expectAccessibleAndNotTooWide(page: Page) {
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(violations.map((found) => `${found.id}: ${found.nodes.map((node) => node.target).join(", ")}`)).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBe(0);
}

test("MUST: the page asks for the password first, and a wrong one shows nothing", async ({ page }) => {
  await page.goto("/dashboard");
  await expect(page.getByLabel("Password")).toBeFocused();
  await expect(page.getByLabel("Password")).toHaveAttribute("type", "password");
  await expect(page.getByRole("button", { name: "Log out" })).toHaveCount(0);
  await expectAccessibleAndNotTooWide(page);
  await logIn(page, "a guess");
  await expect(page.locator(".login").getByRole("alert")).toHaveText("This password is wrong.");
  await logIn(page, "many tries");
  await expect(page.locator(".login").getByRole("alert")).toHaveText("Too many wrong passwords. Please wait 15 minutes and try again.");
  await expect(home(page)).toHaveCount(0);
  await logIn(page);
  await expect(home(page)).toBeVisible();
});

test("MUST: the login stays after a reload, no script can read it, and log out ends it", async ({ page }) => {
  await open(page);
  expect(await page.evaluate(() => document.cookie)).not.toContain("dashboard");
  await page.reload();
  await expect(home(page)).toBeVisible();
  await page.getByRole("button", { name: "Log out" }).click();
  await expect(page.getByLabel("Password")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Password")).toBeVisible();
  await expect(home(page)).toHaveCount(0);
});

test("MUST: the four numbers come first, then the six parts in the right order", async ({ page }) => {
  await open(page);
  await expect(page.locator(".numbers dt")).toHaveText([
    "Chats", "Questions", "Answered from the Knowledge Base", "Average cost per question",
  ]);
  await expect(page.locator(".numbers dt + dd")).toHaveText(["142", "310", "83%", "$0.0008"]);
  await expect(page.locator(".numbers")).toContainText("199 of 240 questions about Alumnx");
  await expect(page.getByRole("heading", { level: 2 })).toHaveText([
    "Questions we could not answer", "Topics people ask about", "Sentiment: how visitors feel about the answers", "Tokens and cost",
    "All chats",
  ]);
  const tops = await page.locator(".numbers, h2").evaluateAll((all) => all.map((one) => one.getBoundingClientRect().top));
  expect(tops).toEqual([...tops].sort((a, b) => a - b));
});

test("MUST: unanswered questions by topic, and a click opens the chat", async ({ page }) => {
  await open(page);
  const missing = card(page, "Questions we could not answer");
  await expect(missing.getByRole("heading", { level: 3 })).toHaveText(["Placement 11 questions", "Fees 3 questions", "Other 1 question"]);
  const placement = missing.locator("ol > li").first();
  await expect(placement.getByRole("link").first()).toHaveText("Which companies hired from the last batch, and in which roles?");
  await expect(placement.locator("ul > li").first()).toContainText("asked 4 times");
  await expect(placement.getByRole("link")).toHaveCount(5);
  await placement.getByText("Show 2 more").click();
  await expect(placement.getByRole("link")).toHaveCount(7);
  await placement.getByRole("link").first().click();
  await expect(page.locator(".transcript")).toBeVisible();
});

test("MUST: every chart has a title, bars and the same numbers as a table", async ({ page }) => {
  await open(page);
  await expect(page.locator("figure h3")).toHaveText(CHARTS);
  for (const title of CHARTS) {
    const figure = chart(page, title);
    expect(await figure.locator(".recharts-bar-rectangle path").count(), title).toBeGreaterThan(1);
    await figure.getByText("Show as a table").click();
    await expect(figure.getByRole("table")).toBeVisible();
  }
  const rows = (title: string) => chart(page, title).locator("tbody tr");
  await expect(rows(CHARTS[0]!)).toHaveText([
    "Fees92", "Programs71", "Curriculum40", "Placement38", "Talent hunt25", "Careers14", "Dates9", "Success stories3", "Other15",
  ]);
  await expect(rows(CHARTS[3]!).first()).toHaveText("Write answer$0.1662");
  await expect(rows(CHARTS[3]!).last()).toHaveText("a step from tomorrowunder $0.0001"); // a small cost is not "$0"
  await expect(rows(CHARTS[4]!).first()).toHaveText("Write answer24,100520,000");
  await expect(rows(CHARTS[5]!)).toHaveCount(4); // the day without a question is there too
});

test("MUST: one total of all AI calls, and the steps add up to it", async ({ page }) => {
  await open(page);
  await expect(page.locator(".all-costs")).toHaveText(
    "$2.2186 All AI calls together: $0.2521 for the chats and $1.9665 for our own tests, the set-up and deleted chats.",
  );
  const figure = chart(page, "Cost per step of an answer");
  await figure.getByText("Show as a table").click();
  await expect(figure.locator("tfoot tr")).toHaveText(["Our own tests, the set-up and deleted chats$1.9665", "All AI calls together$2.2186"]);
  const amounts = (await figure.locator("tbody td, tfoot td").allTextContents()).map((text) => (text.startsWith("under") ? 0 : Number(text.slice(1))));
  const total = amounts.pop()!;
  expect(amounts.reduce((sum, amount) => sum + amount, 0)).toBeCloseTo(total, 3);
});

test("MUST: the numbers beside the bars are complete, also for a bar without a second part", async ({ page }) => {
  await open(page);
  const labels = (title: string) => chart(page, title).locator(".recharts-label-list text");
  await expect(labels("Tokens per step of an answer")).toHaveText(["544,100", "90,300", "99,600", "25,100", "13,900", "3,500", "10"]);
  await expect(labels("Human Provided: what visitors clicked")).toHaveText(["21", "6", "9"]);
});

test("MUST: Human Provided and AI Evaluated stand apart, with how often they agree", async ({ page }) => {
  await open(page);
  const human = chart(page, "Human Provided: what visitors clicked");
  const ai = chart(page, "AI Evaluated: the mood the AI reads");
  await expect(human).toContainText("36 ratings");
  await expect(ai).toContainText("307 ratings");
  await human.getByText("Show as a table").click();
  await expect(human.locator("tbody tr")).toHaveText(["Happy2158%", "Neutral617%", "Not happy925%"]);
  await expect(page.locator(".agree")).toHaveText("67% Human and AI agree on 24 of 36 answers that have both ratings.");
});

test("MUST: without data every part says what is missing, and no chart is drawn", async ({ page }) => {
  await open(page, "a new project");
  await expect(page.locator(".numbers dt + dd")).toHaveText(["0", "0", "–", "–"]);
  await expect(page.locator("figure h3")).toHaveText(CHARTS);
  await expect(page.locator("figure .empty")).toHaveCount(CHARTS.length);
  await expect(page.locator(".empty")).toHaveCount(CHARTS.length + 2); // and the unanswered questions and the chats
  for (const text of await page.locator(".empty").allTextContents()) expect(text.length).toBeGreaterThan(30);
  await expect(page.locator(".chart")).toHaveCount(0);
  await expect(page.locator(".agree")).toContainText("appears here when an answer has both ratings");
  await expect(page.locator("main")).not.toContainText(/NaN|undefined|null|Infinity/);
  await expectAccessibleAndNotTooWide(page);
});

test("MUST: the list of chats, a click anywhere in a row opens the chat, and back shows the same place", async ({ page }) => {
  await open(page);
  const rows = card(page, "All chats").locator("tbody tr");
  await expect(rows).toHaveCount(5);
  await expect(card(page, "All chats")).toContainText("The newest 5 of 142 chats");
  for (const text of ["What does the AI FDE Accelerator cost?", "Fees", "Happy", "Neutral", "$0.0021"]) {
    await expect(rows.first()).toContainText(text);
  }
  await rows.first().scrollIntoViewIfNeeded();
  const before = await page.evaluate(() => window.scrollY);
  const cell = (await rows.first().locator("td").nth(1).boundingBox())!; // the link lies over the whole row
  await page.mouse.click(cell.x + cell.width / 2, cell.y + cell.height / 2);
  await expect(page).toHaveURL(/chat=11111111/);
  await expect(page.getByRole("heading", { level: 2 })).toHaveText("What does the AI FDE Accelerator cost?");
  await expect(page.locator(".bubble")).toHaveCount(4);
  await expect(page.locator(".two-ratings")).toHaveText([
    "Human ProvidedHappyAI EvaluatedNot happy", "Human Providedno ratingAI EvaluatedNeutral",
  ]);
  await expect(page.getByRole("group", { name: "How was this answer?" })).toHaveCount(0); // the team only reads
  await expect(page.getByRole("button", { name: "Send" })).toHaveCount(0);
  await expectAccessibleAndNotTooWide(page);
  await page.goBack();
  await expect(home(page)).toBeVisible();
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(before - 100);
});

test("a link to a chat works after a reload, and a wrong link says so", async ({ page }) => {
  await open(page);
  await page.goto("/dashboard?chat=11111111-2222-4333-8444-555555555555");
  await expect(page.locator(".bubble")).toHaveCount(4);
  await page.getByRole("link", { name: "Back to the dashboard" }).click();
  await expect(home(page)).toBeVisible();
  await page.goto("/dashboard?chat=99999999-2222-4333-8444-555555555555");
  await expect(page.getByText("This chat does not exist.")).toBeVisible();
});

test("MUST: when the login is over, the form comes back and then the same chat opens", async ({ page, context }) => {
  await open(page);
  await context.clearCookies();
  await card(page, "All chats").getByRole("link").first().click();
  await expect(page.getByLabel("Password")).toBeVisible();
  await logIn(page);
  await expect(page.locator(".bubble")).toHaveCount(4);
});

test("MUST: text from visitors stays text", async ({ page }) => {
  await open(page);
  await expect(page.getByRole("link", { name: "<img src=x" })).toHaveCount(2);
  await page.waitForTimeout(300);
  expect(await page.evaluate(() => "hacked" in window)).toBe(false);
});

test("MUST: the dashboard is accessible and fits the window, and a bar tells its value", async ({ page, isMobile }) => {
  await open(page);
  await expectAccessibleAndNotTooWide(page);
  const bar = chart(page, "Tokens per day").locator(".recharts-bar-rectangle path").last();
  await bar.scrollIntoViewIfNeeded();
  if (isMobile) await bar.tap();
  else await bar.hover();
  await expect(chart(page, "Tokens per day").locator(".recharts-tooltip-wrapper")).toContainText("Read by the AI : 130,000");
});

test("the page for visitors does not mention the dashboard and loads no charts", async ({ page }) => {
  const scripts: string[] = [];
  page.on("response", async (reply) => {
    if (reply.url().endsWith(".js")) scripts.push(await reply.text().catch(() => ""));
  });
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Send" })).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(scripts.length).toBeGreaterThan(0);
  expect(scripts.some((text) => text.includes("recharts-"))).toBe(false);
  await expect(page.locator("a[href*=dashboard]")).toHaveCount(0);
});
