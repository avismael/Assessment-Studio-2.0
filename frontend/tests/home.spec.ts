import { expect, test } from "@playwright/test";

const workspaces = [
  "Evaluaciones",
  "Soporte en vivo",
  "Asistente de IA",
  "Papel y QR",
  "Libro y analítica",
  "Classroom",
];

test("the home page presents purpose, entry point, moments, workspaces and privacy", async ({
  page,
}) => {
  await page.goto("/");

  await expect(page).toHaveTitle("Assessment Studio 2.0");
  await expect(
    page.getByRole("heading", {
      level: 1,
      name: "Del banco de preguntas al libro de notas.",
    }),
  ).toBeVisible();

  const entry = page.getByRole("link", { name: "Ingresar al panel" });
  await expect(entry.first()).toHaveAttribute("href", "/app");
  await expect(entry.last()).toHaveAttribute("href", "/app");

  for (const moment of ["Preparar", "Aplicar", "Revisar"]) {
    await expect(page.getByRole("heading", { level: 3, name: moment, exact: true })).toBeVisible();
  }

  for (const workspace of workspaces) {
    await expect(page.getByRole("heading", { level: 3, name: workspace })).toBeVisible();
  }

  for (const promise of [
    /solo ve sus propios datos/i,
    /claves de respuesta.*servidor/i,
    /sin cámara ni biometría/i,
    /IA está deshabilitada por defecto/i,
  ]) {
    await expect(page.getByText(promise)).toBeVisible();
  }

  await expect(page.getByText(/demostración|vista previa|\bdemo\b/i)).toHaveCount(0);
});

test("the landing tour works by keyboard at 320px and the student link opens the real portal", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await page.goto("/");
  await page.getByRole("link", { name: "Explorar el recorrido" }).click();
  await expect(page).toHaveURL(/\/#recorrido$/);

  const tour = page.getByRole("region", { name: "Así se usa" });
  await expect(tour).toBeFocused();
  await expect(tour.getByText("Vista ilustrativa")).toBeVisible();
  await expect(tour.getByText("Banco de preguntas")).toBeVisible();

  const prepare = tour.getByRole("button", { name: "Preparar" });
  const apply = tour.getByRole("button", { name: "Aplicar" });
  const review = tour.getByRole("button", { name: "Revisar" });
  await expect(prepare).toHaveAttribute("aria-pressed", "true");
  await page.keyboard.press("Tab");
  await expect(prepare).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(apply).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(apply).toHaveAttribute("aria-pressed", "true");
  await expect(prepare).toHaveAttribute("aria-pressed", "false");
  await expect(tour.getByText("Evaluación en curso")).toBeVisible();
  await expect(tour.getByText("¿Cómo se llama el paso del agua líquida a vapor?")).toBeVisible();

  await page.keyboard.press("Tab");
  await expect(review).toBeFocused();
  await page.keyboard.press("Space");
  await expect(review).toHaveAttribute("aria-pressed", "true");
  await expect(apply).toHaveAttribute("aria-pressed", "false");
  await expect(tour.getByText("Resultados del período")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);

  await page.getByRole("link", { name: "Abrir portal estudiantil" }).click();
  await expect(page).toHaveURL(/\/app\/estudiante$/);
  await expect(page.getByRole("heading", { name: "Ingresar a la evaluación" })).toBeVisible();
});

test("a shared tour link lands on the tour after the app renders", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 750 });
  await page.goto("/#recorrido");
  const tour = page.getByRole("region", { name: "Así se usa" });
  await expect(tour).toBeFocused();
  await expect(tour).toBeInViewport();
});
