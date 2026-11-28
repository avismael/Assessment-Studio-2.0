/**
 * F1 demo UI-contract test.
 *
 * This test intercepts the API with page.route: it proves the demo talks to the
 * documented endpoints and handles their envelopes. It is NOT proof that the
 * real backend, cookies, CSRF or database work. Only a manual run against a
 * seeded disposable API verifies that.
 */
import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

const northTenant = "00000000-0000-4000-8000-000000000001";
const csrfToken = "ui-contract-csrf-token-not-a-real-secret";

const group = {
  id: "20000000-0000-4000-8000-000000000001",
  subject_id: "10000000-0000-4000-8000-000000000001",
  school_year: 2026,
  grade: "7",
  section: "A",
};

const subject = {
  id: "10000000-0000-4000-8000-000000000001",
  code: "MATH",
  name: "Matemática",
};

const enrollment = {
  student_id: "80000000-0000-4000-8000-000000000001",
  external_id: "00123",
  first_name: "Ana",
  last_name: "Lopez",
  accommodation: { extra_time_percent: 25, read_aloud: true },
};

const version = {
  id: "30000000-0000-4000-8000-000000000001",
  subject_id: subject.id,
  label: "Malla demo 2026",
  version: 1,
  created_at: "2026-01-15T00:00:00Z",
};

const curriculum = {
  ...version,
  units: [
    {
      id: "40000000-0000-4000-8000-000000000001",
      code: "U1",
      name: "Números y operaciones",
      position: 0,
      objectives: [
        {
          id: "50000000-0000-4000-8000-000000000001",
          statement: "Resolver operaciones básicas",
          position: 0,
          indicators: [
            {
              id: "60000000-0000-4000-8000-000000000001",
              statement: "Calcula sumas y restas",
              position: 0,
            },
          ],
        },
      ],
    },
  ],
};

function json(body: unknown, status = 200) {
  return {
    status,
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  };
}

async function mockDemoApi(page: Page, options: { login?: () => unknown } = {}) {
  const calls: string[] = [];
  let loginBody: unknown = null;

  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const method = request.method();
    calls.push(`${method} ${url.pathname}${url.search}`);

    if (url.pathname === "/api/v1/auth/login" && method === "POST") {
      loginBody = request.postDataJSON();
      return route.fulfill(json(options.login?.() ?? {
        user_id: "70000000-0000-4000-8000-000000000001",
        tenant_id: northTenant,
        roles: ["admin"],
        csrf_token: csrfToken,
      }));
    }
    if (url.pathname === `/api/v1/tenants/${northTenant}/groups` && method === "GET") {
      return route.fulfill(json([group]));
    }
    if (url.pathname === `/api/v1/tenants/${northTenant}/subjects` && method === "GET") {
      return route.fulfill(json([subject]));
    }
    if (
      url.pathname === `/api/v1/tenants/${northTenant}/groups/${group.id}/enrollments` &&
      method === "GET"
    ) {
      return route.fulfill(json([enrollment]));
    }
    if (url.pathname === `/api/v1/tenants/${northTenant}/curriculum` && method === "GET") {
      return route.fulfill(json([version]));
    }
    if (
      url.pathname === `/api/v1/tenants/${northTenant}/curriculum/${version.id}` &&
      method === "GET"
    ) {
      return route.fulfill(json(curriculum));
    }
    return route.fulfill(
      json({ code: "not_mocked", message: `Unmocked ${method} ${url.pathname}` }, 500),
    );
  });

  return {
    calls,
    get loginBody() {
      return loginBody;
    },
  };
}

async function signIn(page: Page) {
  await page.goto("/app");
  await page.getByLabel("Correo").fill("admin@demo.test");
  await page.getByLabel("Contraseña", { exact: true }).fill("synthetic-password");
  await page.getByLabel("Institución").selectOption(northTenant);
  await page.getByRole("button", { name: "Entrar", exact: true }).click();
}

test("demo login reaches the dashboard and tabs expose the four sections", async ({ page }) => {
  const api = await mockDemoApi(page);

  await page.goto("/app");
  await expect(page).toHaveTitle("Demo F1 | Assessment Studio 2.0");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Entrar a la demo F1");

  await signIn(page);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Panel de la demo");
  expect(api.loginBody).toMatchObject({
    email: "admin@demo.test",
    tenant_id: northTenant,
  });
  await expect(page.getByRole("link", { name: "Demo F1" })).toHaveAttribute("aria-current", "page");

  const groupsTab = page.getByRole("tab", { name: "Grupos" });
  const rosterTab = page.getByRole("tab", { name: "Nómina" });
  await expect(groupsTab).toHaveAttribute("aria-selected", "true");
  const groupRow = page.getByRole("row").filter({ hasText: "Matemática" });
  await expect(groupRow).toContainText("2026");
  await expect(groupRow).toContainText(group.id);

  await groupsTab.focus();
  await page.keyboard.press("ArrowRight");
  await expect(rosterTab).toBeFocused();
  await expect(rosterTab).toHaveAttribute("aria-selected", "true");
  await expect(page.getByText("Ana Lopez")).toBeVisible();
  await expect(page.getByText("00123")).toBeVisible();

  await page.getByRole("tab", { name: "Adecuaciones" }).click();
  await expect(page.getByLabel("Tiempo extra (%) Ana Lopez")).toBeVisible();

  await page.getByRole("tab", { name: "Currículo" }).click();
  await expect(page.getByRole("heading", { name: "Currículo" })).toBeVisible();
  await expect(page.getByText("Números y operaciones")).toBeVisible();
  await expect(page.getByText("Calcula sumas y restas")).toBeVisible();

  const storage = await page.evaluate(() => ({
    local: Object.entries(localStorage).map(([key, value]) => `${key}=${value}`),
    session: Object.entries(sessionStorage).map(([key, value]) => `${key}=${value}`),
    body: document.body.innerText,
  }));
  expect(storage.local.join("\n")).not.toContain(csrfToken);
  expect(storage.session).toEqual([]);
  expect(storage.body).not.toContain(csrfToken);
});

test("a 401 invalid_session returns to login without keeping the CSRF token", async ({ page }) => {
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.pathname === "/api/v1/auth/login") {
      return route.fulfill(json({
        user_id: "70000000-0000-4000-8000-000000000001",
        tenant_id: northTenant,
        roles: ["admin"],
        csrf_token: csrfToken,
      }));
    }
    return route.fulfill(
      json({ code: "invalid_session", message: "Valid staff session required" }, 401),
    );
  });

  await signIn(page);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Entrar a la demo F1");
  await expect(page.getByRole("alert")).toContainText("sesión");

  const local = await page.evaluate(() =>
    Object.entries(localStorage).map(([key, value]) => `${key}=${value}`).join("\n"),
  );
  expect(local).not.toContain(csrfToken);
});

test("an import rejected with 422 shows the API envelope and never claims success", async ({ page }) => {
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const method = request.method();
    if (url.pathname === "/api/v1/auth/login") {
      return route.fulfill(json({
        user_id: "70000000-0000-4000-8000-000000000001",
        tenant_id: northTenant,
        roles: ["admin"],
        csrf_token: csrfToken,
      }));
    }
    if (url.pathname.endsWith("/groups") && method === "GET") {
      return route.fulfill(json([group]));
    }
    if (url.pathname.endsWith("/subjects")) {
      return route.fulfill(json([subject]));
    }
    if (url.pathname.endsWith("/enrollments")) {
      return route.fulfill(json([]));
    }
    if (url.pathname.endsWith("/imports") && url.searchParams.get("mode") === "preview") {
      return route.fulfill(
        json({ code: "import_invalid", message: "Roster contains invalid rows" }, 422),
      );
    }
    return route.fulfill(json({ code: "not_mocked", message: "Unmocked call" }, 500));
  });

  await signIn(page);
  await page.getByRole("tab", { name: "Nómina" }).click();
  await page.getByLabel("Archivo CSV").setInputFiles({
    name: "nomina.csv",
    mimeType: "text/csv",
    buffer: Buffer.from("nie,first_name,last_name\n00123,Ana,Lopez\n"),
  });
  await page.getByRole("button", { name: "Previsualizar" }).click();

  await expect(page.getByRole("alert")).toContainText("import_invalid");
  await expect(page.getByRole("alert")).toContainText("Roster contains invalid rows");
  await expect(page.getByRole("button", { name: "Confirmar importación" })).toBeDisabled();
  await expect(page.getByText("Importación confirmada")).toHaveCount(0);
});

test("the demo stays usable at 360px in dark theme", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
  await mockDemoApi(page);
  await page.goto("/app");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "assessment-dark");
  await expect(page.getByRole("button", { name: "Tema oscuro" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );

  await signIn(page);
  await expect(page.getByRole("heading", { name: "Panel de la demo" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360);
  const rosterTab = page.getByRole("tab", { name: "Nómina" });
  const box = await rosterTab.boundingBox();
  expect(box?.height ?? 0).toBeGreaterThanOrEqual(44);
  await rosterTab.click();
  await expect(page.getByText("00123")).toBeVisible();
});
