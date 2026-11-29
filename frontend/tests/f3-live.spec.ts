/**
 * F3 live panel UI-contract test.
 *
 * Intercepts REST with `page.route` and the assignment socket with
 * `page.routeWebSocket`. It proves the panel renders the snapshot, applies
 * frames, rebuilds from REST after a sequence gap, stops after a revocation close
 * code and reuses one Idempotency-Key per command submission. It is NOT proof of
 * the real hub, cookies or database; the parent runs it at the integration seam
 * after wiring `/app/f3` into the authenticated staff shell.
 */
import { expect, test } from "@playwright/test";
import type { Page, Route, WebSocketRoute } from "@playwright/test";

const tenant = "00000000-0000-4000-8000-000000000001";
const csrf = "f3-ui-contract-csrf-token-not-a-real-secret";
const userId = "70000000-0000-4000-8000-000000000001";
const assignmentId = "80000000-0000-4000-8000-000000000001";
const groupId = "20000000-0000-4000-8000-000000000001";
const attemptAna = "90000000-0000-4000-8000-000000000001";
const attemptBruno = "90000000-0000-4000-8000-000000000002";
const attemptCarla = "90000000-0000-4000-8000-000000000003";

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

interface LiveAttemptFixture {
  attempt_id: string;
  status: string;
  student: { external_id: string; first_name: string; last_name: string };
  connection: "connected" | "stale" | "offline";
  last_seen_at: string | null;
  paused: boolean;
  paused_at: string | null;
  deadline_at: string;
  answered: number;
  total: number;
  open_incidents: Array<{
    kind: string;
    severity: string;
    occurrences: number;
    last_occurred_at: string;
  }>;
  unread_messages: number;
}

function attempt(overrides: Partial<LiveAttemptFixture> & Pick<LiveAttemptFixture, "attempt_id" | "student">): LiveAttemptFixture {
  return {
    status: "active",
    connection: "connected",
    last_seen_at: "2026-12-01T14:10:00Z",
    paused: false,
    paused_at: null,
    deadline_at: "2026-12-01T15:10:00Z",
    answered: 2,
    total: 8,
    open_incidents: [],
    unread_messages: 0,
    ...overrides,
  };
}

const anaLopez = { external_id: "00123", first_name: "Ana", last_name: "López" };
const brunoMejia = { external_id: "00124", first_name: "Bruno", last_name: "Mejía" };
const carlaRivera = { external_id: "00125", first_name: "Carla", last_name: "Rivera" };

function snapshot(attempts: LiveAttemptFixture[]) {
  return { assignment, attempts };
}

const initialSnapshot = snapshot([
  attempt({
    attempt_id: attemptAna,
    student: anaLopez,
    answered: 2,
    total: 8,
    open_incidents: [
      {
        kind: "visibility_hidden",
        severity: "info",
        occurrences: 2,
        last_occurred_at: "2026-12-01T14:09:00Z",
      },
    ],
    unread_messages: 2,
  }),
  attempt({
    attempt_id: attemptBruno,
    student: brunoMejia,
    connection: "offline",
    status: "active",
    paused: true,
    paused_at: "2026-12-01T14:05:00Z",
    answered: 8,
    total: 8,
  }),
  attempt({
    attempt_id: attemptCarla,
    student: carlaRivera,
    status: "submitted",
    answered: 8,
    total: 8,
  }),
]);

const timeline = {
  attempt: {
    attempt_id: attemptAna,
    status: "active",
    student: anaLopez,
    paused: false,
    paused_at: null,
    deadline_at: "2026-12-01T15:10:00Z",
    answered: 2,
    total: 8,
    items: [
      { item_id: "a0000000-0000-4000-8000-000000000001", position: 0, answered: true },
      { item_id: "a0000000-0000-4000-8000-000000000002", position: 1, answered: false },
      { item_id: "a0000000-0000-4000-8000-000000000003", position: 2, answered: false },
    ],
  },
  events: [
    {
      event_id: "e0000000-0000-4000-8000-000000000001",
      type: "visibility_hidden",
      occurred_at: "2026-12-01T14:08:00Z",
      payload: { source: "browser" },
    },
  ],
  incidents: [
    {
      id: "b0000000-0000-4000-8000-000000000001",
      kind: "visibility_hidden",
      severity: "info",
      status: "open",
      occurrences: 2,
      first_occurred_at: "2026-12-01T14:08:00Z",
      last_occurred_at: "2026-12-01T14:09:00Z",
      resolved_at: null,
      resolved_by: null,
      resolution_note: null,
    },
  ],
  messages: [
    {
      id: "c0000000-0000-4000-8000-000000000001",
      body: "Revisá la pregunta 3 antes de entregar.",
      created_at: "2026-12-01T14:07:00Z",
      acknowledged_at: null,
    },
  ],
  commands: [
    {
      command_id: "50000000-0000-4000-8000-0000000000c1",
      kind: "message",
      motive: "Recordatorio de revisión",
      status: "applied",
      actor_user_id: userId,
      created_at: "2026-12-01T14:07:00Z",
      result: {},
    },
  ],
};

interface ApiCall {
  method: string;
  path: string;
  body: unknown;
  idempotencyKey: string | null;
}

interface MockOptions {
  roles?: string[];
  live?: (index: number) => unknown;
  commands?: (index: number, call: ApiCall) => { status: number; body: unknown };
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

async function mockApi(page: Page, options: MockOptions = {}) {
  const roles = options.roles ?? ["teacher"];
  const session = { user_id: userId, tenant_id: tenant, roles, csrf_token: csrf };
  const calls: ApiCall[] = [];
  let liveCalls = 0;
  let commandCalls = 0;

  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const method = request.method();
    const path = url.pathname;
    const call: ApiCall = {
      method,
      path,
      body: method === "GET" ? null : await bodyOf(route),
      idempotencyKey: request.headers()["idempotency-key"] ?? null,
    };
    calls.push(call);

    const prefix = `/api/v1/tenants/${tenant}`;

    if (path === "/api/v1/auth/login" && method === "POST") return fulfill(route, session);
    if (path === "/api/v1/auth/me" && method === "GET") return fulfill(route, session);
    if (path === `${prefix}/assignments` && method === "GET") {
      return fulfill(route, [assignment]);
    }
    if (path === `${prefix}/assignments/${assignmentId}/live` && method === "GET") {
      liveCalls += 1;
      const body = options.live ? options.live(liveCalls) : initialSnapshot;
      return fulfill(route, body);
    }
    if (path === `${prefix}/attempts/${attemptAna}/timeline` && method === "GET") {
      return fulfill(route, timeline);
    }
    if (path.startsWith(`${prefix}/attempts/`) && path.endsWith("/commands") && method === "POST") {
      commandCalls += 1;
      const reply = options.commands
        ? options.commands(commandCalls, call)
        : {
            status: 200,
            body: {
              command_id: "d0000000-0000-4000-8000-000000000001",
              kind: (call.body as { kind?: string } | null)?.kind ?? "pause",
              status: "applied",
              result: {},
            },
          };
      return fulfill(route, reply.body, reply.status);
    }
    if (path.startsWith(`${prefix}/incidents/`) && path.endsWith("/resolve") && method === "POST") {
      return fulfill(route, {
        id: "b0000000-0000-4000-8000-000000000001",
        kind: "visibility_hidden",
        status: "resolved",
        resolution_note: "Revisado",
      });
    }

    return fulfill(route, { code: "not_mocked", message: `Unmocked ${method} ${path}` }, 500);
  });

  return {
    calls,
    liveCalls: () => liveCalls,
    commandCalls: () => commandCalls,
    commands: () => calls.filter((call) => call.path.endsWith("/commands")),
  };
}

interface SocketHarness {
  sockets: WebSocketRoute[];
  send: (frame: unknown) => void;
  close: (code: number, reason?: string) => void;
  latestSequence: () => number;
}

async function mockSocket(page: Page, firstSnapshot: unknown): Promise<SocketHarness> {
  const sockets: WebSocketRoute[] = [];
  let sequence = 0;

  await page.routeWebSocket("**/ws/v1/assignments/**", (ws) => {
    sockets.push(ws);
    ws.onMessage((message) => {
      const parsed = JSON.parse(String(message)) as { type?: string };
      if (parsed.type === "ping") {
        ws.send(JSON.stringify({ type: "pong", sequence, occurred_at: new Date().toISOString() }));
      }
    });
    sequence = 1;
    ws.send(
      JSON.stringify({
        event_id: "f0000000-0000-4000-8000-000000000001",
        type: "snapshot",
        sequence,
        occurred_at: new Date().toISOString(),
        payload: firstSnapshot,
      }),
    );
  });

  return {
    sockets,
    send(frame: unknown) {
      const socket = sockets.at(-1);
      if (!socket) throw new Error("No routed socket yet");
      const record = frame as { sequence?: number };
      if (typeof record.sequence === "number") sequence = record.sequence;
      socket.send(JSON.stringify(frame));
    },
    close(code: number, reason = "closed") {
      sockets.at(-1)?.close({ code, reason });
    },
    latestSequence: () => sequence,
  };
}

function frame(type: string, sequence: number, payload: unknown) {
  return {
    event_id: `f0000000-0000-4000-8000-0000000000${String(sequence).padStart(2, "0")}`,
    type,
    sequence,
    occurred_at: "2026-12-01T14:12:00Z",
    payload,
  };
}

/**
 * Waits until the panel opened its socket and applied the snapshot frame. Tests
 * that push frames must call this first: sending into a socket the panel has not
 * created yet would silently apply nothing.
 */
async function waitForLiveSnapshot(
  page: Page,
  socket: SocketHarness,
  name = "Ana López",
) {
  await expect.poll(() => socket.sockets.length).toBe(1);
  await expect(page.getByRole("row").filter({ hasText: name })).toBeVisible();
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

async function enterPanel(page: Page) {
  // The parent wires `/app/f3` inside the authenticated staff shell. Sign in at
  // `/app` first so the session cookie exists, then open the panel route.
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
}

test("renders the live snapshot with technical connection, progress and incidents", async ({
  page,
}) => {
  await mockApi(page);
  const socket = await mockSocket(page, initialSnapshot);
  await enterPanel(page);

  await expect(page.getByRole("heading", { level: 1, name: "Soporte en vivo" })).toBeVisible();
  await expect(page.getByLabel("Asignación")).toHaveValue(assignmentId);

  // Explicit limits: no camera, no video, no biometrics and no fraud claim.
  await expect(
    page.getByText("La conexión es una señal técnica, no una prueba de fraude", { exact: false }),
  ).toBeVisible();
  await expect(
    page.getByText("No hay cámara, video ni biometría en esta pantalla", { exact: false }),
  ).toBeVisible();

  const row = page.getByRole("row").filter({ hasText: "Ana López" });
  await expect(row).toContainText("Conectado");
  await expect(row).toContainText("2 de 8 respondidas");
  await expect(row).toContainText("Pestaña oculta ×2");
  await expect(row).toContainText("2 sin leer");

  const offlineRow = page.getByRole("row").filter({ hasText: "Bruno Mejía" });
  await expect(offlineRow).toContainText("Sin conexión");
  await expect(offlineRow).toContainText("En pausa");

  // Connection state is technical and only meaningful for attempts in progress.
  const finished = page.getByRole("row").filter({ hasText: "Carla Rivera" });
  await expect(finished).toContainText("No aplica");

  expect(socket.sockets).toHaveLength(1);
});

test("an incident_open frame updates the chip without a refetch", async ({ page }) => {
  const api = await mockApi(page);
  const socket = await mockSocket(page, initialSnapshot);
  await enterPanel(page);
  await waitForLiveSnapshot(page, socket);

  const row = page.getByRole("row").filter({ hasText: "Ana López" });
  await expect(row).not.toContainText("Red interrumpida");

  socket.send(
    frame("incident_open", 2, {
      attempt_id: attemptAna,
      incident: {
        kind: "network_lost",
        severity: "info",
        occurrences: 1,
        last_occurred_at: "2026-12-01T14:12:00Z",
      },
    }),
  );

  await expect(row).toContainText("Red interrumpida ×1");
  expect(api.liveCalls()).toBe(0);
});

test("a sequence gap rebuilds the state from REST and says so", async ({ page }) => {
  const api = await mockApi(page, {
    live: () =>
      snapshot([
        attempt({ attempt_id: attemptAna, student: anaLopez }),
        attempt({ attempt_id: attemptCarla, student: carlaRivera, status: "active" }),
      ]),
  });
  const socket = await mockSocket(page, initialSnapshot);
  await enterPanel(page);
  await waitForLiveSnapshot(page, socket);

  // Sequence 6 after the baseline 1 skips 2–5: the client must refetch REST.
  socket.send(
    frame("attempt_updated", 6, {
      attempt: attempt({ attempt_id: attemptCarla, student: carlaRivera }),
    }),
  );

  await expect(page.getByRole("row").filter({ hasText: "Carla Rivera" })).toHaveCount(1);
  await expect(page.getByText("Estado reconstruido desde el servidor.")).toBeVisible();
  expect(api.liveCalls()).toBeGreaterThanOrEqual(1);
});

test("a duplicate frame is ignored instead of creating a second row", async ({ page }) => {
  await mockApi(page);
  const socket = await mockSocket(page, initialSnapshot);
  await enterPanel(page);
  await waitForLiveSnapshot(page, socket);

  const update = frame("attempt_updated", 2, {
    attempt: attempt({ attempt_id: attemptCarla, student: carlaRivera }),
  });
  socket.send(update);
  socket.send(update);

  await expect(page.getByRole("row").filter({ hasText: "Carla Rivera" })).toHaveCount(1);
  await expect(page.getByText("Actualización de intento", { exact: false })).toHaveCount(1);
});

test("a revoked socket shows the revocation message and stops reconnecting", async ({ page }) => {
  await mockApi(page);
  const socket = await mockSocket(page, initialSnapshot);
  await enterPanel(page);
  await waitForLiveSnapshot(page, socket);
  socket.close(4403, "Membership revoked");

  await expect(page.getByText("Tu acceso al panel en vivo fue revocado", { exact: false })).toBeVisible();
  await page.waitForTimeout(1500);
  expect(socket.sockets).toHaveLength(1);
});

test("a 4408 close means the staff session was revoked, not a timeout", async ({ page }) => {
  await mockApi(page);
  const socket = await mockSocket(page, initialSnapshot);
  await enterPanel(page);
  await waitForLiveSnapshot(page, socket);
  socket.close(4408, "Session revoked");

  await expect(
    page.getByText("Tu acceso al panel en vivo fue revocado", { exact: false }),
  ).toBeVisible();
  await page.waitForTimeout(1500);
  expect(socket.sockets).toHaveLength(1);
});

test("a pause command posts its motive with one Idempotency-Key reused on retry", async ({
  page,
}) => {
  const api = await mockApi(page, {
    commands: (index) =>
      index === 1
        ? { status: 503, body: { code: "unavailable", message: "Hub unavailable" } }
        : {
            status: 200,
            body: {
              command_id: "d0000000-0000-4000-8000-000000000001",
              kind: "pause",
              status: "applied",
              result: {},
            },
          },
  });
  const socket = await mockSocket(page, initialSnapshot);
  await enterPanel(page);
  await waitForLiveSnapshot(page, socket);

  await page.getByRole("button", { name: "Ver línea de tiempo de Ana López" }).click();
  await expect(page.getByRole("dialog", { name: /Línea de tiempo/ })).toBeVisible();
  await expect(page.getByText("Revisá la pregunta 3 antes de entregar.")).toBeVisible();

  await page
    .getByRole("combobox", { name: "Tipo de comando", exact: true })
    .selectOption("pause");
  await page
    .getByRole("textbox", { name: "Motivo", exact: true })
    .fill("Interrupción de red confirmada por el docente");
  await page.getByRole("button", { name: "Registrar comando" }).click();

  await expect(page.getByText("El servidor no está disponible", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: "Reintentar envío" }).click();

  await expect(page.getByText("Comando aplicado: Pausar", { exact: false })).toBeVisible();

  const commands = api.commands();
  expect(commands).toHaveLength(2);
  expect(commands[0].body).toEqual({
    kind: "pause",
    motive: "Interrupción de red confirmada por el docente",
    payload: {},
  });
  expect(commands[1].body).toEqual(commands[0].body);
  expect(commands[0].idempotencyKey).toMatch(/[!-~]{8,128}/);
  expect(commands[1].idempotencyKey).toBe(commands[0].idempotencyKey);
});

test("the message command uses the server's 500-character body limit", async ({ page }) => {
  await mockApi(page);
  const socket = await mockSocket(page, initialSnapshot);
  await enterPanel(page);
  await waitForLiveSnapshot(page, socket);

  await page.getByRole("button", { name: "Ver línea de tiempo de Ana López" }).click();
  const dialog = page.getByRole("dialog", { name: /Línea de tiempo/ });
  await dialog
    .getByRole("combobox", { name: "Tipo de comando", exact: true })
    .selectOption("message");

  const body = dialog.getByRole("textbox", { name: "Mensaje para el estudiante" });
  await expect(body).toBeVisible();
  await expect(body).toHaveAttribute("maxlength", "500");
  await expect(dialog.getByText("0 de 500 caracteres", { exact: false })).toBeVisible();
});

test("the drawer offers an incident resolution with a note", async ({ page }) => {
  const api = await mockApi(page);
  const socket = await mockSocket(page, initialSnapshot);
  await enterPanel(page);
  await waitForLiveSnapshot(page, socket);

  await page.getByRole("button", { name: "Ver línea de tiempo de Ana López" }).click();
  const dialog = page.getByRole("dialog", { name: /Línea de tiempo/ });
  await expect(dialog.getByText("Pestaña oculta · informativa")).toBeVisible();

  await dialog.getByLabel("Nota de resolución").fill("Se confirmó un cambio de pestaña");
  await dialog.getByRole("button", { name: "Resolver incidencia" }).click();

  await expect.poll(() => api.calls.filter((call) => call.path.includes("/incidents/")).length).toBe(1);
  const resolution = api.calls.find((call) => call.path.includes("/incidents/"));
  expect(resolution?.body).toEqual({ note: "Se confirmó un cambio de pestaña" });
});
