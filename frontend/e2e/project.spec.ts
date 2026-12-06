import { expect, test } from "@playwright/test";
import path from "node:path";

// Screenshots are written into the project's docs/screenshots folder. The key comes from the environment
// (the local .env value) and is never stored in this file.
const SHOTS = process.env.P41_SCREENSHOT_DIR || path.resolve(__dirname, "../../docs/screenshots");
const KEY = process.env.P41_OPERATOR_KEY || process.env.P41_API_KEY || process.env.P41_E2E_KEY || "";

async function connect(page: import("@playwright/test").Page) {
  await page.getByLabel("API key").fill(KEY);
  await page.getByRole("button", { name: "Connect" }).click();
  await expect(page.getByLabel("API key")).toHaveValue("");
  await expect(page.locator(".session-line")).toBeVisible();
  await expect(page.getByRole("button", { name: "Start run" })).toBeEnabled();
}

test.beforeAll(() => {
  if (!KEY) throw new Error("P41_OPERATOR_KEY is required for operator browser scenarios");
});

test("run lab: start a run and see the animated trace waterfall", async ({ page }) => {
  await page.goto("/");
  await connect(page);
  await page.getByRole("button", { name: "Start run" }).click();
  const rows = page.locator(".waterfall-row");
  await expect(rows.first()).toBeVisible({ timeout: 15000 });
  expect(await rows.count()).toBeGreaterThanOrEqual(8);
  await expect(page.getByRole("status")).toContainText("Completed");
  await expect(page.locator(".waterfall-row").filter({ hasText: "execute_tool calculator" })).toBeVisible();
  await page.locator(".waterfall-row").filter({ hasText: "chat fixture-planner-v1" }).first().click();
  await expect(page.locator(".span-detail").first()).toContainText("gen_ai.usage.input_tokens");
  await page.screenshot({ path: path.join(SHOTS, "run-lab.png"), fullPage: true });
  await page.locator(".trace-waterfall").screenshot({ path: path.join(SHOTS, "trace-waterfall.png") });
});

test("runs with failures show their termination reason on the page", async ({ page }) => {
  await page.goto("/");
  await connect(page);
  await page.getByLabel("Scenario").selectOption("slow-timeout");
  await page.getByRole("button", { name: "Start run" }).click();
  // Each attempt waits the 2 second attempt timeout, so the run takes several seconds.
  await expect(page.locator(".outcome-line")).toContainText("Dependency failed", { timeout: 30000 });
  await expect(page.locator(".waterfall-row").filter({ hasText: "execute_tool flaky_service" }).first()).toBeVisible();
  await page.screenshot({ path: path.join(SHOTS, "failure-trace.png") });
});

test("operations page aggregates outcomes and spans", async ({ page }) => {
  await page.goto("/");
  await connect(page);
  await page.getByRole("button", { name: "Operations" }).click();
  await expect(page.getByText("Spans stored")).toBeVisible();
  await page.screenshot({ path: path.join(SHOTS, "operations.png"), fullPage: true });
});

test("knowledge base pages and the API explorer", async ({ page }) => {
  await page.goto("/");
  await connect(page);
  await page.getByRole("button", { name: "About this Project" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "About this Project" })).toBeVisible();
  await page.screenshot({ path: path.join(SHOTS, "knowledge-about.png"), fullPage: true });
  await page.getByRole("button", { name: "Code Explained" }).click();
  await expect(page.locator(".source-code")).toContainText("def create_app");
  await page.screenshot({ path: path.join(SHOTS, "code-explained.png"), fullPage: true });
  await page.getByRole("button", { name: "API Explorer" }).click();
  await expect(page.getByText("/v1/runs").first()).toBeVisible();
  await page.screenshot({ path: path.join(SHOTS, "api-explorer.png"), fullPage: true });
  await page.getByRole("button", { name: "Check My Understanding" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Check My Understanding" })).toBeVisible();
  const questions = page.locator("article.question");
  await expect(questions.nth(6)).toBeVisible();
  const count = await questions.count();
  expect(count).toBeGreaterThanOrEqual(7);
  for (let index = 0; index < count; index += 1) await questions.nth(index).getByRole("button").first().click();
  await page.getByRole("button", { name: `Check all ${count} answers` }).click();
  await expect(page.locator(".quiz-score[role='status']")).toContainText(`/ ${count} correct`);
  await page.screenshot({ path: path.join(SHOTS, "understanding.png"), fullPage: true });
});

test("the page never shows the API key", async ({ page }) => {
  await page.goto("/");
  await connect(page);
  await page.getByRole("button", { name: "Operations" }).click();
  expect(await page.content()).not.toContain(KEY);
});

test("phone width: the run lab has no horizontal scroll", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await connect(page);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
  await page.screenshot({ path: path.join(SHOTS, "mobile.png"), fullPage: true });
});
