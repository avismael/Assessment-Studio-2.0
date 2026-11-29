/**
 * F3 replace-item UI-contract test.
 *
 * Proves the timeline drawer reads the real `unanswered_items` shape, offers
 * that item's `replacement_candidates`, posts `replace_item` with the chosen
 * `question_version_id` and one Idempotency-Key, shows the audited result and
 * refetches the timeline. It also proves an item without candidates renders an
 * explanation instead of failing silently. It is NOT proof of the real hub,
 * cookies, authorization or database.
 */
import { expect, test } from "@playwright/test";
import type { Page, Route } from "@playwright/test";

const tenant = "00000000-0000-4000-8000-000000000001";
const csrf = "f3-replace-item-csrf-token-not-a-real-secret";
const userId = "70000000-0000-4000-8000-000000000001";
const assignmentId = "80000000-0000-4000-8000-000000000001";
const groupId = "20000000-0000-4000-8000-000000000001";
const attemptAna = "90000000-0000-4000-8000-000000000001";

const assignment = {
  id: assignmentId,
  group_id: groupId,
  exam_version_id: "50000000-0000-4000-8000-000000000001",
  version: 1,
  code: "ABC12345",
  starts_at: "2026-12-01T14:00:00Z",
  ends_at: "2026-12-01T16:00:00Z",
  duration_seconds: 3600,
  max_attempts: 1,
  policy: { order: "fixed", feedback: "score" },
  created_at: "2026-11-04T00:00:00Z",
};

const anaLopez = { external_id: "00123", first_name: "Ana", last_name: "López" };

const snapshot = {
  assignment,
  attempts: [
    {
      attempt_id: attemptAna,
      status: "active",
      student: anaLopez,
      connection: "connected",
      last_seen_at: "2026-12-01T14:10:00Z",
      paused: false,
      paused_at: null,
      deadline_at: "2026-12-01T15:10:00Z",
      answered: 1,
      total: 3,
      open_incidents: [],
      unread_messages: 0,
    },
  ],
};

const itemWithCandidates = {
  item_id: "a0000000-0000-4000-8000-000000000002",
  position: 1,
  type: "short_answer",
  stem: "Explicá el proceso de la fotosíntesis.",
  question_version_id: "e0000000-0000-4000-8000-000000000001",
  replacement_candidates: [
    {
      question_version_id: "e0000000-0000-4000-8000-000000000010",
      question_id: "d0000000-0000-4000-8000-000000000010",
      version: 2,
      stem: "Describí el ciclo del agua.",
      type: "short_answer",
      points: "2.00",
    },
    {
      question_version_id: "e0000000-0000-4000-8000-000000000011",
      question_id: "d0000000-0000-4000-8000-000000000011",
      version: 3,
      stem: "Nombrá tres estados de la materia.",
      type: "short_answer",
      points: "3.00",
    },
  ],
};

// Mirrors the probe payload: no trailing `question_version_id` and no
// `replacement_candidates` must not hide the item or fail silently.
const itemWithoutCandidates = {
  item_id: "a0000000-0000-4000-8000-000000000003",
  position: 2,
  type: "long_answer",
  stem: "Analizá el impacto ambiental del transporte.",
};

function timeline() {
  return {
    attempt: {
      attempt_id: attemptAna,
      status: "active",
      student: anaLopez,
      paused: false,
      paused_at: null,
      deadline_at: "2026-12-01T15:10:00Z",
      answered: 1,
      total: 3,
      unanswered_items: [itemWithCandidates, itemWithoutCandidates],
    },
    events: [],
    incidents: [],
    messages: [],
    commands: [],
  };
}

interface ApiCall {
  method: string;
  path: string;
  body: unknown;
  idempotencyKey: string | null;
}

function json(body: unknown, status = 200) {
  return {
    status,
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  };
}

async function bodyOf(route: Route): Promise<unknown> {
  try {
    return route.request().postDataJSON();
  } catch {
    return null;
  }
}

async function mockApi(page: Page) {
  const calls: ApiCall[] = [];
  let timelineCalls = 0;
  const session = { user_id: userId, tenant_id: tenant, roles: ["teacher"], csrf_token: csrf };

  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const method = request.method();
    const path = url.pathname;
    calls.push({
      method,
      path,
      body: method === "GET" ? null : await bodyOf(route),
      idempotencyKey: request.headers()["idempotency-key"] ?? null,
    });

    const prefix = `/api/v1/tenants/${tenant}`;
    if (path === "/api/v1/auth/login" && method === "POST") return route.fulfill(json(session));
    if (path === "/api/v1/auth/me" && method === "GET") return route.fulfill(json(session));
    if (path === `${prefix}/assignments` && method === "GET") {
      return route.fulfill(json([assignment]));
    }
    if (path === `${prefix}/assignments/${assignmentId}/live` && method === "GET") {
      return route.fulfill(json(snapshot));
    }
    if (path === `${prefix}/attempts/${attemptAna}/timeline` && method === "GET") {
      timelineCalls += 1;
      return route.fulfill(json(timeline()));
    }
    if (path === `${prefix}/attempts/${attemptAna}/commands` && method === "POST") {
      return route.fulfill(
        json({
          command_id: "f0000000-0000-4000-8000-000000000001",
          kind: "replace_item",
          status: "applied",
          result: {
            item_id: itemWithCandidates.item_id,
            question_version_id: itemWithCandidates.replacement_candidates[0].question_version_id,
          },
        }),
      );
    }
    return route.fulfill(json({ code: "not_mocked", message: `Unmocked ${method} ${path}` }, 500));
  });

  await page.routeWebSocket("**/ws/v1/assignments/**", (ws) => {
    ws.send(
      JSON.stringify({
        event_id: "f0000000-0000-4000-8000-000000000001",
        type: "snapshot",
        sequence: 1,
        occurred_at: new Date().toISOString(),
        payload: snapshot,
      }),
    );
  });

  return {
    calls,
    timelineCalls: () => timelineCalls,
    commands: () => calls.filter((call) => call.path.endsWith("/commands")),
  };
}

async function signInIfNeeded(page: Page) {
  const loginHeading = page.getByRole("heading", { name: "Entrar a la demo F1" });
  if (!(await loginHeading.count())) return;
  await page.getByLabel("Correo").fill("docente@demo.test");
  await page.getByLabel("Contraseña", { exact: true }).fill("synthetic-password");
  await page.getByLabel("Institución").selectOption(tenant);
  await page.getByRole("button", { name: "Entrar", exact: true }).click();
  await expect(loginHeading).toBeHidden();
}

async function openDrawer(page: Page) {
  await page.goto("/app");
  await signInIfNeeded(page);
  await page.goto("/app/f3");
  await signInIfNeeded(page);
  const heading = page.getByRole("heading", { level: 1, name: "Soporte en vivo" });
  if (!(await heading.isVisible().catch(() => false))) {
    const link = page.getByRole("link", { name: /F3|Soporte en vivo/i });
    if (await link.count()) await link.first().click();
  }
  await expect(heading).toBeVisible();
  await expect(page.getByRole("row").filter({ hasText: "Ana López" })).toBeVisible();
  await page.getByRole("button", { name: "Ver línea de tiempo de Ana López" }).click();
  const dialog = page.getByRole("dialog", { name: /Línea de tiempo/ });
  await expect(dialog).toBeVisible();
  return dialog;
}

test("replace_item lists candidates of the item, posts the chosen version and shows the audited result", async ({
  page,
}) => {
  const api = await mockApi(page);
  const dialog = await openDrawer(page);

  await dialog
    .getByRole("combobox", { name: "Tipo de comando", exact: true })
    .selectOption("replace_item");

  // The real unanswered_items shape has no trailing question_version_id filter:
  // both listed items must be selectable by position and stem.
  const itemSelect = dialog.getByRole("combobox", { name: "Ítem sin responder" });
  await expect(itemSelect).toBeVisible();
  await expect(itemSelect.locator("option")).toHaveCount(3);
  await expect(itemSelect).toContainText("Pregunta 2");
  await expect(itemSelect).toContainText("fotosíntesis");
  await expect(itemSelect).toContainText("Pregunta 3");

  await itemSelect.selectOption(itemWithCandidates.item_id);

  const candidateSelect = dialog.getByRole("combobox", { name: "Pregunta de repuesto" });
  await expect(candidateSelect).toBeVisible();
  await expect(candidateSelect.locator("option")).toHaveCount(3);
  await expect(candidateSelect).toContainText("Versión 2");
  await expect(candidateSelect).toContainText("ciclo del agua");
  await expect(candidateSelect).toContainText("2.00");
  await expect(candidateSelect).toContainText("Versión 3");

  await candidateSelect.selectOption(
    itemWithCandidates.replacement_candidates[1].question_version_id,
  );
  await dialog
    .getByRole("textbox", { name: "Motivo", exact: true })
    .fill("La pregunta original filtra la respuesta esperada");
  await dialog.getByRole("button", { name: "Registrar comando" }).click();

  await expect(
    dialog.getByText("Comando aplicado: Reemplazar ítem", { exact: false }),
  ).toBeVisible();
  await expect(dialog.getByText("registro", { exact: false })).toBeVisible();

  const commands = api.commands();
  expect(commands).toHaveLength(1);
  expect(commands[0].body).toEqual({
    kind: "replace_item",
    motive: "La pregunta original filtra la respuesta esperada",
    payload: {
      item_id: itemWithCandidates.item_id,
      question_version_id: itemWithCandidates.replacement_candidates[1].question_version_id,
    },
  });
  expect(commands[0].idempotencyKey).toMatch(/[!-~]{8,128}/);
  await expect.poll(() => api.timelineCalls()).toBeGreaterThanOrEqual(2);
});

test("an unanswered item without candidates explains that no replacement exists", async ({
  page,
}) => {
  await mockApi(page);
  const dialog = await openDrawer(page);

  await dialog
    .getByRole("combobox", { name: "Tipo de comando", exact: true })
    .selectOption("replace_item");
  await dialog
    .getByRole("combobox", { name: "Ítem sin responder" })
    .selectOption(itemWithoutCandidates.item_id);

  await expect(
    dialog.getByText("no tiene preguntas de repuesto", { exact: false }),
  ).toBeVisible();
  await expect(dialog.getByRole("combobox", { name: "Pregunta de repuesto" })).toHaveCount(0);
  await expect(
    dialog.getByText("nunca es automático", { exact: false }),
  ).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Registrar comando" })).toBeDisabled();
});
