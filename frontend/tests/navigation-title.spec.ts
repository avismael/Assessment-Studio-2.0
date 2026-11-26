import { expect, test } from "@playwright/test";

test("every accepted guide URL has the guide title and current link", async ({ page }) => {
  for (const path of ["/guia", "/guia/", "/GUIA"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Guía de la base");
    await expect(page.getByRole("link", { name: "Guía", exact: true }))
      .toHaveAttribute("aria-current", "page");
    await expect(page).toHaveTitle("Guía de la base | Assessment Studio 2.0");
  }
});

test("an unknown URL retains the not-found title", async ({ page }) => {
  await page.goto("/no-existe");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Página no encontrada");
  await expect(page).toHaveTitle("Página no encontrada | Assessment Studio 2.0");
});
