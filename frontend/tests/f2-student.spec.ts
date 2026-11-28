/**
 * F2 student portal UI-contract test.
 *
 * This spec intercepts the API with page.route: it proves the portal calls the
 * documented attempt endpoints, keeps the offline queue and never writes
 * credentials or answer keys to browser storage. It is NOT proof that the real
 * API, cookies, CSRF or PostgreSQL work; only a seeded manual run verifies that.
 */
import { expect, test } from "@playwright/test";
import type { Page, Route } from "@playwright/test";

const attemptId = "90000000-0000-4000-8000-000000000001";
const csrfToken = "ui-contract-student-csrf-not-a-real-secret";
const assignmentCode = "COD-7A";
const syntheticPin = "pin-sintetico-1";
const syntheticNie = "00123";

interface StudentItem {
  item_id: string;
  position: number;
  type: string;
  stem: string;
  body: Record<string, unknown>;
  points: string;
  max_points: string;
}

interface SavedAnswerFixture {
  item_id: string;
  response: unknown;
  revision: number;
  server_received_at: string;
}

interface SaveCall {
  index: number;
  itemId: string;
  body: { response?: unknown; expected_revision?: unknown };
  csrf: string | null;
}

interface ApiReply {
  status?: number;
  body: unknown;
}

interface MockOptions {
  items: StudentItem[];
  answers?: SavedAnswerFixture[];
  deadlineInMs?: number;
  access?: (body: unknown, index: number) => ApiReply;
  start?: (index: number) => ApiReply;
  readAttempt?: (index: number) => ApiReply;
  save?: (call: SaveCall) => ApiReply;
  submit?: (index: number) => ApiReply;
}

const items: StudentItem[] = [
  {
    item_id: "a0000000-0000-4000-8000-000000000001",
    position: 0,
    type: "single_choice",
    stem: "¿Cuánto es 4 + 6?",
    body: {
      options: [
        { id: "o1", text: "Diez" },
        { id: "o2", text: "Doce" },
      ],
    },
    points: "2.00",
    max_points: "2.00",
  },
  {
    item_id: "a0000000-0000-4000-8000-000000000002",
    position: 1,
    type: "multiple_choice",
    stem: "Marcá los números pares.",
    body: {
      options: [
        { id: "o1", text: "Cuatro" },
        { id: "o2", text: "Seis" },
        { id: "o3", text: "Siete" },
      ],
    },
    points: "2.00",
    max_points: "2.00",
  },
  {
    item_id: "a0000000-0000-4000-8000-000000000003",
    position: 2,
    type: "true_false",
    stem: "El agua hierve a 100 grados Celsius al nivel del mar.",
    body: {},
    points: "1.00",
    max_points: "1.00",
  },
  {
    item_id: "a0000000-0000-4000-8000-000000000004",
    position: 3,
    type: "short_answer",
    stem: "Escribí el nombre de la capital de El Salvador.",
    body: {},
    points: "1.00",
    max_points: "1.00",
  },
  {
    item_id: "a0000000-0000-4000-8000-000000000005",
    position: 4,
    type: "numeric",
    stem: "¿Cuánto es 7/2?",
    body: {},
    points: "1.00",
    max_points: "1.00",
  },
  {
    item_id: "a0000000-0000-4000-8000-000000000006",
    position: 5,
    type: "fill_blank",
    stem: "La capital de El Salvador es {{b1}}.",
    body: { blanks: [{ id: "b1" }] },
    points: "1.00",
    max_points: "1.00",
  },
  {
    item_id: "a0000000-0000-4000-8000-000000000007",
    position: 6,
    type: "matching",
    stem: "Relacioná cada operación con su resultado.",
    body: {
      left: [
        { id: "l1", text: "Suma" },
        { id: "l2", text: "Resta" },
      ],
      right: [
        { id: "r1", text: "6" },
        { id: "r2", text: "2" },
      ],
    },
    points: "2.00",
    max_points: "2.00",
  },
  {
    item_id: "a0000000-0000-4000-8000-000000000008",
    position: 7,
    type: "ordering",
    stem: "Ordená los pasos de la suma.",
    body: {
      items: [
        { id: "i1", text: "Primero" },
        { id: "i2", text: "Segundo" },
      ],
    },
    points: "2.00",
    max_points: "2.00",
  },
];

const oneItem = [items[3]];
const singleItem = [items[0]];

function json(body: unknown, status = 200) {
  return {
    status,
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  };
}

async function fulfill(route: Route, reply: ApiReply) {
  await route.fulfill(json(reply.body, reply.status ?? 200));
}

function accessGrant(now: number) {
  return {
    first_name: "Ana",
    last_name: "López",
    assignment_id: "80000000-0000-4000-8000-000000000001",
    starts_at: new Date(now - 60 * 60 * 1000).toISOString(),
    ends_at: new Date(now + 2 * 60 * 60 * 1000).toISOString(),
    csrf_token: csrfToken,
    expires_at: new Date(now + 30 * 60 * 1000).toISOString(),
  };
}

function attemptView(options: MockOptions, now: number) {
  return {
    attempt_id: attemptId,
    status: "active",
    started_at: new Date(now - 5000).toISOString(),
    deadline_at: new Date(now + (options.deadlineInMs ?? 10 * 60 * 1000)).toISOString(),
    submitted_at: null,
    assignment_code: assignmentCode,
    items: options.items,
    answers: options.answers ?? [],
  };
}

function receipt(now: number) {
  return {
    attempt_id: attemptId,
    submitted_at: new Date(now).toISOString(),
    exam_version: 3,
    status: "submitted",
    assignment_code: assignmentCode,
  };
}

async function mockStudentApi(page: Page, options: MockOptions) {
  const now = Date.now();
  const calls: string[] = [];
  const accessBodies: unknown[] = [];
  const saveCalls: SaveCall[] = [];
  const submitKeys: string[] = [];
  let accessCount = 0;
  let startCount = 0;
  let readCount = 0;
  let submitCount = 0;
  const revisions = new Map<string, number>();
  let offline = false;

  await page.route("**/api/v1/**", async (route) => {
    if (offline) {
      await route.abort("internetdisconnected");
      return;
    }
    const request = route.request();
    const url = new URL(request.url());
    const method = request.method();
    const path = url.pathname;
    calls.push(`${method} ${path}`);

    if (path === "/api/v1/student/access" && method === "POST") {
      accessCount += 1;
      const body: unknown = request.postDataJSON();
      accessBodies.push(body);
      const reply = options.access
        ? options.access(body, accessCount)
        : { body: accessGrant(now) };
      return fulfill(route, reply);
    }

    if (path === "/api/v1/student/attempts" && method === "POST") {
      startCount += 1;
      const reply = options.start
        ? options.start(startCount)
        : { body: { ...attemptView(options, now), answers: [] } };
      return fulfill(route, reply);
    }

    if (path === `/api/v1/student/attempts/${attemptId}` && method === "GET") {
      readCount += 1;
      const reply = options.readAttempt
        ? options.readAttempt(readCount)
        : { body: attemptView(options, now) };
      return fulfill(route, reply);
    }

    if (path.startsWith(`/api/v1/student/attempts/${attemptId}/answers/`) && method === "PUT") {
      const itemId = decodeURIComponent(path.split("/").at(-1) ?? "");
      const call: SaveCall = {
        index: saveCalls.length,
        itemId,
        body: request.postDataJSON() as SaveCall["body"],
        csrf: request.headers()["x-csrf-token"] ?? null,
      };
      saveCalls.push(call);
      if (options.save) return fulfill(route, options.save(call));
      const revision = (revisions.get(itemId) ?? 0) + 1;
      revisions.set(itemId, revision);
      return fulfill(route, {
        body: {
          item_id: itemId,
          revision,
          server_received_at: new Date().toISOString(),
        },
      });
    }

    if (path === `/api/v1/student/attempts/${attemptId}/submit` && method === "POST") {
      submitCount += 1;
      submitKeys.push(request.headers()["idempotency-key"] ?? "");
      const reply = options.submit ? options.submit(submitCount) : { body: receipt(now) };
      return fulfill(route, reply);
    }

    return route.fulfill(
      json({ code: "not_mocked", message: `Unmocked ${method} ${path}` }, 500),
    );
  });

  return {
    calls,
    accessBodies,
    saveCalls,
    submitKeys,
    setOffline(value: boolean) {
      offline = value;
    },
    lastSave(itemId: string): SaveCall | undefined {
      return [...saveCalls].reverse().find((call) => call.itemId === itemId);
    },
    readCount: () => readCount,
  };
}

async function signIn(page: Page) {
  await page.getByLabel("Institución (identificador)").fill("demo-north");
  await page.getByLabel("Código de la evaluación").fill(assignmentCode);
  await page.getByLabel("NIE").fill(syntheticNie);
  await page.getByLabel("PIN de acceso").fill(syntheticPin);
  await page.getByRole("button", { name: "Entrar", exact: true }).click();
}

async function startAttempt(page: Page) {
  await signIn(page);
  await page.getByRole("button", { name: "Comenzar o reanudar la evaluación" }).click();
  await expect(page.getByText(/^Pregunta \d+ de \d+$/)).toBeVisible();
}

async function openQuestion(page: Page, position: number) {
  await page
    .getByRole("button", { name: new RegExp(`^Pregunta ${position + 1}`) })
    .click();
}

async function storageDump(page: Page) {
  return page.evaluate(async () => {
    const local = Object.entries(localStorage).map(([key, value]) => `${key}=${value}`);
    const session = Object.entries(sessionStorage).map(([key, value]) => `${key}=${value}`);
    const records: string[] = [];
    let databases: IDBDatabaseInfo[] = [];
    try {
      if (typeof indexedDB.databases === "function") databases = await indexedDB.databases();
    } catch {
      databases = [];
    }
    for (const info of databases) {
      if (!info.name) continue;
      const database = await new Promise<IDBDatabase>((resolve, reject) => {
        const request = indexedDB.open(info.name as string);
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
      });
      for (const storeName of Array.from(database.objectStoreNames)) {
        const rows = await new Promise<unknown[]>((resolve, reject) => {
          const request = database
            .transaction(storeName, "readonly")
            .objectStore(storeName)
            .getAll();
          request.onsuccess = () => resolve(request.result);
          request.onerror = () => reject(request.error);
        });
        for (const row of rows) records.push(JSON.stringify(row));
      }
      database.close();
    }
    return { local, session, records };
  });
}

async function expectNoSensitiveStorage(page: Page, secrets: string[]) {
  const dump = await storageDump(page);
  const joined = JSON.stringify(dump);
  for (const secret of secrets) {
    expect(joined).not.toContain(secret);
  }
  expect(joined.toLowerCase()).not.toContain("answer_key");
  expect(joined.toLowerCase()).not.toContain("csrf");
  expect(joined.toLowerCase()).not.toContain("pin");
}

test("un acceso inválido muestra un único mensaje genérico y no inicia el intento", async ({
  page,
}) => {
  const api = await mockStudentApi(page, {
    items: oneItem,
    access: () => ({ status: 401, body: { code: "invalid_access", message: "Invalid access" } }),
  });

  await page.goto("/app/estudiante");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Ingresar a la evaluación");
  await signIn(page);

  const alert = page.getByRole("alert");
  await expect(alert).toContainText("No pudimos validar el acceso");
  const text = await alert.innerText();
  expect(text).not.toContain("PIN");
  expect(text).not.toContain("NIE");
  expect(api.calls).not.toContain("POST /api/v1/student/attempts");
  expect(api.accessBodies[0]).toMatchObject({
    tenant_slug: "demo-north",
    assignment_code: assignmentCode,
    nie: syntheticNie,
    pin: syntheticPin,
  });
});

test("el acceso inicia el intento con contador del servidor y navegación por preguntas", async ({
  page,
}) => {
  const api = await mockStudentApi(page, { items });

  await page.goto("/app/estudiante");
  await signIn(page);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Ana López");
  await expect(page.getByRole("button", { name: "Comenzar o reanudar la evaluación" })).toBeVisible();

  await page.getByRole("button", { name: "Comenzar o reanudar la evaluación" }).click();

  await expect(page.getByText("Pregunta 1 de 8")).toBeVisible();
  await expect(page.getByRole("heading", { level: 2, name: "¿Cuánto es 4 + 6?" })).toBeVisible();
  await expect(page.getByRole("timer")).toHaveAccessibleName(/Tiempo restante: \d{2}:\d{2}/);
  await expect(page.getByText("El servidor decide el plazo; tu reloj no lo extiende.")).toBeVisible();
  await expect(page.getByText("Quedan menos de 5 minutos")).toHaveCount(0);
  await expect(
    page.getByRole("navigation", { name: "Preguntas de la evaluación" }),
  ).toBeVisible();

  expect(api.calls.filter((call) => call === "POST /api/v1/student/attempts")).toHaveLength(1);

  await openQuestion(page, 2);
  await expect(page.getByText("Pregunta 3 de 8")).toBeVisible();
  await page.getByRole("button", { name: "Anterior" }).click();
  await expect(page.getByText("Pregunta 2 de 8")).toBeVisible();
  await page.getByRole("button", { name: "Siguiente" }).click();
  await expect(page.getByText("Pregunta 3 de 8")).toBeVisible();

  await expectNoSensitiveStorage(page, [csrfToken, syntheticPin, syntheticNie]);
});

test("cada tipo de pregunta guarda una respuesta con su forma documentada", async ({ page }) => {
  const api = await mockStudentApi(page, { items });

  await page.goto("/app/estudiante");
  await startAttempt(page);

  await page.getByRole("radio", { name: "Diez" }).check();
  await openQuestion(page, 1);
  await page.getByRole("checkbox", { name: "Cuatro" }).check();
  await page.getByRole("checkbox", { name: "Seis" }).check();
  await openQuestion(page, 2);
  await page.getByRole("radio", { name: "Verdadero" }).focus();
  await page.keyboard.press("ArrowDown");
  await expect(page.getByRole("radio", { name: "Falso" })).toBeChecked();
  await openQuestion(page, 3);
  await page.getByLabel("Tu respuesta").fill("San Salvador");
  await openQuestion(page, 4);
  await page.getByLabel("Tu respuesta numérica").fill("3,5");
  await openQuestion(page, 5);
  await page.getByLabel("Espacio 1").fill("San Salvador");
  await openQuestion(page, 6);
  await page.getByLabel("«Suma» corresponde a").selectOption({ label: "6" });
  await openQuestion(page, 7);
  const down = page.getByRole("button", { name: "Bajar «Primero»" });
  await down.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText(/quedó en la posición 2/)).toBeVisible();

  await expect
    .poll(() => new Set(api.saveCalls.map((call) => call.itemId)).size)
    .toBe(items.length);

  expect(api.lastSave(items[0].item_id)?.body).toEqual({
    response: { option_id: "o1" },
    expected_revision: 0,
  });
  // Two checkbox events may collapse into one debounced save; assert the shape
  // of the newest response instead of pinning the revision of a race.
  expect(api.lastSave(items[1].item_id)?.body.response).toEqual({
    option_ids: ["o1", "o2"],
  });
  expect(api.lastSave(items[2].item_id)?.body).toEqual({
    response: { value: false },
    expected_revision: 0,
  });
  expect(api.lastSave(items[3].item_id)?.body).toEqual({
    response: { text: "San Salvador" },
    expected_revision: 0,
  });
  expect(api.lastSave(items[4].item_id)?.body).toEqual({
    response: { value: "3,5" },
    expected_revision: 0,
  });
  expect(api.lastSave(items[5].item_id)?.body).toEqual({
    response: { blanks: { b1: "San Salvador" } },
    expected_revision: 0,
  });
  expect(api.lastSave(items[6].item_id)?.body).toEqual({
    response: { pairs: { l1: "r1" } },
    expected_revision: 0,
  });
  expect(api.lastSave(items[7].item_id)?.body).toEqual({
    response: { order: ["i2", "i1"] },
    expected_revision: 0,
  });
  for (const call of api.saveCalls) {
    expect(call.csrf).toBe(csrfToken);
  }

  await expect(page.getByText("Guardado", { exact: true })).toBeVisible();
  await expectNoSensitiveStorage(page, [csrfToken, syntheticPin, syntheticNie]);
});

test("un conflicto de revisión recarga el ítem y conserva la respuesta local", async ({ page }) => {
  const serverAnswer: SavedAnswerFixture = {
    item_id: singleItem[0].item_id,
    response: { option_id: "o2" },
    revision: 4,
    server_received_at: new Date().toISOString(),
  };
  const api = await mockStudentApi(page, {
    items: singleItem,
    answers: [serverAnswer],
    save: (call) =>
      call.index === 0
        ? { status: 409, body: { code: "revision_conflict", message: "Answer revision conflict" } }
        : {
            body: {
              item_id: call.itemId,
              revision: 5,
              server_received_at: new Date().toISOString(),
            },
          },
    readAttempt: () => ({ body: attemptView({ items: singleItem, answers: [serverAnswer] }, Date.now()) }),
  });

  await page.goto("/app/estudiante");
  await startAttempt(page);
  await page.getByRole("radio", { name: "Diez" }).check();

  await expect(
    page.getByText("Tu respuesta quedó guardada localmente y está pendiente de sincronizar."),
  ).toBeVisible();
  await expect.poll(() => api.saveCalls.length, { timeout: 15000 }).toBe(2);
  expect(api.readCount()).toBeGreaterThan(0);
  expect(api.saveCalls[1].body).toEqual({
    response: { option_id: "o1" },
    expected_revision: 4,
  });
  await expect(page.getByRole("radio", { name: "Diez" })).toBeChecked();
  await expect(
    page.getByText("Tu respuesta pendiente se sincronizó con el servidor."),
  ).toBeVisible({ timeout: 10000 });
});

test("las respuestas sin conexión quedan en la cola y se sincronizan al reconectar", async ({
  page,
  context,
}) => {
  const api = await mockStudentApi(page, { items: oneItem });

  await page.goto("/app/estudiante");
  await startAttempt(page);

  api.setOffline(true);
  await context.setOffline(true);
  await page.getByLabel("Tu respuesta").fill("respuesta sin red");
  await expect(page.getByText("Sin conexión · 1 respuesta en cola")).toBeVisible();
  expect(api.saveCalls).toHaveLength(0);
  await expectNoSensitiveStorage(page, [csrfToken, syntheticPin, syntheticNie]);

  api.setOffline(false);
  await context.setOffline(false);
  await expect.poll(() => api.saveCalls.length).toBe(1);
  expect(api.saveCalls[0].body).toEqual({
    response: { text: "respuesta sin red" },
    expected_revision: 0,
  });
  await expect(page.getByText("Guardado", { exact: true })).toBeVisible();
  await expect(page.getByText(/respuestas? en cola/)).toHaveCount(0);
});

test("una sesión vencida conserva la cola y se reanuda con el PIN", async ({ page, context }) => {
  const api = await mockStudentApi(page, {
    items: oneItem,
    save: (call) =>
      call.index === 0
        ? { status: 401, body: { code: "invalid_session", message: "Valid student session required" } }
        : {
            body: {
              item_id: call.itemId,
              revision: 1,
              server_received_at: new Date().toISOString(),
            },
          },
  });

  await page.goto("/app/estudiante");
  await startAttempt(page);

  api.setOffline(true);
  await context.setOffline(true);
  await page.getByLabel("Tu respuesta").fill("texto conservado");
  await expect(page.getByText("Sin conexión · 1 respuesta en cola")).toBeVisible();

  api.setOffline(false);
  await context.setOffline(false);
  await expect(page.getByText("Necesitás ingresar tu PIN de nuevo")).toBeVisible();
  await expect(page.getByLabel("Tu respuesta")).toHaveValue("texto conservado");
  await expect(page.getByText("respuesta en cola")).toBeVisible();

  await page.getByLabel("PIN de acceso").fill("pin-renovado-2");
  await page.getByRole("button", { name: "Reanudar con mi PIN" }).click();

  await expect.poll(() => api.accessBodies.length).toBe(2);
  expect(api.accessBodies[1]).toMatchObject({
    tenant_slug: "demo-north",
    assignment_code: assignmentCode,
    nie: syntheticNie,
    pin: "pin-renovado-2",
  });
  await expect.poll(() => api.saveCalls.length).toBe(2);
  expect(api.saveCalls[1].body).toEqual({
    response: { text: "texto conservado" },
    expected_revision: 0,
  });
  await expect(page.getByText("Guardado", { exact: true })).toBeVisible();
});

test("la entrega reutiliza la misma Idempotency-Key y muestra el recibo sin nota", async ({
  page,
}) => {
  const api = await mockStudentApi(page, {
    items: oneItem,
    submit: (index) =>
      index === 1
        ? { status: 503, body: { code: "staff_unavailable", message: "Staff authentication unavailable" } }
        : { body: receipt(Date.now()) },
  });

  await page.goto("/app/estudiante");
  await startAttempt(page);
  await page.getByLabel("Tu respuesta").fill("entrega final");

  await page.getByRole("button", { name: "Entregar evaluación" }).click();
  const dialog = page.getByRole("dialog", { name: "¿Entregar la evaluación?" });
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Sí, entregar" }).click();

  await expect(page.getByText("No pudimos registrar la entrega")).toBeVisible();
  await page.getByRole("button", { name: "Reintentar entrega" }).click();

  await expect(page.getByRole("heading", { level: 1, name: "Entrega registrada" })).toBeVisible();
  await expect(page.getByText("Entrega confirmada").first()).toBeVisible();
  expect(api.submitKeys).toHaveLength(2);
  expect(api.submitKeys[0]).toMatch(/^[!-~]{8,128}$/);
  expect(api.submitKeys[1]).toBe(api.submitKeys[0]);

  const bodyText = await page.locator("body").innerText();
  expect(bodyText).toContain(attemptId);
  expect(bodyText).toContain(assignmentCode);
  expect(bodyText).toContain("El recibo no incluye la nota ni las respuestas correctas");
  expect(bodyText).not.toContain("Puntaje");
  expect(bodyText).not.toContain("/ 10");

  await expectNoSensitiveStorage(page, [csrfToken, syntheticPin, syntheticNie, "entrega final"]);
});

test("una entrega fuera de plazo explica que las respuestas se conservaron", async ({ page }) => {
  await mockStudentApi(page, {
    items: oneItem,
    submit: () => ({ status: 409, body: { code: "attempt_expired", message: "Attempt expired" } }),
  });

  await page.goto("/app/estudiante");
  await startAttempt(page);
  await page.getByLabel("Tu respuesta").fill("respuesta tardía");

  await page.getByRole("button", { name: "Entregar evaluación" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Sí, entregar" }).click();

  await expect(page.getByText("El plazo ya había pasado")).toBeVisible();
  await expect(page.getByText("Tus respuestas quedaron guardadas")).toBeVisible();
  await expect(page.getByText("El intento quedó cerrado porque el plazo del servidor venció")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Entrega registrada" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Entregar evaluación" })).toBeDisabled();
});

test("el contador avisa cerca del cierre sin extender el plazo", async ({ page }) => {
  await mockStudentApi(page, { items: oneItem, deadlineInMs: 2 * 60 * 1000 });

  await page.goto("/app/estudiante");
  await startAttempt(page);

  await expect(page.getByRole("timer")).toHaveAccessibleName(/Tiempo restante: 0\d:\d{2}/);
  await expect(page.getByText("Quedan menos de 5 minutos")).toBeVisible();
  await expect(page.getByText("El servidor decide el plazo; tu reloj no lo extiende.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Extender tiempo" })).toHaveCount(0);
});
