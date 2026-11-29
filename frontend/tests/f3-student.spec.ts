/**
 * F3 student support UI-contract test.
 *
 * Intercepts REST with `page.route` to prove the optional capability preflight,
 * the pause overlay that keeps the queued answer, the support polling, the
 * message inbox with acknowledge and the harmless duplicate event batch. It is
 * NOT proof of the real API, cookies or database.
 */
import { expect, test } from "@playwright/test";
import type { Page, Route } from "@playwright/test";

const attemptId = "90000000-0000-4000-8000-000000000001";
const csrfToken = "f3-ui-contract-student-csrf-not-a-real-secret";
const assignmentCode = "COD-7A";
const syntheticPin = "pin-sintetico-1";
const syntheticNie = "00123";
const messageId = "c0000000-0000-4000-8000-000000000001";

const item = {
  item_id: "a0000000-0000-4000-8000-000000000001",
  position: 0,
  type: "short_answer",
  stem: "Escribí el nombre de la capital de El Salvador.",
  body: {},
  points: "1.00",
  max_points: "1.00",
};

interface SupportMessage {
  id: string;
  body: string;
  created_at: string;
  acknowledged_at: string | null;
}

interface SupportFixture {
  attempt_id: string;
  status: string;
  paused: boolean;
  paused_at: string | null;
  extra_attempts: number;
  deadline_at: string;
  messages: SupportMessage[];
}

interface EventBatch {
  events: Array<{ event_id: string; type: string; occurred_at: string; payload?: unknown }>;
}

interface ApiCall {
  method: string;
  path: string;
  body: unknown;
  csrf: string | null;
}

interface MockOptions {
  support?: (index: number) => SupportFixture;
  save?: (index: number) => { status: number; body: unknown };
  events?: (call: { index: number; batch: EventBatch }) => { status: number; body: unknown };
  messages?: SupportMessage[];
  /** Attempt payload deadline; the support deadline is the one that governs. */
  attemptDeadline?: string;
}

function json(body: unknown, status = 200) {
  return {
    status,
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  };
}

async function fulfill(route: Route, body: unknown, status = 200) {
  await route.fulfill(json(body, status));
}

async function bodyOf(route: Route): Promise<unknown> {
  try {
    return route.request().postDataJSON();
  } catch {
    return null;
  }
}

const deadline = () => new Date(Date.now() + 20 * 60 * 1000).toISOString();

function supportView(overrides: Partial<SupportFixture> = {}): SupportFixture {
  return {
    attempt_id: attemptId,
    status: "active",
    paused: false,
    paused_at: null,
    extra_attempts: 0,
    deadline_at: deadline(),
    messages: [],
    ...overrides,
  };
}

async function mockStudentApi(page: Page, options: MockOptions = {}) {
  const calls: ApiCall[] = [];
  const attemptDeadline = options.attemptDeadline ?? deadline();
  let supportCalls = 0;
  let saveCalls = 0;
  let eventCalls = 0;
  let submitCalls = 0;
  const ackCalls: ApiCall[] = [];
  const eventBatches: EventBatch[] = [];

  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const method = request.method();
    const path = url.pathname;
    const call: ApiCall = {
      method,
      path,
      body: method === "GET" ? null : await bodyOf(route),
      csrf: request.headers()["x-csrf-token"] ?? null,
    };
    calls.push(call);

    if (path === "/api/v1/student/access" && method === "POST") {
      return fulfill(route, {
        first_name: "Ana",
        last_name: "López",
        assignment_id: "80000000-0000-4000-8000-000000000001",
        starts_at: new Date(Date.now() - 60 * 60 * 1000).toISOString(),
        ends_at: new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString(),
        csrf_token: csrfToken,
        expires_at: new Date(Date.now() + 30 * 60 * 1000).toISOString(),
      });
    }

    if (path === "/api/v1/student/attempts" && method === "POST") {
      return fulfill(route, {
        attempt_id: attemptId,
        status: "active",
        started_at: new Date(Date.now() - 5000).toISOString(),
        deadline_at: attemptDeadline,
        submitted_at: null,
        assignment_code: assignmentCode,
        items: [item],
        answers: [],
      });
    }

    if (path === `/api/v1/student/attempts/${attemptId}` && method === "GET") {
      return fulfill(route, {
        attempt_id: attemptId,
        status: "active",
        started_at: new Date(Date.now() - 5000).toISOString(),
        deadline_at: attemptDeadline,
        submitted_at: null,
        assignment_code: assignmentCode,
        items: [item],
        answers: [],
      });
    }

    if (path === `/api/v1/student/attempts/${attemptId}/submit` && method === "POST") {
      submitCalls += 1;
      return fulfill(route, {
        attempt_id: attemptId,
        submitted_at: new Date().toISOString(),
        exam_version: 1,
        status: "submitted",
        assignment_code: assignmentCode,
      });
    }

    if (path === `/api/v1/student/attempts/${attemptId}/support` && method === "GET") {
      supportCalls += 1;
      const reply = options.support
        ? options.support(supportCalls)
        : supportView({ messages: options.messages ?? [] });
      return fulfill(route, reply);
    }

    if (path === `/api/v1/student/attempts/${attemptId}/events` && method === "POST") {
      eventCalls += 1;
      const batch = (call.body ?? { events: [] }) as EventBatch;
      eventBatches.push(batch);
      const reply = options.events
        ? options.events({ index: eventCalls, batch })
        : { status: 200, body: { accepted: batch.events.length, duplicates: 0, incidents: [] } };
      return fulfill(route, reply.body, reply.status);
    }

    if (path === `/api/v1/student/attempts/${attemptId}/messages/${messageId}/ack` && method === "POST") {
      ackCalls.push(call);
      return route.fulfill({ status: 204, body: "" });
    }

    if (path.startsWith(`/api/v1/student/attempts/${attemptId}/answers/`) && method === "PUT") {
      saveCalls += 1;
      const reply = options.save
        ? options.save(saveCalls)
        : {
            status: 200,
            body: {
              item_id: item.item_id,
              revision: saveCalls,
              server_received_at: new Date().toISOString(),
            },
          };
      return fulfill(route, reply.body, reply.status);
    }

    return fulfill(route, { code: "not_mocked", message: `Unmocked ${method} ${path}` }, 500);
  });

  return {
    calls,
    ackCalls,
    eventBatches,
    supportCalls: () => supportCalls,
    submitCalls: () => submitCalls,
  };
}

async function startAttempt(page: Page) {
  await page.goto("/app/estudiante");
  await page.getByLabel("Institución (identificador)").fill("demo-north");
  await page.getByLabel("Código de la evaluación").fill(assignmentCode);
  await page.getByLabel("NIE").fill(syntheticNie);
  await page.getByLabel("PIN de acceso").fill(syntheticPin);
  await page.getByRole("button", { name: "Entrar", exact: true }).click();
  await page.getByRole("button", { name: "Comenzar o reanudar la evaluación" }).click();
  await expect(page.getByText(/^Pregunta \d+ de \d+$/)).toBeVisible();
}

test("the capability preflight explains the limits and never requests the camera", async ({
  page,
}) => {
  await page.addInitScript(() => {
    let calls = 0;
    const media = navigator.mediaDevices;
    if (media && typeof media.getUserMedia === "function") {
      try {
        media.getUserMedia = () => {
          calls += 1;
          return Promise.reject(new Error("The preflight must not request the camera"));
        };
      } catch {
        // Some engines expose a read-only property; the count stays at zero.
      }
    }
    Object.defineProperty(window, "__cameraCalls", { get: () => calls });
  });
  await mockStudentApi(page, {
    events: () => ({ status: 200, body: { accepted: 1, duplicates: 0, incidents: [] } }),
  });

  await page.goto("/app/estudiante");
  await page.getByLabel("Institución (identificador)").fill("demo-north");
  await page.getByLabel("Código de la evaluación").fill(assignmentCode);
  await page.getByLabel("NIE").fill(syntheticNie);
  await page.getByLabel("PIN de acceso").fill(syntheticPin);
  await page.getByRole("button", { name: "Entrar", exact: true }).click();

  await expect(
    page.getByRole("heading", { name: "Revisión rápida del dispositivo (opcional)" }),
  ).toBeVisible();
  await expect(page.getByText("No bloquea la evaluación", { exact: false })).toBeVisible();
  await expect(
    page.getByText("Las señales son técnicas y no confirman nada por sí solas", { exact: false }),
  ).toBeVisible();
  await expect(
    page.getByText("alternativa equivalente", { exact: false }),
  ).toBeVisible();
  await expect(page.getByText("no se solicita permiso", { exact: false })).toBeVisible();
  await expect(page.getByRole("list", { name: "Capacidades del dispositivo" })).toBeVisible();

  // The preflight never blocks: the attempt can still start.
  await expect(
    page.getByRole("button", { name: "Comenzar o reanudar la evaluación" }),
  ).toBeEnabled();

  const cameraCalls = await page.evaluate(
    () => (window as unknown as { __cameraCalls: number }).__cameraCalls,
  );
  expect(cameraCalls).toBe(0);
});

test("a paused attempt keeps the queued answer and sends it after the resume", async ({ page }) => {
  const api = await mockStudentApi(page, {
    support: (index) =>
      index === 1
        ? supportView()
        : index === 2
          ? supportView({ paused: true, paused_at: "2026-12-01T14:05:00Z" })
          : supportView({ extra_attempts: 1 }),
    save: (index) =>
      index === 1
        ? { status: 409, body: { code: "attempt_paused", message: "Attempt paused" } }
        : {
            status: 200,
            body: {
              item_id: item.item_id,
              revision: 1,
              server_received_at: new Date().toISOString(),
            },
          },
  });

  await startAttempt(page);
  await page.getByLabel("Tu respuesta").fill("respuesta en pausa");

  // The pause panel is the announced region; scope the copy to it so the sync
  // hint (which also mentions the pause) cannot make the locator ambiguous.
  const pausePanel = page.getByRole("alert", { name: "La evaluación está en pausa" });
  await expect(pausePanel).toBeVisible();
  await expect(
    pausePanel.getByRole("heading", { name: "La evaluación está en pausa" }),
  ).toBeVisible();
  await expect(
    pausePanel.getByText("Tus respuestas quedan en cola: 1.", { exact: false }),
  ).toBeVisible();
  await expect(
    pausePanel.getByText(
      "El tiempo en pausa no corre: el servidor ajusta el plazo cuando se reanude.",
    ),
  ).toBeVisible();

  await page.getByRole("button", { name: "Consultar estado" }).click();

  await expect(page.getByRole("alert", { name: "La evaluación está en pausa" })).toHaveCount(0);
  await expect(page.getByLabel("Tu respuesta")).toHaveValue("respuesta en pausa");
  await expect.poll(() => api.calls.filter((call) => call.method === "PUT").length).toBe(2);
  const saves = api.calls.filter((call) => call.method === "PUT");
  expect(saves[1].body).toEqual({
    response: { text: "respuesta en pausa" },
    expected_revision: 0,
  });
  await expect(page.getByText("Guardado", { exact: true })).toBeVisible();
  await expect(page.getByText("Intento adicional autorizado", { exact: false })).toBeVisible();
});

async function beginAttempt(page: Page) {
  await page.goto("/app/estudiante");
  await page.getByLabel("Institución (identificador)").fill("demo-north");
  await page.getByLabel("Código de la evaluación").fill(assignmentCode);
  await page.getByLabel("NIE").fill(syntheticNie);
  await page.getByLabel("PIN de acceso").fill(syntheticPin);
  await page.getByRole("button", { name: "Entrar", exact: true }).click();
  await page.getByRole("button", { name: "Comenzar o reanudar la evaluación" }).click();
}

test("the countdown follows the support deadline after a resume-refetch", async ({ page }) => {
  // The attempt payload keeps a stale two-hour deadline; only the support
  // endpoint reports the real one after the resume.
  const staleAttemptDeadline = new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString();
  const resumedDeadline = () => new Date(Date.now() + 20 * 60 * 1000).toISOString();
  await mockStudentApi(page, {
    attemptDeadline: staleAttemptDeadline,
    support: (index) =>
      index <= 1
        ? supportView({
            paused: true,
            paused_at: "2026-12-01T14:05:00Z",
            deadline_at: staleAttemptDeadline,
          })
        : supportView({ deadline_at: resumedDeadline() }),
  });

  await beginAttempt(page);
  const pausePanel = page.getByRole("alert", { name: "La evaluación está en pausa" });
  await expect(pausePanel).toBeVisible();

  await page.getByRole("button", { name: "Consultar estado" }).click();

  await expect(pausePanel).toHaveCount(0);
  await expect(page.getByRole("timer")).toHaveAccessibleName(
    /Tiempo restante: (19|20):\d{2}/,
  );
});

test("submit stays reachable while the attempt is paused and keeps the queued answer", async ({
  page,
}) => {
  const api = await mockStudentApi(page, {
    support: (index) =>
      index <= 1
        ? supportView()
        : supportView({ paused: true, paused_at: "2026-12-01T14:05:00Z" }),
    save: () => ({ status: 409, body: { code: "attempt_paused", message: "Attempt paused" } }),
  });

  await startAttempt(page);
  await page.getByLabel("Tu respuesta").fill("respuesta en pausa");

  const pausePanel = page.getByRole("alert", { name: "La evaluación está en pausa" });
  await expect(pausePanel).toBeVisible();
  await expect(
    pausePanel.getByText("Tus respuestas quedan en cola: 1.", { exact: false }),
  ).toBeVisible();

  // The server accepts submitting a paused attempt, so the control must stay
  // reachable instead of disappearing with the question editor.
  const submit = page.getByRole("button", { name: "Entregar evaluación" });
  await expect(submit).toBeVisible();
  await expect(submit).toBeEnabled();

  await submit.click();
  const dialog = page.getByRole("dialog", { name: "¿Entregar la evaluación?" });
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Volver a revisar" }).click();

  await expect(pausePanel).toBeVisible();
  await expect(
    pausePanel.getByText("Tus respuestas quedan en cola: 1.", { exact: false }),
  ).toBeVisible();
  expect(api.submitCalls()).toBe(0);
});

test("the message inbox acknowledges a message and reports it as read", async ({ page }) => {
  const api = await mockStudentApi(page, {
    messages: [
      {
        id: messageId,
        body: "Revisá la pregunta 3 antes de entregar.",
        created_at: "2026-12-01T14:07:00Z",
        acknowledged_at: null,
      },
    ],
    support: (index) =>
      index === 1
        ? supportView({
            messages: [
              {
                id: messageId,
                body: "Revisá la pregunta 3 antes de entregar.",
                created_at: "2026-12-01T14:07:00Z",
                acknowledged_at: null,
              },
            ],
          })
        : supportView({
            messages: [
              {
                id: messageId,
                body: "Revisá la pregunta 3 antes de entregar.",
                created_at: "2026-12-01T14:07:00Z",
                acknowledged_at: "2026-12-01T14:12:00Z",
              },
            ],
          }),
  });

  await startAttempt(page);
  await expect(page.getByText("Mensajes de tu docente")).toBeVisible();
  await expect(page.getByText("Revisá la pregunta 3 antes de entregar.")).toBeVisible();
  await expect(page.getByText("Sin leer", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Confirmar lectura" }).click();

  await expect.poll(() => api.ackCalls.length).toBe(1);
  expect(api.ackCalls[0].path).toBe(
    `/api/v1/student/attempts/${attemptId}/messages/${messageId}/ack`,
  );
  expect(api.ackCalls[0].csrf).toBe(csrfToken);
  await expect(page.getByText("Leído", { exact: true })).toBeVisible();
  await expect(page.getByText("Sin leer", { exact: true })).toHaveCount(0);
});

test("a duplicate event batch is harmless and reported as deduplicated", async ({ page }) => {
  const api = await mockStudentApi(page, {
    events: ({ batch }) => ({
      status: 200,
      body: { accepted: 1, duplicates: batch.events.length - 1, incidents: [] },
    }),
  });

  await startAttempt(page);

  await page.evaluate(() => {
    window.dispatchEvent(new Event("offline"));
    window.dispatchEvent(new Event("online"));
  });

  await expect.poll(() => api.eventBatches.length).toBeGreaterThanOrEqual(1);
  const batch = api.eventBatches[0];
  expect(batch.events).toHaveLength(2);
  expect(batch.events.map((event) => event.type)).toEqual(["network_lost", "network_restored"]);
  for (const event of batch.events) {
    expect(event.event_id).toMatch(
      /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i,
    );
    expect(Number.isNaN(Date.parse(event.occurred_at))).toBe(false);
  }

  await expect(
    page.getByText("El servidor aceptó 1 señal nueva y descartó 1 duplicada.", { exact: false }),
  ).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});
