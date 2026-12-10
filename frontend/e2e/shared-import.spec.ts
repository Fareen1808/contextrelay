import { expect, test } from "@playwright/test";

test("preview and import a ChatGPT share with redaction", async ({ page }) => {
  const link = "https://chatgpt.com/share/62ad74cc-1338-8001-8271-1160b5cf3c32";
  const digest = "a".repeat(64);
  const requests: unknown[] = [];
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (!path.endsWith("/import-link")) {
      await route.fulfill({ json: path.endsWith("/settings") ? {} : [] });
      return;
    }
    const request = route.request().postDataJSON();
    requests.push(request);
    await route.fulfill({ json: {
      id: request.preview ? null : "imported-fixture",
      title: "Shared widget design",
      message_count: 1,
      original_tokens: 19,
      messages: [{ id: "m1", role: "user", content: "Use widget_id and contact [REDACTED].", order: 0 }],
      branches: [],
      documents: [],
      preview_digest: request.preview ? digest : undefined,
    } });
  });

  await page.goto("/import");
  await page.getByRole("button", { name: "Import link", exact: true }).click();
  await page.getByLabel("Shared conversation URL").fill(link);
  await page.getByRole("button", { name: "Fetch Conversation" }).click();
  await expect(page.getByText("Shared widget design", { exact: true })).toBeVisible();
  await expect(page.getByText("1 messages · 19 tokens")).toBeVisible();
  await expect(page.getByText("Use widget_id and contact [REDACTED].")).toBeVisible();
  await page.getByRole("button", { name: "Import conversation", exact: true }).click();
  await expect(page.locator('a[href="/generate?conversation=imported-fixture"]')).toHaveText("Generate context");
  expect(requests).toEqual([
    { url: link, redact: true, preview: true },
    { url: link, redact: true, preview: false, preview_digest: digest },
  ]);
});
