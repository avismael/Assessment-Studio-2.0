/**
 * Print proof for F5.
 *
 * Uses a real document captured from `GET .../print/{variant}` (synthetic
 * data) and renders it with the browser: every supported question body must be
 * present and `page.pdf()` must paginate one sheet per answer page.
 */
import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const document = readFileSync(
  fileURLToPath(new URL("./fixtures/f5-print.html", import.meta.url)),
  "utf8",
);
const sheetCount = (document.match(/class="answer-sheet"/g) ?? []).length;

test("the print document keeps every question body and paginates per answer sheet", async ({
  page,
  browserName,
}) => {
  await page.route("**/print-fixture", (route) =>
    route.fulfill({
      status: 200,
      contentType: "text/html; charset=utf-8",
      body: document,
    }),
  );
  await page.goto("/print-fixture");

  await expect(page.locator(".question")).toHaveCount(8);
  await expect(page.locator(".match-list")).toHaveCount(2);
  await expect(page.locator(".answer-sheet")).toHaveCount(sheetCount);
  expect(await page.locator("style").first().textContent()).toContain("@page");
  await expect(page.locator(".print-header")).toBeVisible();
  expect(document).toContain("1/2");
  expect(document).not.toMatch(/answer_key|"correct"|"pairs"|"order":/);

  test.skip(browserName !== "chromium", "page.pdf is Chromium-only");
  const pdf = await page.pdf({ format: "A4", printBackground: true });
  const pages = (pdf.toString("latin1").match(/\/Type\s*\/Page[^s]/g) ?? []).length;
  expect(pages).toBeGreaterThanOrEqual(sheetCount + 1);
  expect(pages).toBeLessThanOrEqual(sheetCount + 3);
});
