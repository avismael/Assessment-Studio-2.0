/**
 * F5 paper, print and digitization UI-contract test.
 *
 * Intercepts the API with `page.route` and serves the shapes of
 * `backend/app/hybrid/api.py`: variant lists carry summaries and the frozen
 * mapping comes from the variant detail, sheets nest `student` and `attempt`,
 * print is a text/html document opened in a new tab, and a paper entry returns
 * the server totals and `outcome` while reusing one Idempotency-Key per body.
 *
 * It is NOT proof of the real print CSS, the QR payload, the database, cookies
 * or server-side authorization; the parent runs it at the integration seam with
 * `/app/f5` mounted.
 */
import { expect, test } from "@playwright/test";
import type { Page, Route } from "@playwright/test";

const tenant = "00000000-0000-4000-8000-000000000001";
const csrf = "f5-ui-contract-csrf-not-a-real-secret";
const userId = "70000000-0000-4000-8000-000000000001";
const groupId = "e0000000-0000-4000-8000-000000000001";
const assignmentId = "d0000000-0000-4000-8000-000000000001";
const examVersionId = "f0000000-0000-4000-8000-000000000001";
const variantAId = "a0000000-0000-4000-8000-00000000000a";
const variantBId = "a0000000-0000-4000-8000-00000000000b";
const questionVersionOneId = "c0000000-0000-4000-8000-000000000001";
const questionVersionTwoId = "c0000000-0000-4000-8000-000000000002";
const studentId = "b0000000-0000-4000-8000-000000000001";
const sheetCode = "HOJA-7A-001";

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
  max_attempts: 1,
  policy: { order: "fixed", feedback: "score" },
  created_at: "2026-11-27T10:00:00Z",
};

const enrollment = {
  student_id: studentId,
  external_id: "00123",
  first_name: "Ana",
  last_name: "Pérez",
  accommodation: { extra_time_percent: 0, read_aloud: false },
};

const student = {
  id: studentId,
  external_id: "00123",
  first_name: "Ana",
  last_name: "Pérez",
};

interface MockVariantItem {
  item_id: string;
  position: number;
  question_version_id: string;
  type: string;
  max_points: string;
  option_order: string[] | null;
}

const itemsForA: MockVariantItem[] = [
  {
    item_id: "i1",
    position: 0,
    question_version_id: questionVersionOneId,
    type: "single_choice",
    max_points: "1.00",
    option_order: ["o1", "o2"],
  },
  {
    item_id: "i2",
    position: 1,
    question_version_id: questionVersionTwoId,
    type: "short_answer",
    max_points: "2.00",
    option_order: null,
  },
];

const itemsForB: MockVariantItem[] = [
  {
    item_id: "i2",
    position: 0,
    question_version_id: questionVersionTwoId,
    type: "short_answer",
    max_points: "2.00",
    option_order: null,
  },
  {
    item_id: "i1",
    position: 1,
    question_version_id: questionVersionOneId,
    type: "single_choice",
    max_points: "1.00",
    option_order: ["o2", "o1"],
  },
];

interface VariantSeed {
  id: string;
  label: string;
  items: MockVariantItem[];
}

const variantASeed: VariantSeed = { id: variantAId, label: "A", items: itemsForA };
const variantBSeed: VariantSeed = { id: variantBId, label: "B", items: itemsForB };

function variantSummary(seed: VariantSeed) {
  return {
    id: seed.id,
    label: seed.label,
    item_count: seed.items.length,
    created_at: "2026-11-28T09:00:00Z",
  };
}

function variantDetail(seed: VariantSeed) {
  return {
    id: seed.id,
    exam_version_id: examVersionId,
    label: seed.label,
    created_at: "2026-11-28T09:00:00Z",
    items: seed.items,
  };
}

const seedForLabel: Record<string, VariantSeed> = {
  A: variantASeed,
  B: variantBSeed,
};

interface MockSheet {
  id: string;
  code: string;
  variant_id: string;
  variant_label: string;
  student: typeof student | null;
  attempt_id: string | null;
  attempt_status: string | null;
}

interface ApiCall {
  method: string;
  path: string;
  body: Record<string, unknown> | null;
  csrf: string | null;
  idempotencyKey: string | null;
}

interface EntryCall {
  key: string | null;
  body: { answers?: Array<{ item_id: string; response: unknown }> } | null;
  status: number;
}

type EntryOutcome =
  | { kind: "success" }
  | { kind: "failure"; status: number; code: string };

type AssignOutcome =
  | { kind: "success" }
  | { kind: "failure"; status: number; code: string };

interface MockOptions {
  seedVariants?: boolean;
  /** `true` seeds one unassigned sheet; `"mixed"` adds an assigned sheet too. */
  seedSheets?: boolean | "mixed";
  entryOutcome?: EntryOutcome;
  assignOutcome?: AssignOutcome;
  roles?: string[];
}

interface MockApi {
  calls: ApiCall[];
  entries: EntryCall[];
  setEntryOutcome(outcome: EntryOutcome): void;
  setAssignOutcome(outcome: AssignOutcome): void;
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
  const entries: EntryCall[] = [];
  const issuedSession = { ...session, roles: options.roles ?? session.roles };
  let entryOutcome: EntryOutcome = options.entryOutcome ?? { kind: "success" };
  let assignOutcome: AssignOutcome = options.assignOutcome ?? { kind: "success" };
  let variants: VariantSeed[] = options.seedVariants ? [variantASeed, variantBSeed] : [];
  const sheets: MockSheet[] = [];
  let sheetCounter = 0;
  let entryCount = 0;
  let attempt: {
    id: string;
    status: string;
    earned_points: string | null;
    max_points: string | null;
    score: string | null;
  } | null = null;

  function resultFor(currentAttempt: NonNullable<typeof attempt>) {
    return {
      sheet_code: sheetCode,
      attempt_id: currentAttempt.id,
      status: currentAttempt.status,
      earned_points: currentAttempt.earned_points,
      max_points: currentAttempt.max_points,
      score: currentAttempt.score,
      graded_at: "2026-11-28T12:00:00Z",
      item_count: 2,
      outcome: entryCount === 1 ? "created" : "corrected",
    };
  }

  function paperView(code: string) {
    const sheet = sheets.find((entry) => entry.code === code);
    return {
      code,
      assignment_id: assignmentId,
      assignment_code: assignment?.code ?? "COD-7A",
      exam_version_id: examVersionId,
      variant_id: sheet?.variant_id ?? variantAId,
      variant_label: sheet?.variant_label ?? "A",
      student: sheet ? sheet.student : student,
      attempt,
    };
  }

  function addSheet(variantId: string, withStudent: boolean, status: string): MockSheet {
    sheetCounter += 1;
    const variant = variants.find((entry) => entry.id === variantId);
    const sheet: MockSheet = {
      id: `sheet-${sheetCounter}`,
      code: `HOJA-7A-${String(sheetCounter).padStart(3, "0")}`,
      variant_id: variantId,
      variant_label: variant?.label ?? "A",
      student: withStudent ? student : null,
      attempt_id: withStudent ? `attempt-${sheetCounter}` : null,
      attempt_status: withStudent ? status : null,
    };
    sheets.push(sheet);
    return sheet;
  }

  if (options.seedSheets) {
    addSheet(variantAId, false, "unassigned");
    if (options.seedSheets === "mixed") addSheet(variantAId, true, "graded");
  }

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
      body,
      csrf: request.headers()["x-csrf-token"] ?? null,
      idempotencyKey: request.headers()["idempotency-key"] ?? null,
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
    if (path === `${prefix}/groups/${groupId}/enrollments` && method === "GET") {
      return route.fulfill(json([enrollment]));
    }

    if (path === `${prefix}/assignments/${assignmentId}/variants` && method === "GET") {
      return route.fulfill(json(variants.map(variantSummary)));
    }
    if (path === `${prefix}/assignments/${assignmentId}/variants` && method === "POST") {
      const labels = Array.isArray(body?.labels)
        ? body.labels.filter((label): label is string => typeof label === "string")
        : [];
      const created = labels.map((label) => seedForLabel[label] ?? variantASeed);
      variants = [...variants, ...created.filter((entry) => !variants.includes(entry))];
      return route.fulfill(json(created.map(variantSummary), 201));
    }
    for (const seed of [variantASeed, variantBSeed]) {
      if (
        path === `${prefix}/assignments/${assignmentId}/variants/${seed.id}` &&
        method === "GET"
      ) {
        return route.fulfill(json(variantDetail(seed)));
      }
    }

    if (
      path === `${prefix}/assignments/${assignmentId}/sheets/generate` &&
      method === "POST"
    ) {
      const variantId = String(body?.variant_id ?? "");
      const created = [addSheet(variantId, true, "absent")];
      return route.fulfill(json(created, 201));
    }
    if (path === `${prefix}/assignments/${assignmentId}/sheets` && method === "POST") {
      const variantId = String(body?.variant_id ?? "");
      const studentIdFromBody =
        typeof body?.student_id === "string" ? body.student_id : null;
      const created = addSheet(variantId, studentIdFromBody !== null, "graded");
      return route.fulfill(json(created, 201));
    }
    if (path === `${prefix}/assignments/${assignmentId}/sheets` && method === "GET") {
      return route.fulfill(json(sheets));
    }

    if (
      path.startsWith(`${prefix}/paper/sheets/`) &&
      path.endsWith("/assign") &&
      method === "POST"
    ) {
      const sheetId = decodeURIComponent(
        path.slice(`${prefix}/paper/sheets/`.length, -"/assign".length),
      );
      const sheet = sheets.find((entry) => entry.id === sheetId);
      if (!sheet) return route.fulfill(json({ code: "sheet_not_found" }, 404));
      if (assignOutcome.kind === "failure") {
        return route.fulfill(
          json({ code: assignOutcome.code }, assignOutcome.status),
        );
      }
      if (sheet.attempt_id !== null) {
        return route.fulfill(json({ code: "sheet_already_entered" }, 409));
      }
      const studentIdFromBody =
        typeof body?.student_id === "string" ? body.student_id : "";
      if (studentIdFromBody !== studentId) {
        return route.fulfill(json({ code: "invalid_student" }, 422));
      }
      sheet.student = student;
      sheet.attempt_status = "absent";
      return route.fulfill(json(sheet));
    }
    if (
      path.startsWith(`${prefix}/paper/sheets/`) &&
      !path.endsWith("/entries") &&
      method === "GET"
    ) {
      const code = decodeURIComponent(path.slice(`${prefix}/paper/sheets/`.length));
      return route.fulfill(json(paperView(code)));
    }
    if (path === `${prefix}/paper/sheets/${sheetCode}/entries` && method === "POST") {
      const answers = Array.isArray(body?.answers)
        ? body.answers.flatMap((entry) => {
            const record = recordOf(entry);
            const itemId = typeof record.item_id === "string" ? record.item_id : null;
            return itemId === null ? [] : [{ item_id: itemId, response: record.response }];
          })
        : [];
      const call: EntryCall = {
        key: request.headers()["idempotency-key"] ?? null,
        body: { answers },
        status: entryOutcome.kind === "success" ? 200 : entryOutcome.status,
      };
      if (entryOutcome.kind === "success") {
        entryCount += 1;
        attempt = {
          id: `attempt-${entryCount}`,
          status: "graded",
          earned_points: "2.50",
          max_points: "3.00",
          score: "8.33",
        };
        entries.push(call);
        return route.fulfill(json(resultFor(attempt)));
      }
      entries.push(call);
      return route.fulfill(json({ code: entryOutcome.code }, entryOutcome.status));
    }

    return route.fulfill(json({ code: "not_mocked", message: `Unmocked ${method} ${path}` }, 500));
  });

  return {
    calls,
    entries,
    setEntryOutcome(outcome: EntryOutcome) {
      entryOutcome = outcome;
    },
    setAssignOutcome(outcome: AssignOutcome) {
      assignOutcome = outcome;
    },
  };
}

async function stubWindowOpen(page: Page) {
  await page.addInitScript(() => {
    const scope = window as unknown as {
      __f5PrintOpen: { url: string; target: string; features: string } | null;
    };
    scope.__f5PrintOpen = null;
    Object.defineProperty(window, "open", {
      configurable: true,
      writable: true,
      value: (url?: string | URL, target?: string, features?: string) => {
        scope.__f5PrintOpen = {
          url: url === undefined ? "" : String(url),
          target: target ?? "",
          features: features ?? "",
        };
        return null;
      },
    });
  });
}

async function readPrintOpen(page: Page) {
  return page.evaluate(
    () =>
      (
        window as unknown as {
          __f5PrintOpen: { url: string; target: string; features: string } | null;
        }
      ).__f5PrintOpen,
  );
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
  await page.goto("/app/f5");
  await signInIfNeeded(page);
  await expect(
    page.getByRole("heading", { level: 1, name: "Papel, versiones y digitación" }),
  ).toBeVisible();
}

async function openTab(page: Page, name: string) {
  await page.getByRole("tab", { name }).click();
  await expect(page.getByRole("tab", { name })).toHaveAttribute("aria-selected", "true");
}

test("variant creation freezes the mapping and leaves the published exam unchanged", async ({
  page,
}) => {
  await stubWindowOpen(page);
  const api = await mockApi(page);
  await openWorkspace(page);

  const listGet = () =>
    api.calls.find((call) => call.method === "GET" && call.path.endsWith("/variants"));
  await expect.poll(() => Boolean(listGet())).toBe(true);

  await page.getByLabel("Etiquetas separadas por coma").fill("A, B");
  await page.getByRole("button", { name: "Crear versiones" }).click();

  await expect(page.getByRole("heading", { name: "Versión A" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Versión B" })).toBeVisible();

  const post = api.calls.find(
    (call) => call.method === "POST" && call.path.endsWith("/variants"),
  );
  expect(post?.csrf).toBe(csrf);
  expect(post?.body).toEqual({ labels: ["A", "B"] });

  const variantA = page.getByRole("region", { name: "Versión A" });
  await expect(variantA.getByRole("cell", { name: "Selección simple" })).toBeVisible();
  await expect(variantA.getByRole("cell", { name: "1.00" })).toBeVisible();
  await expect(variantA.getByRole("cell", { name: "A. o1 · B. o2" })).toBeVisible();

  const variantB = page.getByRole("region", { name: "Versión B" });
  await expect(variantB.getByRole("cell", { name: "A. o2 · B. o1" })).toBeVisible();

  await expect(page.getByText(/no modifica la versión publicada/i)).toBeVisible();
  await expect(page.getByText(/La versión publicada no cambió/i)).toBeVisible();
});

test("print opens the variant document in a new tab and explains PDF and Word scope", async ({
  page,
}) => {
  await stubWindowOpen(page);
  await mockApi(page, { seedVariants: true, seedSheets: true });
  await openWorkspace(page);
  await openTab(page, "Impresión");

  await expect(page.getByText(/Guardar como PDF/i)).toBeVisible();
  await expect(page.getByText(/exportación a Word queda fuera de esta fase/i)).toBeVisible();

  await page.getByRole("button", { name: "Abrir documento de impresión" }).click();

  const opened = await readPrintOpen(page);
  expect(opened?.url).toBe(
    `/api/v1/tenants/${tenant}/assignments/${assignmentId}/print/${variantAId}`,
  );
  expect(opened?.target).toBe("_blank");
  expect(opened?.features).toContain("noopener");
});

test("sheet creation lists codes, variant, student and attempt status", async ({ page }) => {
  await stubWindowOpen(page);
  const api = await mockApi(page, { seedVariants: true });
  await openWorkspace(page);
  await openTab(page, "Impresión");

  await page.getByLabel("Estudiante (opcional)").selectOption(studentId);
  await page.getByRole("button", { name: "Crear hoja" }).click();

  await expect(page.getByRole("cell", { name: "HOJA-7A-001" })).toBeVisible();

  await page.getByRole("button", { name: "Generar hojas del grupo" }).click();
  await expect(page.getByRole("cell", { name: "HOJA-7A-002" })).toBeVisible();

  const single = api.calls.find(
    (call) => call.method === "POST" && call.path.endsWith("/sheets"),
  );
  expect(single?.csrf).toBe(csrf);
  expect(single?.body).toEqual({ variant_id: variantAId, student_id: studentId });

  const generated = api.calls.find(
    (call) => call.method === "POST" && call.path.endsWith("/sheets/generate"),
  );
  expect(generated?.body).toEqual({ variant_id: variantAId });

  await expect(page.getByRole("cell", { name: "Ana Pérez" }).first()).toBeVisible();
  await expect(page.getByRole("cell", { name: "Calificado" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "Sin intento" })).toBeVisible();
  await expect(page.getByText(/No contienen datos personales ni credenciales/i)).toBeVisible();
});

test("an unassigned sheet is assigned to an enrolled student and then listed", async ({
  page,
}) => {
  await stubWindowOpen(page);
  const api = await mockApi(page, { seedVariants: true, seedSheets: true });
  await openWorkspace(page);
  await openTab(page, "Impresión");

  await expect(page.getByText(/no se puede digitar hasta que la asignes/i)).toBeVisible();
  const select = page.getByLabel("Estudiante para la hoja HOJA-7A-001");
  await expect(select).toBeEnabled();
  await select.selectOption(studentId);
  await page
    .getByRole("button", { name: "Asignar estudiante a la hoja HOJA-7A-001" })
    .click();

  await expect(page.getByRole("cell", { name: "Ana Pérez", exact: true })).toBeVisible();
  await expect(
    page.getByText("Se asignó el estudiante a la hoja HOJA-7A-001."),
  ).toBeVisible();

  const call = api.calls.find(
    (entry) => entry.method === "POST" && entry.path.endsWith("/assign"),
  );
  expect(call?.csrf).toBe(csrf);
  expect(call?.body).toEqual({ student_id: studentId });
});

test("assigning a sheet with entries is refused with 409 and explains why", async ({ page }) => {
  await stubWindowOpen(page);
  await mockApi(page, {
    seedVariants: true,
    seedSheets: true,
    assignOutcome: { kind: "failure", status: 409, code: "sheet_already_entered" },
  });
  await openWorkspace(page);
  await openTab(page, "Impresión");

  await page.getByLabel("Estudiante para la hoja HOJA-7A-001").selectOption(studentId);
  await page
    .getByRole("button", { name: "Asignar estudiante a la hoja HOJA-7A-001" })
    .click();

  await expect(page.getByText("sheet_already_entered")).toBeVisible();
  await expect(page.getByText(/ya tiene entradas registradas/i)).toBeVisible();
  await expect(
    page.getByRole("table").getByText("Sin estudiante asociado"),
  ).toBeVisible();
});

test("assigning a student outside the group shows the 422 error", async ({ page }) => {
  await stubWindowOpen(page);
  await mockApi(page, {
    seedVariants: true,
    seedSheets: true,
    assignOutcome: { kind: "failure", status: 422, code: "invalid_sheet" },
  });
  await openWorkspace(page);
  await openTab(page, "Impresión");

  await page.getByLabel("Estudiante para la hoja HOJA-7A-001").selectOption(studentId);
  await page
    .getByRole("button", { name: "Asignar estudiante a la hoja HOJA-7A-001" })
    .click();

  await expect(page.getByText("invalid_sheet")).toBeVisible();
  await expect(
    page.getByText(/estudiante esté inscrito en el grupo/i),
  ).toBeVisible();
});

test("admin and director read variants, print and sheets but cannot mutate", async ({ page }) => {
  await stubWindowOpen(page);
  const api = await mockApi(page, {
    roles: ["director"],
    seedVariants: true,
    seedSheets: "mixed",
  });
  await openWorkspace(page);

  await expect(page.getByText(/Supervisión de solo lectura/i)).toBeVisible();
  await expect(page.getByRole("button", { name: "Crear versiones" })).toBeDisabled();
  await expect(page.getByLabel("Etiquetas separadas por coma")).toBeDisabled();

  await openTab(page, "Impresión");
  await expect(page.getByRole("button", { name: "Crear hoja" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Generar hojas del grupo" })).toBeDisabled();
  await expect(page.getByLabel("Estudiante para la hoja HOJA-7A-001")).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "Asignar estudiante a la hoja HOJA-7A-001" }),
  ).toBeDisabled();

  const printButton = page.getByRole("button", { name: "Abrir documento de impresión" });
  await expect(printButton).toBeEnabled();
  await printButton.click();
  const opened = await readPrintOpen(page);
  expect(opened?.url).toContain("/print/");
  expect(opened?.target).toBe("_blank");

  await openTab(page, "Digitación");
  await page.getByLabel("Código de la hoja").fill("HOJA-7A-002");
  await page.getByRole("button", { name: "Buscar hoja" }).click();
  await expect(
    page.getByText(/solo docencia puede registrar o corregir la digitación/i),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Registrar digitación" })).toBeDisabled();

  const mutations = api.calls.filter(
    (entry) => entry.method === "POST" && !entry.path.endsWith("/auth/login"),
  );
  expect(mutations).toHaveLength(0);
});

test("digitization grades once, reuses the key on retry and audits a correction", async ({
  page,
}) => {
  await stubWindowOpen(page);
  const api = await mockApi(page);
  api.setEntryOutcome({ kind: "failure", status: 503, code: "server_unavailable" });
  await openWorkspace(page);
  await openTab(page, "Digitación");

  await expect(
    page.getByText(/no depende de la ventana en línea del estudiante/i),
  ).toBeVisible();

  await page.getByLabel("Código de la hoja").fill(sheetCode);
  await page.getByRole("button", { name: "Buscar hoja" }).click();
  await expect(page.getByRole("heading", { name: /Hoja/ })).toBeVisible();
  await expect(page.getByRole("radio", { name: "A" })).toBeVisible();

  await page.getByRole("radio", { name: "A" }).check();
  await page.getByLabel("Tu respuesta").fill("Lempa");
  await page.getByRole("button", { name: "Registrar digitación" }).click();

  await expect(page.getByRole("alert")).toBeVisible();
  expect(api.entries).toHaveLength(1);
  const firstKey = api.entries[0].key;
  expect(firstKey).toBeTruthy();
  expect(api.entries[0].status).toBe(503);

  api.setEntryOutcome({ kind: "success" });
  await page.getByRole("button", { name: "Reintentar" }).click();

  await expect(page.getByText("Primera digitación registrada")).toBeVisible();
  await expect(page.getByText("2.50 de 3.00")).toBeVisible();
  await expect(page.getByText(/paper\.entry/)).toBeVisible();
  await expect(page.getByText(/resultado «created»/)).toBeVisible();

  expect(api.entries).toHaveLength(2);
  expect(api.entries[1].key).toBe(firstKey);
  expect(api.entries[1].status).toBe(200);
  expect(api.entries[1].body?.answers).toEqual([
    { item_id: "i1", response: { option_id: "o1" } },
    { item_id: "i2", response: { text: "Lempa" } },
  ]);

  await expect(
    page.getByText(/La calificación anterior y el registro de la digitación previa se conservan/i),
  ).toBeVisible();
  await expect(
    page.getByText(/solo las respuestas modificadas generarán una revisión nueva/i),
  ).toBeVisible();
  await page.getByRole("button", { name: "Corregir digitación" }).click();
  await expect(
    page.getByText(/al enviar se incrementa la revisión de la respuesta/i),
  ).toBeVisible();

  await page.getByRole("radio", { name: "B" }).check();
  await page.getByRole("button", { name: "Guardar corrección" }).click();

  await expect(page.getByText("Corrección registrada")).toBeVisible();
  await expect(
    page
      .getByText(
        /La calificación anterior y el registro de la digitación previa se conservan en la auditoría/i,
      )
      .first(),
  ).toBeVisible();
  expect(api.entries).toHaveLength(3);
  expect(api.entries[2].key).not.toBe(firstKey);
  expect(api.entries[2].body?.answers?.[0]).toEqual({
    item_id: "i1",
    response: { option_id: "o2" },
  });

  const stored = await page.evaluate(() => ({
    local: { ...window.localStorage },
    session: { ...window.sessionStorage },
  }));
  const serialized = JSON.stringify(stored);
  expect(serialized).not.toContain(sheetCode);
  expect(serialized).not.toContain(String(firstKey));
  expect(serialized).not.toContain("Lempa");
});

test("a reused key with another body shows the 409 conflict and keeps the previous result", async ({
  page,
}) => {
  await stubWindowOpen(page);
  const api = await mockApi(page);
  await openWorkspace(page);
  await openTab(page, "Digitación");

  await page.getByLabel("Código de la hoja").fill(sheetCode);
  await page.getByRole("button", { name: "Buscar hoja" }).click();
  await page.getByRole("radio", { name: "A" }).check();
  await page.getByLabel("Tu respuesta").fill("Lempa");
  await page.getByRole("button", { name: "Registrar digitación" }).click();
  await expect(page.getByText("Primera digitación registrada")).toBeVisible();

  api.setEntryOutcome({ kind: "failure", status: 409, code: "entry_conflict" });
  await page.getByRole("button", { name: "Corregir digitación" }).click();
  await page.getByRole("radio", { name: "B" }).check();
  await page.getByRole("button", { name: "Guardar corrección" }).click();

  await expect(page.getByText("entry_conflict")).toBeVisible();
  await expect(page.getByText(/Esa clave de envío ya se usó con otra respuesta/i)).toBeVisible();
  await expect(page.getByText("Primera digitación registrada")).toBeVisible();
  await expect(page.getByText("2.50 de 3.00")).toBeVisible();
});

test("an invalid answer shows the 422 contract error and does not claim a grade", async ({
  page,
}) => {
  await stubWindowOpen(page);
  const api = await mockApi(page, {
    entryOutcome: { kind: "failure", status: 422, code: "invalid_entry" },
  });
  await openWorkspace(page);
  await openTab(page, "Digitación");

  await page.getByLabel("Código de la hoja").fill(sheetCode);
  await page.getByRole("button", { name: "Buscar hoja" }).click();
  await page.getByRole("radio", { name: "A" }).check();
  await page.getByLabel("Tu respuesta").fill("Lempa");
  await page.getByRole("button", { name: "Registrar digitación" }).click();

  await expect(page.getByText("invalid_entry")).toBeVisible();
  await expect(page.getByText(/revisá la respuesta de cada ítem/i)).toBeVisible();
  await expect(page.getByText("Primera digitación registrada")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Registrar digitación" })).toBeVisible();
  expect(api.entries).toHaveLength(1);
});
