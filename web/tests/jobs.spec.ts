/** Step 13 checks on the page: the upload of a resume and the jobs. The backend is made up, so nothing costs money. */

import AxeBuilder from "@axe-core/playwright";
import { type Page, expect, test } from "@playwright/test";

const MB = 1024 * 1024;
const upload = (page: Page) => page.getByRole("button", { name: "Upload resume" });
const wrong = (page: Page) => page.locator(".upload").getByRole("alert");
const answers = (page: Page) => page.locator('.bubble[data-role="assistant"]:not(.typing)');
const jobs = (page: Page) => page.getByRole("list", { name: "Jobs that fit" }).getByRole("listitem");

async function choose(page: Page, content: string | Buffer, name = "my-resume.pdf") {
  await expect(upload(page)).toBeEnabled();
  await page.locator('input[type="file"]').setInputFiles({ name, mimeType: "", buffer: Buffer.from(content) });
}

/** Every request with a file that leaves the browser. */
function watchUploads(page: Page) {
  const sent: string[] = [];
  page.on("request", (request) => void (request.url().includes("/api/resume") && sent.push(request.url())));
  return sent;
}

test("MUST: the upload button has the privacy note beside it", async ({ page }) => {
  await page.goto("/");
  await expect(upload(page)).toBeInViewport();
  const note = page.locator("#privacy");
  await expect(note).toBeInViewport();
  for (const words of ["not saved", "name, email, phone and links", "before the AI reads it", "organisers can read the rest"]) {
    await expect(note).toContainText(words);
  }
  const [button, text] = [(await upload(page).boundingBox())!, (await note.boundingBox())!];
  expect(text.x).toBeGreaterThan(button.x + button.width - 1); // beside it, and not somewhere below
  expect(text.y).toBeLessThan(button.y + button.height);
  await expect(upload(page)).toHaveAccessibleDescription(/not saved/);
});

test("MUST: a resume leads to jobs with score, reason, missing skills and the link of the portal", async ({ page }) => {
  await page.goto("/");
  await choose(page, "%PDF-1.7 made up");
  await expect(page.getByRole("button", { name: "Reading your resume…" })).toBeDisabled();
  await expect(page.locator('.bubble[data-role="user"]')).toContainText("Find jobs that fit my resume.");
  await expect(jobs(page)).toHaveCount(3);
  const second = jobs(page).nth(1);
  for (const words of ["81 of 100", "Made-up AI Engineer 2", "Example Labs · Bengaluru, Hyderabad · 3-7 yrs",
    "Your Python helps to build AI agents", "You havePython, SQL", "MissingKubernetes, Go or Rust",
    "Skills 80, experience 100, role 100, city 30"]) {
    await expect(second).toContainText(words);
  }
  await expect(jobs(page).first()).not.toContainText("Missing");
  const link = second.getByRole("link", { name: "See this job Made-up AI Engineer 2" });
  await expect(link).toHaveAttribute("href", "https://alumnx.com/jobs/made-up-2");
  await expect(link).toHaveAttribute("rel", "noopener noreferrer");
  await expect(jobs(page).nth(2)).toContainText('<img src=x onerror="window.hacked = true">'); // stays text
  expect(await page.evaluate(() => "hacked" in window)).toBe(false);

  await page.reload(); // the jobs are saved with the chat
  await expect(jobs(page)).toHaveCount(3);
  await expect(second).toContainText("81 of 100");
});

test("MUST: a visitor can add the four parts and gets the score", async ({ page }) => {
  await page.goto("/");
  await choose(page, "%PDF-1.7 made up");
  await expect(jobs(page).first()).toContainText("92 of 100");
  await expect(jobs(page).first()).toContainText("Skills 45, experience 25, role 15, city 7"); // 45 + 25 + 15 + 7 = 92
  await expect(page.locator(".how")).toHaveText(
    "The score is the sum of the four parts: skills up to 50, experience up to 25, role up to 15 and city up to 10.");
  await expect(page.locator(".how-short")).toContainText("fewer than 5 skills never gets all 50 points");
});

test("MUST: a wrong type or a too large file is refused before it is sent", async ({ page }) => {
  const sent = watchUploads(page);
  await page.goto("/");
  for (const [content, name, words] of [
    ["just text", "my-resume.txt", "I can only read a PDF or a Word file"],
    ["not really a PDF", "my-resume.pdf", "I can only read a PDF or a Word file"],
    ["PK\x03\x04 a table", "my-resume.xlsx", "I can only read a PDF or a Word file"],
    ["", "empty.pdf", "I can only read a PDF or a Word file"],
    [Buffer.alloc(4 * MB + 1, "%PDF-1.7 "), "my-resume.pdf", "at most 4 MB"],
  ] as const) {
    await choose(page, content as string, name);
    await expect(wrong(page)).toContainText(words);
  }
  await expect(page.locator(".bubble")).toHaveCount(0);
  expect(sent).toEqual([]);

  for (const [content, name] of [
    [Buffer.alloc(4 * MB, "%PDF-1.7 "), "my-resume.pdf"], ["PK\x03\x04 made up", "MY-RESUME.DOCX"],
  ] as const) {
    const before = await answers(page).count();
    await choose(page, content as string, name);
    await expect(answers(page)).toHaveCount(before + 1);
    await expect(wrong(page)).toHaveCount(0); // the old message is gone
  }
  expect(sent).toHaveLength(2);
});

test("MUST: only the file is sent, without its name", async ({ page }) => {
  await page.goto("/");
  await choose(page, "%PDF-1.7 made up, 31 letters long");
  await expect(jobs(page)).toHaveCount(3);
  const uploads: { type: string; size: number; hasName: boolean }[] = await (await page.request.get("/api/uploads")).json();
  expect(uploads).toContainEqual({ type: "application/octet-stream", size: 33, hasName: false });
  expect(uploads.filter((one) => one.hasName)).toEqual([]);
});

test("a friendly message of the backend stands beside the button, and another file can be chosen", async ({ page }) => {
  await page.goto("/");
  await choose(page, "%PDF-1.7 locked");
  await expect(wrong(page)).toContainText("protected with a password");
  await expect(page.locator(".bubble")).toHaveCount(0); // no question about jobs without a resume
  await choose(page, "%PDF-1.7 made up");
  await expect(jobs(page)).toHaveCount(3);
  await expect(wrong(page)).toHaveCount(0);
});

test("nothing else can be sent while the resume is read, and the typed text stays", async ({ page }) => {
  await page.goto("/");
  await choose(page, "%PDF-1.7 slow");
  await page.getByLabel("Message", { exact: true }).fill("And in Pune?");
  await expect(page.getByRole("button", { name: "Send" })).toBeDisabled();
  await page.getByLabel("Message", { exact: true }).press("Enter");
  await expect(jobs(page)).toHaveCount(3, { timeout: 10_000 });
  await expect(page.locator('.bubble[data-role="user"]')).toHaveCount(1);
  await expect(page.getByLabel("Message", { exact: true })).toHaveValue(/^And in Pune\?\n?$/); // on a phone, Enter is a new line
});

test("the page with jobs is accessible and fits the window", async ({ page }) => {
  await page.goto("/");
  await choose(page, "%PDF-1.7 made up");
  await expect(jobs(page)).toHaveCount(3);
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(violations.map((found) => `${found.id}: ${found.nodes.map((node) => node.target).join(", ")}`)).toEqual([]);
  const wider = await page.evaluate(() => {
    const box = document.querySelector(".messages")!;
    const { scrollWidth, scrollHeight } = document.documentElement;
    return [scrollWidth - window.innerWidth, scrollHeight - window.innerHeight, box.scrollWidth - box.clientWidth];
  });
  expect(wider).toEqual([0, 0, 0]); // only the messages scroll, never the page
});
