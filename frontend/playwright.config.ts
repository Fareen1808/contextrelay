import { defineConfig } from "@playwright/test";

const chromium = process.env.RELAY_CHROMIUM_PATH;
export default defineConfig({
  testDir: "./e2e",
  use: {
    baseURL: process.env.RELAY_TEST_BASE_URL ?? "http://localhost:3000",
    browserName: "chromium",
    launchOptions: chromium ? { executablePath: chromium } : {},
  },
});
