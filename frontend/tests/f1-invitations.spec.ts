/**
 * F1 invitation UI-contract test.
 *
 * This test intercepts the API with page.route: it proves the invitation screens
 * call the documented endpoints, read the token from the URL hash and handle the
 * {code, message} envelope. It is NOT proof that the real backend, cookies, CSRF,
 * token expiry or database work. Only a manual run against a seeded disposable API
 * verifies that.
 */
import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

const northTenant = "00000000-0000-4000-8000-000000000001";
const csrfToken = "ui-contract-csrf-token-not-a-real-secret";
const invitationToken = "invite-token-ui-contract-0123456789abcdef";
const inviteeEmail = "nueva.docente@demo.test";
const inviteePassword = "synthetic-password-12";

const subject = {
  id: "10000000-0000-4000-8000-000000000001",
  code: "MATH",
  name: "Matemática",
};

const group = {
  id: "20000000-0000-4000-8000-000000000001",
  subject_id: subject.id,
  school_year: 2026,
  grade: "7",
  section: "A",
};

const pendingInvitation = {
  id: "90000000-0000-4000-8000-000000000001",
  email: "pendiente@demo.test",
  role: "teacher",
  created_at: "2026-11-20T00:00:00Z",
  expires_at: "2999-01-01T00:00:00Z",
  accepted_at: null,
};

const expiredInvitation = {
  id: "90000000-0000-4000-8000-000000000002",
  email: "vencida@demo.test",
  role: "director",
  created_at: "2026-10-01T00:00:00Z",
  expires_at: "2000-01-01T00:00:00Z",
  accepted_at: null,
};

const acceptedInvitation = {
  id: "90000000-0000-4000-8000-000000000003",
  email: "aceptada@demo.test",
  role: "curator",
  created_at: "2026-11-01T00:00:00Z",
  expires_at: "2999-02-01T00:00:00Z",
  accepted_at: "2026-11-02T00:00:00Z",
};

function json(body: unknown, status = 200) {
  return {
    status,
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  };
}

interface MockOptions {
  roles?: string[];
  invitations?: unknown[];
  createStatus?: number;
  createBody?: unknown;
  acceptStatus?: number;
  acceptBody?: unknown;
}

async function mockInvitationApi(page: Page, options: MockOptions = {}) {
  const calls: string[] = [];
  let inviteBody: unknown = null;
  let acceptRequestBody: unknown = null;
  let loginRequestBody: unknown = null;
  const roles = options.roles ?? ["admin"];

  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const method = request.method();
    calls.push(`${method} ${url.pathname}`);

    if (url.pathname === "/api/v1/auth/login" && method === "POST") {
      loginRequestBody = request.postDataJSON();
      return route.fulfill(json({
        user_id: "70000000-0000-4000-8000-000000000001",
        tenant_id: northTenant,
        roles,
        csrf_token: csrfToken,
      }));
    }
    if (url.pathname === `/api/v1/tenants/${northTenant}/invitations` && method === "GET") {
      return route.fulfill(json(options.invitations ?? []));
    }
    if (url.pathname === `/api/v1/tenants/${northTenant}/invitations` && method === "POST") {
      inviteBody = request.postDataJSON();
      if (options.createStatus && options.createStatus >= 400) {
        return route.fulfill(
          json(
            options.createBody ?? { code: "invitation_conflict", message: "La invitación ya existe." },
            options.createStatus,
          ),
        );
      }
      return route.fulfill(json({
        id: "90000000-0000-4000-8000-000000000009",
        email: inviteeEmail,
        role: "teacher",
        expires_at: "2026-12-05T00:00:00Z",
        token: invitationToken,
      }, 201));
    }
    if (url.pathname === "/api/v1/auth/invitations/accept" && method === "POST") {
      acceptRequestBody = request.postDataJSON();
      if (options.acceptStatus && options.acceptStatus >= 400) {
        return route.fulfill(
          json(
            options.acceptBody ?? {
              code: "invalid_invitation",
              message: "La invitación no es válida o venció.",
            },
            options.acceptStatus,
          ),
        );
      }
      return route.fulfill(json({
        tenant_id: northTenant,
        email: inviteeEmail,
        roles: ["teacher"],
      }));
    }
    if (url.pathname === `/api/v1/tenants/${northTenant}/groups` && method === "GET") {
      return route.fulfill(json([group]));
    }
    if (url.pathname === `/api/v1/tenants/${northTenant}/subjects` && method === "GET") {
      return route.fulfill(json([subject]));
    }
    return route.fulfill(
      json({ code: "not_mocked", message: `Unmocked ${method} ${url.pathname}` }, 500),
    );
  });

  return {
    calls,
    get inviteBody() {
      return inviteBody;
    },
    get acceptRequestBody() {
      return acceptRequestBody;
    },
    get loginRequestBody() {
      return loginRequestBody;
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

function readStorage(page: Page) {
  return page.evaluate(() => ({
    local: Object.entries(localStorage).map(([key, value]) => `${key}=${value}`).join("\n"),
    session: Object.entries(sessionStorage).map(([key, value]) => `${key}=${value}`).join("\n"),
  }));
}

test("an admin creates an invitation and sees the one-time token and hash link", async ({ page }) => {
  const api = await mockInvitationApi(page, {
    invitations: [pendingInvitation, expiredInvitation, acceptedInvitation],
  });

  await signIn(page);
  await expect(page).toHaveTitle("Demo F1 | Assessment Studio 2.0");

  const tab = page.getByRole("tab", { name: "Invitaciones" });
  await expect(tab).toBeVisible();
  await tab.click();
  await expect(page.getByRole("heading", { name: "Invitaciones", level: 2 })).toBeVisible();

  await page.getByLabel("Correo").fill(inviteeEmail);
  await page.getByLabel("Rol", { exact: true }).selectOption("teacher");
  await page.getByRole("button", { name: "Crear invitación" }).click();

  await expect(page.getByText(invitationToken, { exact: true })).toBeVisible();
  await expect(page.getByText(/no se volverá a mostrar/i)).toBeVisible();
  await expect(page.getByLabel("Enlace de aceptación")).toHaveValue(
    new RegExp(`/app/accept#token=${invitationToken}$`),
  );

  const table = page.locator("table");
  await expect(table).not.toContainText(invitationToken);
  for (const status of ["Pendiente", "Vencida", "Aceptada"]) {
    await expect(table).toContainText(status);
  }
  await expect(table).toContainText(pendingInvitation.email);
  await expect(table).toContainText(acceptedInvitation.email);

  expect(api.inviteBody).toMatchObject({ email: inviteeEmail, role: "teacher" });

  const storage = await readStorage(page);
  expect(storage.local).not.toContain(invitationToken);
  expect(storage.local).not.toContain(csrfToken);
  expect(storage.session).not.toContain(invitationToken);
});

test("a non-admin member does not see the Invitaciones tab", async ({ page }) => {
  await mockInvitationApi(page, { roles: ["teacher"] });
  await signIn(page);

  await expect(page.getByRole("heading", { name: "Panel de la demo" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Invitaciones" })).toHaveCount(0);
});

test("accepting with a token hash logs in and lands on the dashboard", async ({ page }) => {
  const api = await mockInvitationApi(page, { roles: ["teacher"] });

  await page.goto(`/app/accept#token=${invitationToken}`);
  await expect(page).toHaveTitle("Demo F1 | Assessment Studio 2.0");
  await expect(page.getByRole("heading", { name: "Aceptar invitación" })).toBeVisible();

  await page.getByLabel("Contraseña", { exact: true }).fill(inviteePassword);
  await page.getByLabel("Confirmar contraseña").fill(inviteePassword);
  await page.getByRole("button", { name: "Aceptar invitación" }).click();

  await expect(page.getByRole("heading", { name: "Panel de la demo" })).toBeVisible();
  await expect(page).toHaveURL(/\/app$/);
  expect(api.acceptRequestBody).toMatchObject({
    token: invitationToken,
    password: inviteePassword,
  });
  expect(api.loginRequestBody).toMatchObject({
    email: inviteeEmail,
    password: inviteePassword,
    tenant_id: northTenant,
  });

  const storage = await readStorage(page);
  expect(storage.local).not.toContain(invitationToken);
  expect(storage.local).not.toContain(inviteePassword);
  expect(storage.session).not.toContain(invitationToken);
  expect(storage.session).not.toContain(inviteePassword);
});

test("an invalid or expired token shows the envelope and never logs in", async ({ page }) => {
  const api = await mockInvitationApi(page, {
    acceptStatus: 400,
    acceptBody: { code: "invalid_invitation", message: "La invitación no es válida o venció." },
  });

  await page.goto(`/app/accept#token=${invitationToken}`);
  await page.getByLabel("Contraseña", { exact: true }).fill(inviteePassword);
  await page.getByLabel("Confirmar contraseña").fill(inviteePassword);
  await page.getByRole("button", { name: "Aceptar invitación" }).click();

  const alert = page.getByRole("alert").filter({ hasText: "invalid_invitation" });
  await expect(alert).toContainText("invalid_invitation");
  await expect(alert).toContainText("La invitación no es válida o venció.");
  await expect(page.getByRole("heading", { name: "Entrar a la demo F1" })).toHaveCount(0);
  expect(api.calls).not.toContain("POST /api/v1/auth/login");
});

test("the accept form enforces twelve characters and a matching confirmation", async ({ page }) => {
  const api = await mockInvitationApi(page);

  await page.goto(`/app/accept#token=${invitationToken}`);
  await page.getByLabel("Contraseña", { exact: true }).fill("short");
  await page.getByLabel("Confirmar contraseña").fill("short");
  await page.getByRole("button", { name: "Aceptar invitación" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "12 caracteres" })).toBeVisible();

  await page.getByLabel("Contraseña", { exact: true }).fill(inviteePassword);
  await page.getByLabel("Confirmar contraseña").fill(`${inviteePassword}-different`);
  await page.getByRole("button", { name: "Aceptar invitación" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "no coinciden" })).toBeVisible();

  expect(api.calls).not.toContain("POST /api/v1/auth/invitations/accept");
});

test("a tokenless accept visit shows an error and a login link", async ({ page }) => {
  await mockInvitationApi(page);

  await page.goto("/app/accept");
  await expect(page).toHaveTitle("Demo F1 | Assessment Studio 2.0");
  await expect(page.getByRole("heading", { name: "Aceptar invitación" })).toBeVisible();

  const alert = page.getByRole("alert").filter({ hasText: "no incluye un token" });
  await expect(alert).toBeVisible();
  await expect(page.getByLabel("Contraseña", { exact: true })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Ir al inicio de sesión" })).toHaveAttribute(
    "href",
    "/app",
  );
});
