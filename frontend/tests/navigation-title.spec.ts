import { expect, test } from "@playwright/test";

const workspaceTitles: ReadonlyArray<[string, string]> = [
  ["/app", "Panel"],
  ["/app/guia", "Guía"],
  ["/app/f2", "Evaluaciones"],
  ["/app/f3", "Soporte en vivo"],
  ["/app/f4", "Asistente de IA"],
  ["/app/f5", "Papel y QR"],
  ["/app/f6", "Libro y analítica"],
  ["/app/f7", "Classroom"],
];

test("the home page keeps the base title", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveTitle("Assessment Studio 2.0");
});

test("each application route maps its product title", async ({ page }) => {
  for (const [path, title] of workspaceTitles) {
    await page.goto(path);
    await expect(page).toHaveTitle(`${title} | Assessment Studio 2.0`);
    await expect(page.getByRole("heading", { level: 1, name: "Iniciar sesión" })).toBeVisible();
  }
});

test("an unknown URL retains the not-found title", async ({ page }) => {
  await page.goto("/no-existe");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Página no encontrada");
  await expect(page).toHaveTitle("Página no encontrada | Assessment Studio 2.0");
});
