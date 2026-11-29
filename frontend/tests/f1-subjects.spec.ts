/**
 * F1 subjects panel contract.
 *
 * Administration creates the institution catalogue; a teacher sees it and is
 * told who to ask. The server enforces `MANAGE_SUBJECTS = {admin}`, so the UI
 * must not offer a form the API would reject.
 */
import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

const tenant = "00000000-0000-4000-8000-000000000001";
const csrf = "f1-subjects-csrf-not-a-real-secret";
const subject = {
  id: "10000000-0000-4000-8000-000000000001",
  code: "MATH",
  name: "Matemática",
};
const created = {
  id: "10000000-0000-4000-8000-000000000002",
  code: "SCI",
  name: "Ciencias",
};

async function mockApi(page: Page, roles: string[]) {
  const session = { user_id: "70000000-0000-4000-8000-000000000001", tenant_id: tenant, roles, csrf_token: csrf };
  const calls: Array<{ method: string; path: string; body: string }> = [];
  const catalogue = [subject];
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    calls.push({ method: request.method(), path, body: request.postData() ?? "" });
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

    if (path === "/api/v1/auth/login" || path === "/api/v1/auth/me") return json(session);
    if (path.endsWith("/subjects") && request.method() === "GET") return json(catalogue);
    if (path.endsWith("/subjects") && request.method() === "POST") {
      catalogue.push(created);
      return json(created, 201);
    }
    if (path.endsWith("/groups")) return json([]);
    return json([]);
  });
  return calls;
}

async function openSubjects(page: Page, roles: string[]) {
  const calls = await mockApi(page, roles);
  await page.goto("/app");
  const heading = page.getByRole("heading", { name: "Entrar a la demo F1" });
  if (await heading.count()) {
    await page.getByLabel("Correo").fill("admin@demo.test");
    await page.getByLabel("Contraseña", { exact: true }).fill("synthetic-password");
    await page.getByLabel("Institución").selectOption(tenant);
    await page.getByRole("button", { name: "Entrar", exact: true }).click();
    await expect(heading).toBeHidden();
  }
  await page.getByRole("tab", { name: "Materias" }).click();
  return calls;
}

test("administration creates a subject and the list refreshes", async ({ page }) => {
  const calls = await openSubjects(page, ["admin"]);

  await expect(page.getByRole("heading", { name: "Materias", exact: true })).toBeVisible();
  await expect(page.getByRole("row").filter({ hasText: "Matemática" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Nueva materia" })).toBeVisible();

  await page.getByLabel("Código").fill("sci");
  await page.getByLabel("Nombre").fill("Ciencias");
  await page.getByRole("button", { name: "Crear materia" }).click();

  await expect(page.getByText("Materia creada: Ciencias (SCI).")).toBeVisible();
  await expect(page.getByRole("row").filter({ hasText: "Ciencias" })).toBeVisible();

  const post = calls.find(
    (call) => call.method === "POST" && call.path.endsWith("/subjects"),
  );
  expect(post?.body).toBe(JSON.stringify({ code: "SCI", name: "Ciencias" }));
});

test("a teacher reads the catalogue and gets no create form", async ({ page }) => {
  await openSubjects(page, ["teacher"]);

  await expect(page.getByRole("row").filter({ hasText: "Matemática" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Nueva materia" })).toHaveCount(0);
  await expect(
    page.getByText("Solo administración puede crear materias", { exact: false }),
  ).toBeVisible();
});
