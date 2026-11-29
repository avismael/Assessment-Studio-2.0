/**
 * T14 iframe notice UI-contract test.
 *
 * Serves an embedding page fixture that frames `/app/estudiante` and proves the
 * student portal shows the "open in its own tab" notice without trying to escape
 * the frame or navigate the parent. It also proves the notice is absent when the
 * portal is opened directly, and that the user-initiated link opens a new tab
 * while the embedding page stays in place.
 *
 * It is NOT proof of a real institutional embedding policy or of browser
 * security boundaries; it is a UI contract.
 */
import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

const fixturePath = "/embed-fixture.html";
const frameTitle = "Portal estudiantil embebido";

const embeddingPage = `<!doctype html>
<html lang="es">
  <head>
    <meta charset="utf-8" />
    <title>Página que embebe el portal</title>
  </head>
  <body>
    <h1>Página que embebe el portal</h1>
    <p>Este marco simula un sitio externo que carga el portal estudiantil.</p>
    <iframe title="${frameTitle}" src="/app/estudiante" width="960" height="720"></iframe>
  </body>
</html>`;

async function openEmbeddingFixture(page: Page) {
  await page.route(`**${fixturePath}`, (route) =>
    route.fulfill({
      status: 200,
      headers: { "content-type": "text/html; charset=utf-8" },
      body: embeddingPage,
    }),
  );
  await page.goto(fixturePath);
  const frame = page.frameLocator(`iframe[title="${frameTitle}"]`);
  await expect(frame.getByRole("heading", { name: "Ingresar a la evaluación" })).toBeVisible();
  return frame;
}

test("an embedded portal shows the own-tab notice and never navigates the parent", async ({
  page,
}) => {
  const frame = await openEmbeddingFixture(page);

  const notice = frame.getByRole("note");
  await expect(notice).toBeVisible();
  await expect(notice).toContainText("Abrí esta evaluación en su propia pestaña");
  await expect(notice).toContainText("No cerramos ni cambiamos la página que te contiene");
  await expect(notice).toContainText("Esta evaluación no se bloquea ni se cierra automáticamente");

  const link = frame.getByRole("link", { name: "Abrir en una pestaña nueva" });
  await expect(link).toHaveAttribute("target", "_blank");
  await expect(link).toHaveAttribute("rel", /noopener/);
  await expect(link).toHaveAttribute("rel", /noreferrer/);

  // Give the portal time to attempt any frame escape: the embedding page stays.
  await page.waitForTimeout(500);
  expect(new URL(page.url()).pathname).toBe(fixturePath);
  await expect(page.getByRole("heading", { name: "Página que embebe el portal" })).toBeVisible();
});

test("a directly opened portal shows no notice", async ({ page }) => {
  await page.goto("/app/estudiante");

  await expect(page.getByRole("heading", { name: "Ingresar a la evaluación" })).toBeVisible();
  await expect(page.getByRole("note")).toHaveCount(0);
});

test("the notice link opens the portal in a new tab without escaping the frame", async ({
  page,
}) => {
  const frame = await openEmbeddingFixture(page);

  const popupPromise = page.waitForEvent("popup");
  await frame.getByRole("link", { name: "Abrir en una pestaña nueva" }).click();
  const popup = await popupPromise;

  await popup.waitForLoadState("domcontentloaded");
  expect(new URL(popup.url()).pathname).toBe("/app/estudiante");
  await expect(popup.getByRole("note")).toHaveCount(0);
  await expect(popup.getByRole("heading", { name: "Ingresar a la evaluación" })).toBeVisible();

  expect(new URL(page.url()).pathname).toBe(fixturePath);
});
