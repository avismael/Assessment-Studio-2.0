/**
 * F4 AI settings tab UI-contract test.
 *
 * Intercepts the API with page.route and serves the documented
 * `GET|PUT /api/v1/tenants/{tid}/ai/settings` shapes:
 * `{provider, effective_provider, deployment_provider, daily_job_quota,
 * effective_quota, deployment_quota, used_today, limit_reached,
 * timeout_seconds}`. The deployment default is `synthetic`, the tenant starts
 * as `inherit`, so the settings screen must show where each value comes from.
 *
 * It is NOT proof of the real backend audit, tenant isolation or cookies; the
 * parent runs it at the integration seam with `/app/f4` mounted.
 */
import { expect, test } from "@playwright/test";
import type { Page, Route } from "@playwright/test";

const tenant = "00000000-0000-4000-8000-000000000001";
const csrf = "f4-settings-ui-contract-csrf-token-not-a-real-secret";
const userId = "70000000-0000-4000-8000-000000000002";

const deploymentProvider = "synthetic";
const deploymentQuota = 50;
const timeoutSeconds = 15;

type Provider = "inherit" | "disabled" | "synthetic";

interface ApiCall {
  method: string;
  path: string;
  body: Record<string, unknown> | null;
  csrf: string | null;
}

function json(body: unknown, status = 200) {
  return {
    status,
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  };
}

async function bodyOf(route: Route): Promise<Record<string, unknown> | null> {
  try {
    return (route.request().postDataJSON() as Record<string, unknown>) ?? null;
  } catch {
    return null;
  }
}

interface MockOptions {
  roles?: string[];
  provider?: Provider;
  dailyJobQuota?: number | null;
  usedToday?: number;
  /** Forces the PUT answer, even for a valid body. */
  putFailure?: { status: number; code: string };
}

async function mockApi(page: Page, options: MockOptions = {}) {
  const roles = options.roles ?? ["admin"];
  const session = { user_id: userId, tenant_id: tenant, roles, csrf_token: csrf };
  const calls: ApiCall[] = [];

  const state: { provider: Provider; dailyJobQuota: number | null; usedToday: number } = {
    provider: options.provider ?? "inherit",
    dailyJobQuota: options.dailyJobQuota ?? null,
    usedToday: options.usedToday ?? 3,
  };

  function settingsView() {
    const effectiveProvider =
      state.provider === "inherit" ? deploymentProvider : state.provider;
    const effectiveQuota = state.dailyJobQuota ?? deploymentQuota;
    return {
      provider: state.provider,
      effective_provider: effectiveProvider,
      deployment_provider: deploymentProvider,
      daily_job_quota: state.dailyJobQuota,
      effective_quota: effectiveQuota,
      deployment_quota: deploymentQuota,
      used_today: state.usedToday,
      limit_reached: state.usedToday >= effectiveQuota,
      timeout_seconds: timeoutSeconds,
    };
  }

  const prefix = `/api/v1/tenants/${tenant}`;

  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const method = request.method();
    const path = url.pathname;
    const body = method === "GET" ? null : await bodyOf(route);
    calls.push({ method, path, body, csrf: request.headers()["x-csrf-token"] ?? null });

    if (path === "/api/v1/auth/login" && method === "POST") return route.fulfill(json(session));
    if (path === "/api/v1/auth/me" && method === "GET") return route.fulfill(json(session));
    if (path === `${prefix}/subjects` && method === "GET") return route.fulfill(json([]));

    if (path === `${prefix}/ai/settings` && method === "GET") {
      return route.fulfill(json(settingsView()));
    }

    if (path === `${prefix}/ai/settings` && method === "PUT") {
      if (options.putFailure) {
        return route.fulfill(
          json({ code: options.putFailure.code, message: "rejected" }, options.putFailure.status),
        );
      }
      const provider = body?.provider;
      const quota = body?.daily_job_quota ?? null;
      const providerOk =
        provider === "inherit" || provider === "disabled" || provider === "synthetic";
      const quotaOk =
        quota === null ||
        (typeof quota === "number" &&
          Number.isInteger(quota) &&
          quota >= 0 &&
          quota <= 10000);
      if (!providerOk || !quotaOk) {
        return route.fulfill(json({ code: "invalid_request", message: "invalid" }, 422));
      }
      state.provider = provider as Provider;
      state.dailyJobQuota = quota as number | null;
      return route.fulfill(json(settingsView()));
    }

    return route.fulfill(json({ code: "not_mocked", message: `Unmocked ${method} ${path}` }, 500));
  });

  return {
    calls,
    matched: (suffix: string, method?: string) =>
      calls.filter(
        (call) => call.path.endsWith(suffix) && (method === undefined || call.method === method),
      ),
  };
}

async function signInIfNeeded(page: Page) {
  const loginHeading = page.getByRole("heading", { name: "Entrar a la demo F1" });
  if (!(await loginHeading.count())) return;
  await page.getByLabel("Correo").fill("admin@demo.test");
  await page.getByLabel("Contraseña", { exact: true }).fill("synthetic-password");
  await page.getByLabel("Institución").selectOption(tenant);
  await page.getByRole("button", { name: "Entrar", exact: true }).click();
  await expect(loginHeading).toBeHidden();
}

async function openWorkspace(page: Page) {
  await page.goto("/app");
  await signInIfNeeded(page);
  await page.goto("/app/f4");
  await signInIfNeeded(page);
  await expect(
    page.getByRole("heading", { level: 1, name: "Asistente de IA y biblioteca" }),
  ).toBeVisible();
}

async function openSettings(page: Page) {
  await openWorkspace(page);
  await page.getByRole("tab", { name: "Configuración" }).click();
  await expect(page.getByRole("tab", { name: "Configuración" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(page.getByRole("heading", { level: 2, name: "Configuración de la IA" })).toBeVisible();
}

test("administration sees the settings tab with the effective values and their origin", async ({
  page,
}) => {
  await mockApi(page);
  await openSettings(page);

  await expect(page.getByText("Proveedor efectivo: Sintético (sin red)")).toBeVisible();
  await expect(page.getByText("Origen del proveedor: Entorno del despliegue")).toBeVisible();
  await expect(
    page.getByText("Valor predeterminado del despliegue: Sintético (sin red)"),
  ).toBeVisible();
  await expect(page.getByText(`Tiempo máximo por trabajo: ${timeoutSeconds} segundos`)).toBeVisible();
  await expect(page.getByText("Uso de hoy: 3 de 50 trabajos")).toBeVisible();
  await expect(page.getByText(/nunca pide ni guarda claves de API/)).toBeVisible();
  await expect(
    page.getByText(/Deshabilitar la IA no impide rendir, entregar ni calificar un examen/),
  ).toBeVisible();
  await expect(page.getByText(/Un cupo de 0 bloquea todos los trabajos/)).toBeVisible();
  await expect(page.getByRole("radio", { name: "Heredar del entorno" })).toBeChecked();
  await expect(page.getByLabel("Proveedor de IA")).toHaveValue("inherit");
});

test("choosing Deshabilitado saves with the CSRF token and shows the new effective provider", async ({
  page,
}) => {
  const api = await mockApi(page);
  await openSettings(page);

  await page.getByLabel("Proveedor de IA").selectOption("disabled");
  await page.getByRole("button", { name: "Guardar configuración" }).click();

  await expect(page.getByText(/Configuración guardada/)).toBeVisible();
  await expect(page.getByText("Proveedor efectivo: Deshabilitado")).toBeVisible();
  await expect(page.getByText("Origen del proveedor: Institución")).toBeVisible();

  const puts = api.matched("/ai/settings", "PUT");
  expect(puts).toHaveLength(1);
  expect(puts[0].body).toEqual({ provider: "disabled", daily_job_quota: null });
  expect(puts[0].csrf).toBe(csrf);
  // The save is followed by a fresh read of the server state.
  expect(api.matched("/ai/settings", "GET").length).toBeGreaterThanOrEqual(2);
});

test("a custom daily quota saves and the usage line updates", async ({ page }) => {
  const api = await mockApi(page);
  await openSettings(page);

  await page.getByRole("radio", { name: "Usar un cupo propio" }).check();
  await page.getByLabel("Cupo diario propio").fill("12");
  await page.getByRole("button", { name: "Guardar configuración" }).click();

  await expect(page.getByText("Uso de hoy: 3 de 12 trabajos")).toBeVisible();
  await expect(page.getByText(/Configuración guardada/)).toBeVisible();

  const puts = api.matched("/ai/settings", "PUT");
  expect(puts).toHaveLength(1);
  expect(puts[0].body).toEqual({ provider: "inherit", daily_job_quota: 12 });
});

test("limit_reached renders a warning about the daily limit", async ({ page }) => {
  await mockApi(page, { dailyJobQuota: 3, usedToday: 3 });
  await openSettings(page);

  await expect(page.getByText("Uso de hoy: 3 de 3 trabajos")).toBeVisible();
  await expect(page.getByText(/Límite diario alcanzado/)).toBeVisible();
});

test("a teacher does not see the settings tab", async ({ page }) => {
  await mockApi(page, { roles: ["teacher"] });
  await openWorkspace(page);

  await expect(page.getByRole("tab", { name: "Generar ítems" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Biblioteca curada" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Configuración" })).toHaveCount(0);
});

test("the four existing tabs stay unchanged and keyboard navigation still works", async ({
  page,
}) => {
  await mockApi(page, { roles: ["teacher"] });
  await openWorkspace(page);

  for (const name of [
    "Generar ítems",
    "Revisar candidatos",
    "Sugerir puntuación",
    "Biblioteca curada",
  ]) {
    await expect(page.getByRole("tab", { name })).toBeVisible();
  }

  await page.getByRole("tab", { name: "Generar ítems" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Revisar candidatos" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
});

test("a 403 explains that only administration can change the settings", async ({ page }) => {
  await mockApi(page, {
    putFailure: { status: 403, code: "permission_denied" },
  });
  await openSettings(page);

  await page.getByLabel("Proveedor de IA").selectOption("disabled");
  await page.getByRole("button", { name: "Guardar configuración" }).click();

  await expect(
    page.getByText("Solo la administración puede cambiar la configuración de IA de la institución."),
  ).toBeVisible();
  await expect(page.getByText("permission_denied")).toBeVisible();
});

test("a 422 explains the accepted quota range", async ({ page }) => {
  await mockApi(page);
  await openSettings(page);

  await page.getByRole("radio", { name: "Usar un cupo propio" }).check();
  await page.getByLabel("Cupo diario propio").fill("10001");
  await page.getByRole("button", { name: "Guardar configuración" }).click();

  await expect(
    page.getByText(
      "El servidor rechazó la configuración: el cupo diario debe ser un número entero entre 0 y 10000.",
    ),
  ).toBeVisible();
  await expect(page.getByText("invalid_request")).toBeVisible();
});
