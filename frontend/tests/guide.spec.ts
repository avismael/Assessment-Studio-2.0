import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

const tenant = "00000000-0000-4000-8000-000000000001";
const csrfToken = "guide-csrf-token-not-a-real-secret";

const workspaces = [
  "Evaluaciones",
  "Soporte en vivo",
  "Asistente de IA",
  "Papel y QR",
  "Libro y analítica",
  "Classroom",
];

function json(body: unknown, status = 200) {
  return {
    status,
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  };
}

async function mockApi(page: Page) {
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.pathname === "/api/v1/auth/login") {
      return route.fulfill(
        json({
          user_id: "70000000-0000-4000-8000-000000000001",
          tenant_id: tenant,
          roles: ["admin"],
          csrf_token: csrfToken,
        }),
      );
    }
    if (url.pathname.endsWith("/groups") && request.method() === "GET") {
      return route.fulfill(json([]));
    }
    if (url.pathname.endsWith("/subjects") && request.method() === "GET") {
      return route.fulfill(json([]));
    }
    return route.fulfill(
      json({ code: "not_mocked", message: `Unmocked ${request.method()} ${url.pathname}` }, 500),
    );
  });
}

async function signIn(page: Page) {
  await page.goto("/app");
  await page.getByLabel("Correo").fill("admin@demo.test");
  await page.getByLabel("Contraseña", { exact: true }).fill("synthetic-password");
  await page.getByLabel("Institución").selectOption(tenant);
  await page.getByRole("button", { name: "Entrar", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Panel" })).toBeVisible();
}

test("the legacy public guide redirects into the application and shows the login form", async ({
  page,
}) => {
  for (const path of ["/guia", "/guia/", "/GUIA"]) {
    await page.goto(path);
    await expect(page).toHaveURL(/\/app\/guia$/);
    await expect(page).toHaveTitle("Guía | Assessment Studio 2.0");
    await expect(page.getByRole("heading", { level: 1, name: "Iniciar sesión" })).toBeVisible();
  }
});

test("the guide is reachable only from the authenticated panel and maps the workspaces", async ({
  page,
}) => {
  await mockApi(page);
  await signIn(page);

  await page.getByRole("link", { name: "Guía", exact: true }).click();
  await expect(page).toHaveURL(/\/app\/guia$/);
  await expect(page).toHaveTitle("Guía | Assessment Studio 2.0");
  await expect(page.getByRole("heading", { level: 1, name: "Guía" })).toBeVisible();

  for (const workspace of workspaces) {
    await expect(page.getByText(workspace, { exact: true })).toBeVisible();
  }
  for (const section of ["Materias", "Grupos", "Nómina", "Adecuaciones", "Currículo", "Invitaciones"]) {
    await expect(page.getByRole("heading", { level: 3, name: section })).toBeVisible();
  }

  await expect(
    page.getByText("El servidor decide el plazo: el navegador no puede extenderlo.", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("Ninguna clave de respuesta viaja al navegador.", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("La ausencia no es cero.", { exact: true })).toBeVisible();
  await expect(page.getByText("La IA nunca decide la nota final.", { exact: true })).toBeVisible();

  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(violations.map(({ id, nodes }) => ({ id, targets: nodes.map((node) => node.target) }))).toEqual([]);
});
