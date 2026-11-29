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
      name: /Preparar, aplicar y revisar evaluaciones/i,
    }),
  ).toBeVisible();

  const entry = page.getByRole("link", { name: "Ingresar al panel" });
  await expect(entry.first()).toHaveAttribute("href", "/app");
  await expect(entry.last()).toHaveAttribute("href", "/app");

  for (const moment of ["Preparar", "Aplicar", "Revisar"]) {
    await expect(page.getByRole("heading", { level: 2, name: new RegExp(`^${moment}$`) })).toBeVisible();
  }

  for (const workspace of workspaces) {
    await expect(page.getByRole("heading", { level: 3, name: workspace })).toBeVisible();
  }

  for (const promise of [
    /solo ve sus propios datos/i,
    /claves de respuesta.*backend/i,
    /sin cámara ni biometría/i,
    /IA está deshabilitada por defecto/i,
  ]) {
    await expect(page.getByText(promise)).toBeVisible();
  }

  await expect(page.getByText(/demostración|vista previa|\bdemo\b/i)).toHaveCount(0);
});
