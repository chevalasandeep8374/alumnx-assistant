/** Step 14 checks on the page: Happy, Neutral and Not happy under each answer. The backend is made up. */

import AxeBuilder from "@axe-core/playwright";
import { type Locator, type Page, expect, test } from "@playwright/test";

const answers = (page: Page) => page.locator('.bubble[data-role="assistant"]:not(.typing)');
const group = (answer: Locator) => answer.getByRole("group", { name: "How was this answer?" });
const button = (answer: Locator, word: string) => group(answer).getByRole("button", { name: word, exact: true });

async function ask(page: Page, text: string) {
  const before = await answers(page).count();
  await page.getByLabel("Message", { exact: true }).fill(text);
  await page.getByRole("button", { name: "Send" }).click();
  await expect(answers(page)).toHaveCount(before + 1, { timeout: 10_000 });
  return answers(page).nth(before);
}

/** Which words are marked now. */
async function expectMarked(answer: Locator, words: string[]) {
  await expect(group(answer).locator('[aria-pressed="true"]')).toHaveText(words);
}

test("MUST: three buttons with words under each answer, and none under a question", async ({ page }) => {
  await page.goto("/");
  await ask(page, "First question");
  await ask(page, "Second question");
  for (const answer of await answers(page).all()) {
    await expect(group(answer).getByRole("button")).toHaveText(["Happy", "Neutral", "Not happy"]);
    await expectMarked(answer, []);
  }
  await expect(page.getByRole("group", { name: "How was this answer?" })).toHaveCount(2);
});

test("MUST: the visitor can change the choice, and it is still marked after a reload", async ({ page }) => {
  await page.goto("/");
  const first = await ask(page, "First question");
  const second = await ask(page, "Second question");
  for (const word of ["Happy", "Not happy", "Neutral"]) {
    await button(first, word).click();
    await expectMarked(first, [word]);
  }
  await button(second, "Not happy").click();
  await page.waitForLoadState("networkidle");
  await page.reload();
  await expect(answers(page)).toHaveCount(2);
  await expectMarked(first, ["Neutral"]);
  await expectMarked(second, ["Not happy"]);
});

test("MUST: a choice arrives also when the visitor leaves the page at once", async ({ page }) => {
  await page.goto("/");
  const answer = await ask(page, "First question");
  await button(answer, "Happy").click();
  await page.reload();
  await expect(answers(page)).toHaveCount(1);
  await expect(async () => {
    await page.reload();
    await expectMarked(answers(page).first(), ["Happy"]);
  }).toPass({ timeout: 8000 });
});

test("MUST: after two quick clicks the last one counts", async ({ page }) => {
  await page.goto("/");
  const answer = await ask(page, "I am in a hurry");
  await button(answer, "Happy").click(); // the backend needs longer for this one
  await button(answer, "Not happy").click();
  await expectMarked(answer, ["Not happy"]);
  await page.waitForTimeout(1500);
  await page.reload();
  await expectMarked(answers(page).first(), ["Not happy"]);
});

test("MUST: a choice that was not saved is not marked, and the visitor hears about it", async ({ page }) => {
  await page.goto("/");
  const answer = await ask(page, "An unlucky question");
  await button(answer, "Happy").click();
  await expect(group(answer).getByRole("alert")).toHaveText("Your choice was not saved. Please try again.");
  await expectMarked(answer, []);
  await button(answer, "Happy").click();
  await expectMarked(answer, ["Happy"]);
  await expect(group(answer).getByRole("alert")).toHaveCount(0);
});

test("a choice stays when a new answer arrives and when the visitor opens another chat", async ({ page }) => {
  await page.goto("/");
  const first = await ask(page, "First question");
  await page.getByLabel("Message", { exact: true }).fill("A slow question");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.locator(".typing")).toBeVisible();
  await button(first, "Happy").click(); // while the next answer is on its way
  await expect(answers(page)).toHaveCount(2, { timeout: 10_000 });
  await expectMarked(first, ["Happy"]);

  const back = page.getByRole("button", { name: "Back to your chats" });
  if (await back.isVisible()) await back.click();
  await page.getByRole("button", { name: "New chat" }).click();
  await expect(answers(page)).toHaveCount(0);
  if (await back.isVisible()) await back.click();
  await page.locator(".row").first().click();
  await expectMarked(first, ["Happy"]);
});

test("the buttons work with the keyboard, are accessible and fit the window", async ({ page }) => {
  await page.goto("/");
  const answer = await ask(page, "First question");
  await button(answer, "Neutral").focus();
  await page.keyboard.press("Enter");
  await expectMarked(answer, ["Neutral"]);
  await expect(page.locator('.bubble[data-role="user"]')).toHaveCount(1); // Enter did not send anything
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(violations.map((found) => `${found.id}: ${found.nodes.map((node) => node.target).join(", ")}`)).toEqual([]);
  const boxes = await Promise.all((await group(answer).getByRole("button").all()).map((one) => one.boundingBox()));
  expect(new Set(boxes.map((box) => box!.y)).size).toBe(1); // all three in one line, also on a phone
  expect(boxes.every((box) => box!.height >= 24)).toBe(true); // large enough for a finger
  const wider = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(wider).toBe(0);
});
