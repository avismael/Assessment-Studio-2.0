import { defineConfig } from "@playwright/test";

const port = 4173;
const baseURL = `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: "./tests",
  outputDir: process.env.SMOKE_OUTPUT_DIR ?? "test-results",
  reporter: "list",
  workers: 2,
  use: { baseURL, locale: "es-SV" },
  projects: [
    { name: "chromium", use: { browserName: "chromium" } },
    { name: "firefox", use: { browserName: "firefox" } },
    { name: "webkit", use: { browserName: "webkit" } },
  ],
  webServer: { command: `npm run preview -- --port ${port}`, url: baseURL },
});
