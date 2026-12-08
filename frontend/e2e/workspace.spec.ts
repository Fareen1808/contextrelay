import { expect, test } from "@playwright/test";

test("sample import, generation, source review, exclusion and Markdown export", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Launch workspace" }).click();
  await page.getByRole("link", { name: "Import conversation" }).first().click();
  await page.getByRole("button", { name: "Try a sample" }).click();
  await expect(page.getByText("13 messages", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: "Import conversation" }).click();
  await page.getByRole("link", { name: "Generate context" }).last().click();
  await page.getByLabel("Next task").fill("Implement JWT authentication for GET /api/releases");
  await page.getByRole("button", { name: "Generate context" }).click();
  await expect(page.getByText("Context package generated")).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download" }).click();
  expect((await download).suggestedFilename()).toBe("contextrelay.md");
  await page.getByRole("link", { name: "Inspect, edit and exclude records" }).click();
  const record = page.locator(".record").filter({ hasText: "Require JWT authentication" }).first();
  await expect(record).toBeVisible();
  await record.getByRole("button", { name: "m7", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Original source" }).locator("..").locator("..")).toContainText("Require JWT");
  await record.getByRole("button", { name: "Exclude", exact: true }).click();
  await expect(record.getByRole("button", { name: "Restore" })).toBeVisible();
  await page.getByRole("link", { name: "Overview" }).click();
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Delete", exact: true }).first().click();
  await expect(page.getByText("Conversation deleted")).toBeVisible();
});

test("mobile workspace navigation and persisted theme", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/workspace");
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await page.getByRole("button", { name: "Toggle color theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page.getByRole("heading", { name: "Settings", exact: true })).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});
