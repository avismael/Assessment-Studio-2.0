/**
 * F6 analytics, gradebook, export and review-draft UI-contract test.
 *
 * Intercepts the API with `page.route` and serves the shapes of
 * `backend/app/analytics/api.py` and `backend/app/gradebook/api.py`: the
 * analytics view carries `n`, per-item indicators with `null` plus a
 * machine-readable `reason` and distractor `share` values; policies are
 * versioned with `status`, weights that must sum 100 and slug categories;
 * entries carry `absent|pending|confirmed` with string points and the totals
 * are the server's per-student list; the CSV exports through the session and
 * the review draft returns only the new draft id and item count.
 *
 * It is NOT proof of the database, the real Cronbach alpha, cookies or
 * server-side authorization; the parent runs it at the integration seam with
 * `/app/f6` mounted.
 */
import { expect, test } from "@playwright/test";
import type { Page, Route } from "@playwright/test";

const tenant = "00000000-0000-4000-8000-000000000001";
const csrf = "f6-ui-contract-csrf-not-a-real-secret";
const userId = "70000000-0000-4000-8000-000000000001";
const groupId = "e0000000-0000-4000-8000-000000000001";
const assignmentId = "d0000000-0000-4000-8000-000000000001";
const examVersionId = "f0000000-0000-4000-8000-000000000001";
const studentAnaId = "b0000000-0000-4000-8000-000000000001";
const studentBetoId = "b0000000-0000-4000-8000-000000000002";
const studentCarlaId = "b0000000-0000-4000-8000-000000000003";
const studentDiegoId = "b0000000-0000-4000-8000-000000000004";

const session = {
  user_id: userId,
  tenant_id: tenant,
  roles: ["teacher"],
  csrf_token: csrf,
};

const assignment = {
  id: assignmentId,
  group_id: groupId,
  exam_version_id: examVersionId,
  version: 1,
  code: "COD-7A",
  starts_at: "2026-11-28T08:00:00Z",
  ends_at: "2026-11-28T12:00:00Z",
  duration_seconds: 3600,
  max_attempts: 2,
  policy: { order: "fixed", feedback: "score" },
  created_at: "2026-11-27T10:00:00Z",
};

const group = {
  id: groupId,
  subject_id: "a0000000-0000-4000-8000-000000000001",
  school_year: 2026,
  grade: "7",
  section: "A",
};

const enrollments = [
  {
    student_id: studentAnaId,
    external_id: "00123",
    first_name: "Ana",
    last_name: "Pérez",
    accommodation: { extra_time_percent: 0, read_aloud: false },
  },
  {
    student_id: studentBetoId,
    external_id: "00124",
    first_name: "Beto",
    last_name: "Ramírez",
    accommodation: { extra_time_percent: 0, read_aloud: false },
  },
  {
    student_id: studentCarlaId,
    external_id: "00125",
    first_name: "Carla",
    last_name: "Mejía",
    accommodation: { extra_time_percent: 0, read_aloud: false },
  },
  {
    student_id: studentDiegoId,
    external_id: "00126",
    first_name: "Diego",
    last_name: "Aguilar",
    accommodation: { extra_time_percent: 0, read_aloud: false },
  },
];

interface MockAnalyticsItem {
  item_id: string;
  position: number;
  type: string;
  max_points: string;
  correct_rate: number | null;
  partial_rate: number | null;
  answered: number;
  distractors: Array<{ option_id: string; count: number; share: number }> | null;
  difficulty: number | null;
  discrimination: number | null;
  flags: string[];
  reason: string | null;
}

const analyticsItems: MockAnalyticsItem[] = [
  {
    item_id: "i1",
    position: 0,
    type: "single_choice",
    max_points: "1.00",
    correct_rate: 0.8,
    partial_rate: 0.8,
    answered: 10,
    distractors: [
      { option_id: "o1", count: 4, share: 0.4 },
      { option_id: "o2", count: 6, share: 0.6 },
    ],
    // difficulty is the achievement proportion p: 0.80 means easy.
    difficulty: 0.8,
    discrimination: 0.45,
    flags: [],
    reason: null,
  },
  {
    item_id: "i2",
    position: 1,
    type: "short_answer",
    max_points: "2.00",
    correct_rate: 0.25,
    partial_rate: 0.25,
    answered: 8,
    distractors: null,
    difficulty: 0.25,
    discrimination: null,
    flags: ["hard"],
    reason: "insufficient_n",
  },
  {
    item_id: "i3",
    position: 2,
    type: "multiple_choice",
    max_points: "2.00",
    correct_rate: 0.75,
    partial_rate: 0.75,
    answered: 10,
    distractors: [{ option_id: "o3", count: 3, share: 0.3 }],
    // 75 % of the attempts answered correctly: not a hard item.
    difficulty: 0.75,
    discrimination: null,
    flags: [],
    reason: "no_variance",
  },
  {
    item_id: "i4",
    position: 3,
    type: "true_false",
    max_points: "1.00",
    correct_rate: 0.2,
    partial_rate: 0.2,
    answered: 10,
    distractors: null,
    // Hard by the 35 % threshold even without the server flag.
    difficulty: 0.2,
    discrimination: 0.1,
    flags: [],
    reason: null,
  },
];

const analyticsView = {
  assignment: {
    id: assignmentId,
    group_id: groupId,
    exam_version_id: examVersionId,
    version: 1,
    code: "COD-7A",
    starts_at: "2026-11-28T08:00:00Z",
    ends_at: "2026-11-28T12:00:00Z",
  },
  policy: "last",
  n: { eligible: 12, answered: 10, missing: 2 },
  items: analyticsItems,
  reliability: { alpha: null, k: 3, n: 8, reason: "insufficient_n" },
  generated_at: "2026-11-29T15:00:00Z",
};

const publishedPolicy = {
  id: "pol-1",
  period_label: "2026-1",
  version: 1,
  status: "published",
  weights: [
    { category: "evaluaciones", weight: 40 },
    { category: "tareas", weight: 60 },
  ],
  absent_as_zero: false,
  recovery_precedence: "original",
  created_by: userId,
  created_at: "2026-11-20T10:00:00Z",
  published_at: "2026-11-21T10:00:00Z",
};

function entry(
  overrides: Record<string, unknown>,
): Record<string, unknown> {
  return {
    id: "ent-1",
    policy_id: "pol-1",
    student_id: studentAnaId,
    period_label: "2026-1",
    category: "evaluaciones",
    source: "evaluation",
    assignment_id: assignmentId,
    attempt_id: "attempt-1",
    label: "Evaluación de período",
    points: null,
    max_points: "10.00",
    status: "confirmed",
    supersedes_id: null,
    created_at: "2026-11-25T10:00:00Z",
    ...overrides,
  };
}

const seedEntries = [
  entry({ id: "ent-1", points: "8.00" }),
  entry({
    id: "ent-2",
    category: "tareas",
    source: "manual",
    assignment_id: null,
    attempt_id: null,
    label: "Tarea de período",
    points: "7.00",
  }),
  entry({
    id: "ent-3",
    student_id: studentBetoId,
    category: "tareas",
    source: "manual",
    assignment_id: null,
    attempt_id: null,
    label: "Tarea de refuerzo",
    points: null,
    max_points: "10.00",
    status: "pending",
  }),
  entry({
    id: "ent-4",
    student_id: studentCarlaId,
    category: "tareas",
    source: "manual",
    assignment_id: null,
    attempt_id: null,
    label: "Tarea de refuerzo",
    points: null,
    max_points: "10.00",
    status: "absent",
  }),
  entry({
    id: "ent-5",
    student_id: studentDiegoId,
    category: "evaluaciones",
    points: "0.00",
  }),
];

const seedTotals = [
  {
    student_id: studentAnaId,
    external_id: "00123",
    first_name: "Ana",
    last_name: "Pérez",
    weighted: "7.40",
    final: "7.40",
    pending: [],
    absent: [],
    confirmed: 2,
  },
  {
    student_id: studentBetoId,
    external_id: "00124",
    first_name: "Beto",
    last_name: "Ramírez",
    weighted: null,
    final: null,
    pending: ["Tarea de refuerzo"],
    absent: [],
    confirmed: 0,
  },
  {
    student_id: studentCarlaId,
    external_id: "00125",
    first_name: "Carla",
    last_name: "Mejía",
    weighted: null,
    final: null,
    pending: [],
    absent: ["Tarea de refuerzo"],
    confirmed: 0,
  },
  {
    student_id: studentDiegoId,
    external_id: "00126",
    first_name: "Diego",
    last_name: "Aguilar",
    weighted: "0.00",
    final: "0.00",
    pending: [],
    absent: [],
    confirmed: 1,
  },
];

interface ApiCall {
  method: string;
  path: string;
  search: string;
  body: Record<string, unknown> | null;
  csrf: string | null;
}

interface PolicyInputBody {
  period_label?: string;
  weights?: Array<{ category: string; weight: number }>;
  absent_as_zero?: boolean;
  recovery_precedence?: string;
}

interface MockOptions {
  roles?: string[];
  seedPolicies?: boolean;
  seedEntries?: boolean;
}

interface MockApi {
  calls: ApiCall[];
  policies: Array<Record<string, unknown>>;
  entries: Array<Record<string, unknown>>;
}

function json(body: unknown, status = 200) {
  return {
    status,
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  };
}

function recordOf(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

async function bodyOf(route: Route): Promise<Record<string, unknown> | null> {
  try {
    return (route.request().postDataJSON() as Record<string, unknown>) ?? null;
  } catch {
    return null;
  }
}

async function mockApi(page: Page, options: MockOptions = {}): Promise<MockApi> {
  const calls: ApiCall[] = [];
  const issuedSession = { ...session, roles: options.roles ?? session.roles };
  let policies: Array<Record<string, unknown>> = options.seedPolicies
    ? [{ ...publishedPolicy }]
    : [];
  const entries: Array<Record<string, unknown>> = options.seedEntries
    ? seedEntries.map((row) => ({ ...row }))
    : [];
  let policyCounter = policies.length;
  let entryCounter = entries.length;
  const prefix = `/api/v1/tenants/${tenant}`;

  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const method = request.method();
    const path = url.pathname;
    const body = method === "GET" ? null : await bodyOf(route);
    calls.push({
      method,
      path,
      search: url.search,
      body,
      csrf: request.headers()["x-csrf-token"] ?? null,
    });

    if (path === "/api/v1/auth/login" && method === "POST") {
      return route.fulfill(json(issuedSession));
    }
    if (path === "/api/v1/auth/me" && method === "GET") {
      return route.fulfill(json(issuedSession));
    }
    if (path === `${prefix}/assignments` && method === "GET") {
      return route.fulfill(json([assignment]));
    }
    if (path === `${prefix}/groups` && method === "GET") {
      return route.fulfill(json([group]));
    }
    if (path === `${prefix}/groups/${groupId}/enrollments` && method === "GET") {
      return route.fulfill(json(enrollments));
    }
    if (path === `${prefix}/assignments/${assignmentId}/attempts` && method === "GET") {
      return route.fulfill(
        json([
          {
            student_id: studentAnaId,
            external_id: "00123",
            first_name: "Ana",
            last_name: "Pérez",
            attempt_id: "attempt-1",
            status: "graded",
            started_at: "2026-11-28T08:05:00Z",
            submitted_at: "2026-11-28T09:00:00Z",
            last_seen_at: null,
            earned_points: "8.00",
            max_points: "10.00",
            score: "8.00",
          },
        ]),
      );
    }
    if (path === `${prefix}/assignments/${assignmentId}/analytics` && method === "GET") {
      return route.fulfill(json(analyticsView));
    }

    if (path === `${prefix}/gradebook/policies` && method === "GET") {
      return route.fulfill(json(policies));
    }
    if (path === `${prefix}/gradebook/policies` && method === "POST") {
      const input = body as PolicyInputBody | null;
      policyCounter += 1;
      const created = {
        id: `pol-${policyCounter + 1}`,
        period_label: input?.period_label ?? "",
        version: 1,
        status: "draft",
        weights: input?.weights ?? [],
        absent_as_zero: input?.absent_as_zero ?? false,
        recovery_precedence: input?.recovery_precedence ?? "original",
        created_by: userId,
        created_at: "2026-11-29T15:10:00Z",
        published_at: null,
      };
      policies = [...policies, created];
      return route.fulfill(json(created, 201));
    }
    if (path.startsWith(`${prefix}/gradebook/policies/`) && method === "PATCH") {
      const policyId = decodeURIComponent(path.slice(`${prefix}/gradebook/policies/`.length));
      const index = policies.findIndex((row) => row.id === policyId);
      if (index < 0) return route.fulfill(json({ code: "policy_not_found" }, 404));
      if (policies[index].status === "published") {
        return route.fulfill(json({ code: "policy_published" }, 409));
      }
      const input = body as PolicyInputBody | null;
      const updated = {
        ...policies[index],
        period_label: input?.period_label ?? policies[index].period_label,
        weights: input?.weights ?? policies[index].weights,
        absent_as_zero: input?.absent_as_zero ?? policies[index].absent_as_zero,
        recovery_precedence:
          input?.recovery_precedence ?? policies[index].recovery_precedence,
      };
      policies = policies.map((row, position) => (position === index ? updated : row));
      return route.fulfill(json(updated));
    }
    if (
      path.startsWith(`${prefix}/gradebook/policies/`) &&
      path.endsWith("/publish") &&
      method === "POST"
    ) {
      const policyId = decodeURIComponent(
        path.slice(`${prefix}/gradebook/policies/`.length, -"/publish".length),
      );
      const index = policies.findIndex((row) => row.id === policyId);
      if (index < 0) return route.fulfill(json({ code: "policy_not_found" }, 404));
      const published = {
        ...policies[index],
        status: "published",
        published_at: "2026-11-29T15:20:00Z",
      };
      policies = policies.map((row, position) => (position === index ? published : row));
      return route.fulfill(json(published));
    }

    if (path === `${prefix}/gradebook/entries` && method === "POST") {
      entryCounter += 1;
      const input = recordOf(body);
      const created = entry({
        id: `ent-new-${entryCounter}`,
        policy_id: input.policy_id ?? null,
        student_id: input.student_id ?? "",
        period_label: input.period_label ?? "",
        category: input.category ?? "",
        source: input.source ?? "manual",
        assignment_id: input.assignment_id ?? null,
        attempt_id: input.attempt_id ?? null,
        label: input.label ?? "",
        points: input.points ?? null,
        max_points: input.max_points ?? "10.00",
        status: input.status ?? "pending",
        supersedes_id: input.supersedes_id ?? null,
        created_at: "2026-11-29T15:30:00Z",
      });
      entries.push(created);
      return route.fulfill(json(created, 201));
    }
    if (path === `${prefix}/gradebook` && method === "GET") {
      return route.fulfill(
        json({
          period: url.searchParams.get("period") ?? "2026-1",
          policy: publishedPolicy,
          entries,
          totals: seedTotals,
        }),
      );
    }
    if (path === `${prefix}/gradebook/export` && method === "GET") {
      const period = url.searchParams.get("period") ?? "periodo";
      return route.fulfill({
        status: 200,
        headers: {
          "content-type": "text/csv; charset=utf-8",
          "content-disposition": `attachment; filename="gradebook-${period}.csv"`,
        },
        body: "external_id,first,last,period,category,label,points,max,status,weighted\r\n",
      });
    }

    if (path === `${prefix}/assignments/${assignmentId}/review-draft` && method === "POST") {
      const itemIds = Array.isArray(body?.item_ids)
        ? body.item_ids.filter((row): row is string => typeof row === "string")
        : [];
      return route.fulfill(
        json(
          {
            draft_id: "assess-draft-1",
            review_draft_id: "review-draft-1",
            item_count: itemIds.length,
            item_ids: itemIds,
          },
          201,
        ),
      );
    }

    return route.fulfill(json({ code: "not_mocked", message: `Unmocked ${method} ${path}` }, 500));
  });

  return { calls, policies, entries };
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

async function openWorkspace(page: Page) {
  await page.goto("/app");
  await signInIfNeeded(page);
  await page.goto("/app/f6");
  await signInIfNeeded(page);
  await expect(
    page.getByRole("heading", { level: 1, name: "Libro, analítica y repaso" }),
  ).toBeVisible();
}

async function openTab(page: Page, name: string) {
  await page.getByRole("tab", { name }).click();
  await expect(page.getByRole("tab", { name })).toHaveAttribute("aria-selected", "true");
}

test("analytics shows n, per-item rates and a null indicator with its reason", async ({
  page,
}) => {
  await mockApi(page);
  await openWorkspace(page);

  await expect(page.getByRole("group", { name: "Intentos elegibles (n)" })).toContainText("12");
  await expect(page.getByRole("group", { name: "Intentos respondidos" })).toContainText("10");
  await expect(page.getByRole("group", { name: "Intentos faltantes" })).toContainText("2");

  const singleChoice = page.getByRole("row").filter({ hasText: "Selección simple" });
  await expect(singleChoice).toContainText("80 %");
  await expect(singleChoice).toContainText("0.45");

  const shortAnswer = page.getByRole("row").filter({ hasText: "Respuesta corta" });
  await expect(shortAnswer).toContainText("25 %");
  await expect(shortAnswer.getByText("No calculable")).toBeVisible();
  await expect(shortAnswer.getByText("insufficient_n", { exact: true })).toBeVisible();

  await expect(page.getByText("4 respuestas · 40 %")).toBeVisible();

  const reliability = page.getByRole("region", { name: "Confiabilidad" });
  await expect(reliability.getByText("No calculable")).toBeVisible();
  await expect(reliability.getByText("insufficient_n", { exact: true })).toBeVisible();
  await expect(reliability.getByText(/no prueba validez/i)).toBeVisible();

  await expect(page.getByText(/nunca reescribe una nota almacenada/i)).toBeVisible();
  await expect(page.getByText(/no afirma que la clave sea incorrecta/i)).toBeVisible();
});

test("policy creation validates that weights sum 100, edits a draft and publishes", async ({
  page,
}) => {
  const api = await mockApi(page, { roles: ["admin"], seedPolicies: true });
  await openWorkspace(page);
  await openTab(page, "Libro");

  const publishedRow = page.getByRole("row").filter({ hasText: "2026-1" });
  await expect(publishedRow).toContainText("Versión 1");
  await expect(publishedRow).toContainText("Publicada");

  await page.getByRole("button", { name: "Nueva política" }).click();
  await page.getByLabel("Período de la política").fill("2026-2");
  await page.getByRole("textbox", { name: "Categoría 1", exact: true }).fill("evaluaciones");
  await page.getByLabel("Peso de la categoría 1 en porcentaje").fill("40");
  await page.getByRole("button", { name: "Agregar categoría" }).click();
  await page.getByRole("textbox", { name: "Categoría 2", exact: true }).fill("tareas");
  await page.getByLabel("Peso de la categoría 2 en porcentaje").fill("50");

  await expect(page.getByText(/^Los pesos deben sumar 100 %\./)).toBeVisible();
  await expect(page.getByText(/Suma actual: 90 %/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Guardar borrador" })).toBeDisabled();

  await page.getByLabel("Peso de la categoría 2 en porcentaje").fill("60");
  await expect(page.getByText(/Suma actual: 100 %/)).toBeVisible();
  await page.getByRole("button", { name: "Guardar borrador" }).click();

  await expect
    .poll(() =>
      api.calls.filter(
        (call) => call.method === "POST" && call.path.endsWith("/gradebook/policies"),
      ).length,
    )
    .toBe(1);
  const create = api.calls.find(
    (call) => call.method === "POST" && call.path.endsWith("/gradebook/policies"),
  );
  expect(create?.csrf).toBe(csrf);
  expect(create?.body).toEqual({
    period_label: "2026-2",
    weights: [
      { category: "evaluaciones", weight: 40 },
      { category: "tareas", weight: 60 },
    ],
    absent_as_zero: false,
    recovery_precedence: "original",
  });

  const draftRow = page.getByRole("row").filter({ hasText: "2026-2" });
  await expect(draftRow).toContainText("Borrador");

  await draftRow.getByRole("button", { name: "Editar borrador" }).click();
  await page.getByLabel("Peso de la categoría 1 en porcentaje").fill("30");
  await page.getByLabel("Peso de la categoría 2 en porcentaje").fill("70");
  await page.getByRole("button", { name: "Guardar cambios" }).click();

  const patch = api.calls.find((call) => call.method === "PATCH");
  expect(patch?.csrf).toBe(csrf);
  expect(patch?.body).toEqual({
    period_label: "2026-2",
    weights: [
      { category: "evaluaciones", weight: 30 },
      { category: "tareas", weight: 70 },
    ],
    absent_as_zero: false,
    recovery_precedence: "original",
  });

  await page
    .getByRole("row")
    .filter({ hasText: "2026-2" })
    .getByRole("button", { name: "Publicar" })
    .click();
  await expect(
    page.getByText(/se congela y cualquier cambio exige una versión nueva/i),
  ).toBeVisible();
  await page.getByRole("button", { name: "Confirmar publicación" }).click();

  await expect
    .poll(() =>
      api.calls.filter(
        (call) => call.method === "POST" && call.path.endsWith("/publish"),
      ).length,
    )
    .toBe(1);
  const publish = api.calls.find(
    (call) => call.method === "POST" && call.path.endsWith("/publish"),
  );
  expect(publish?.csrf).toBe(csrf);
  await expect(page.getByRole("row").filter({ hasText: "2026-2" })).toContainText("Publicada");
  await expect(page.getByText(/Versión 1 publicada/i)).toBeVisible();
});

test("entries render pending, absent and a confirmed zero apart", async ({ page }) => {
  await mockApi(page, { seedPolicies: true, seedEntries: true });
  await openWorkspace(page);
  await openTab(page, "Libro");

  const entriesTable = page.getByRole("table", { name: /Entradas del libro por estudiante/i });

  const pendingRow = entriesTable.getByRole("row").filter({ hasText: "Beto Ramírez" });
  await expect(pendingRow).toContainText("Pendiente");
  await expect(pendingRow.getByRole("cell", { name: "—", exact: true }).first()).toBeVisible();
  await expect(pendingRow.getByRole("cell").filter({ hasText: /^\s*0\.00\s*$/ })).toHaveCount(0);

  const absentRow = entriesTable.getByRole("row").filter({ hasText: "Carla Mejía" });
  await expect(absentRow).toContainText("Ausente");
  await expect(absentRow.getByRole("cell", { name: "—", exact: true }).first()).toBeVisible();
  await expect(absentRow.getByRole("cell").filter({ hasText: /^\s*0\.00\s*$/ })).toHaveCount(0);

  const zeroRow = entriesTable
    .getByRole("row")
    .filter({ hasText: "Diego Aguilar" })
    .filter({ hasText: "0.00" });
  await expect(zeroRow).toContainText("Confirmada");
  await expect(zeroRow.getByRole("cell", { name: "0.00", exact: true })).toBeVisible();

  const confirmedRow = entriesTable
    .getByRole("row")
    .filter({ hasText: "Ana Pérez" })
    .filter({ hasText: "8.00" });
  await expect(confirmedRow).toContainText("Confirmada");

  await expect(
    page.getByText(
      /La ausencia no se convierte en cero salvo que la política publicada lo indique/i,
    ),
  ).toBeVisible();
});

test("the weighted total is 7.40 and pending or absent entries stay out of it", async ({
  page,
}) => {
  await mockApi(page, { seedPolicies: true, seedEntries: true });
  await openWorkspace(page);
  await openTab(page, "Libro");

  const totalsTable = page.getByRole("table", {
    name: /Nota ponderada del servidor por estudiante/i,
  });
  await expect(totalsTable.getByRole("columnheader", { name: "Nota ponderada" })).toBeVisible();
  await expect(totalsTable.getByRole("row").filter({ hasText: "Ana Pérez" })).toContainText(
    "7.40",
  );
  await expect(totalsTable.getByRole("row").filter({ hasText: "Beto Ramírez" })).toContainText(
    "Tarea de refuerzo",
  );
  await expect(totalsTable.getByRole("row").filter({ hasText: "Carla Mejía" })).toContainText(
    "Tarea de refuerzo",
  );

  await expect(page.getByText(/no entran en el cálculo/i)).toBeVisible();
  await expect(
    totalsTable
      .getByRole("row")
      .filter({ hasText: "Beto Ramírez" })
      .locator("td")
      .nth(0),
  ).toHaveText("—");
});

test("CSV export downloads through the authenticated session with period and group", async ({
  page,
}) => {
  const api = await mockApi(page, { seedPolicies: true, seedEntries: true });
  await openWorkspace(page);
  await openTab(page, "Exportación");

  await expect(page.getByText(/protección de fórmulas/i)).toBeVisible();
  await expect(page.getByText(/institución, grupo y período/i)).toBeVisible();

  await page.getByLabel("Período a exportar").fill("2026-1");
  await page.getByRole("button", { name: "Descargar CSV" }).click();

  await expect(page.getByText("Descarga iniciada: gradebook-2026-1.csv.")).toBeVisible();
  const exported = api.calls.find(
    (call) => call.method === "GET" && call.path.endsWith("/gradebook/export"),
  );
  expect(exported?.search).toContain("period=2026-1");
  expect(exported?.search).toContain(`group=${groupId}`);
});

test("review draft is created from hard items without keys or publication", async ({ page }) => {
  const api = await mockApi(page, { seedPolicies: true, seedEntries: true });
  await openWorkspace(page);
  await openTab(page, "Repaso");

  await expect(page.getByText(/no se copian claves de respuesta/i)).toBeVisible();
  await page.getByRole("checkbox", { name: /Ítem 2/ }).check();
  await page.getByRole("checkbox", { name: /Ítem 4/ }).check();
  await page
    .getByRole("checkbox", { name: /Entiendo que se crea un borrador nuevo y no se publica nada/i })
    .check();
  await page.getByRole("button", { name: "Crear borrador de repaso" }).click();

  await expect
    .poll(
      () =>
        api.calls.filter(
          (call) => call.method === "POST" && call.path.endsWith("/review-draft"),
        ).length,
    )
    .toBe(1);
  const created = api.calls.find(
    (call) => call.method === "POST" && call.path.endsWith("/review-draft"),
  );
  expect(created?.csrf).toBe(csrf);
  expect(created?.body).toEqual({ item_ids: ["i2", "i4"] });

  const result = page.getByRole("region", { name: "Borrador de repaso" });
  await expect(result).toContainText("assess-draft-1");
  await expect(result).toContainText("Borrador");
  await expect(result).toContainText("2 ítem(s)");
  const referenced = result.getByRole("list", { name: "Ítems incluidos en el borrador" });
  await expect(referenced.getByRole("listitem")).toHaveCount(2);
  await expect(referenced).toContainText("Ítem 2");
  await expect(referenced).toContainText("Ítem 4");
  await expect(result).toContainText(/no incluye claves de respuesta/i);
  await expect(result).toContainText(/No se publicó nada/i);

  expect(
    api.calls.filter(
      (call) => call.method === "POST" && call.path.endsWith("/publish"),
    ),
  ).toHaveLength(0);
});

test("repaso offers only hard items and never an item with a high achievement proportion", async ({
  page,
}) => {
  await mockApi(page, { seedPolicies: true, seedEntries: true });
  await openWorkspace(page);

  const multipleChoice = page.getByRole("row").filter({ hasText: "Selección múltiple" });
  await expect(multipleChoice).toContainText("75 %");
  await expect(multipleChoice).toContainText("0.75");
  const itemsPanel = page.getByRole("region", { name: "Indicadores por ítem" });
  await expect(itemsPanel).toContainText(/dificultad es la proporción de acierto/i);
  await expect(page.getByText(/0\.35 o menos también marca/i)).toBeVisible();

  await openTab(page, "Repaso");

  const list = page.getByRole("region", { name: "Ítems difíciles de esta vista" });
  await expect(list.getByRole("checkbox", { name: /Ítem 1/ })).toHaveCount(0);
  await expect(list.getByRole("checkbox", { name: /Ítem 3/ })).toHaveCount(0);
  await expect(list.getByRole("checkbox", { name: /Ítem 2/ })).toBeVisible();
  await expect(list.getByRole("checkbox", { name: /Ítem 4/ })).toBeVisible();
  await expect(page.getByText(/un ítem con 75 % de acierto no es difícil/i)).toBeVisible();
});

test("director reads analytics and exports but gets no policy or entry actions", async ({
  page,
}) => {
  const api = await mockApi(page, {
    roles: ["director"],
    seedPolicies: true,
    seedEntries: true,
  });
  await openWorkspace(page);

  await expect(page.getByRole("group", { name: "Intentos elegibles (n)" })).toContainText("12");

  await openTab(page, "Libro");
  await expect(page.getByText(/Tu rol consulta y exporta el libro/i)).toBeVisible();
  await expect(page.getByRole("button", { name: "Nueva política" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Publicar" })).toHaveCount(0);
  await expect(page.getByLabel("Etiqueta de la entrada")).toHaveCount(0);

  await openTab(page, "Repaso");
  await expect(page.getByRole("button", { name: "Crear borrador de repaso" })).toHaveCount(0);

  await openTab(page, "Exportación");
  await page.getByLabel("Período a exportar").fill("2026-1");
  await expect(page.getByRole("button", { name: "Descargar CSV" })).toBeEnabled();

  const mutations = api.calls.filter(
    (call) => call.method !== "GET" && !call.path.endsWith("/auth/login"),
  );
  expect(mutations).toHaveLength(0);
});

test("a manual entry posts policy, student, period, category and pending status", async ({
  page,
}) => {
  const api = await mockApi(page, { seedPolicies: true, seedEntries: true });
  await openWorkspace(page);
  await openTab(page, "Libro");

  await page.getByLabel("Estudiante de la entrada").selectOption(studentBetoId);
  await page.getByLabel("Categoría de la entrada").fill("tareas");
  await page.getByLabel("Etiqueta de la entrada").fill("Refuerzo de ecuaciones");
  await page.getByLabel("Puntos máximos").fill("10");
  await page.getByLabel("Estado de la entrada").selectOption("pending");
  await page.getByRole("button", { name: "Registrar entrada" }).click();

  await expect(page.getByText("Entrada registrada: Refuerzo de ecuaciones.")).toBeVisible();
  const created = api.calls.find(
    (call) => call.method === "POST" && call.path.endsWith("/gradebook/entries"),
  );
  expect(created?.csrf).toBe(csrf);
  expect(created?.body).toEqual({
    policy_id: "pol-1",
    student_id: studentBetoId,
    period_label: "2026-1",
    category: "tareas",
    source: "manual",
    label: "Refuerzo de ecuaciones",
    points: null,
    max_points: 10,
    status: "pending",
  });
});
