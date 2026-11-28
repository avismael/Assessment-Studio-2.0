/**
 * F2 teacher workspace UI-contract test.
 *
 * Intercepts the API with page.route to prove the workspace talks to the
 * documented endpoints and handles their envelopes. It is NOT proof of the real
 * backend, cookies, CSRF or database; the parent runs it at the integration
 * seam after wiring `/app/f2` into the authenticated staff shell.
 */
import { expect, test } from "@playwright/test";
import type { Page, Route } from "@playwright/test";

const tenant = "00000000-0000-4000-8000-000000000001";
const csrf = "f2-ui-contract-csrf-token-not-a-real-secret";
const teacherId = "70000000-0000-4000-8000-000000000001";
const subject = { id: "10000000-0000-4000-8000-000000000001", code: "MATH", name: "Matemática" };
const group = {
  id: "20000000-0000-4000-8000-000000000001",
  subject_id: subject.id,
  school_year: 2026,
  grade: "7",
  section: "A",
};
const questionId = "30000000-0000-4000-8000-000000000001";
const questionVersionId = "40000000-0000-4000-8000-000000000001";
const assessmentId = "60000000-0000-4000-8000-000000000001";
const examVersionId = "50000000-0000-4000-8000-000000000001";
const assignmentId = "80000000-0000-4000-8000-000000000001";
const attemptId = "90000000-0000-4000-8000-000000000001";
const gradedAttemptId = "90000000-0000-4000-8000-000000000002";
const answerId = "a0000000-0000-4000-8000-000000000001";
const correctionId = "b0000000-0000-4000-8000-000000000001";

const questionSummary = {
  id: questionId,
  subject_id: subject.id,
  type: "single_choice",
  stem: "¿Cuánto es 2 + 3?",
  points: "1.00",
  bloom: "remember",
  difficulty: 3,
  tags: ["sumas"],
  version: 1,
  created_at: "2026-11-01T00:00:00Z",
};

const questionDetail = {
  ...questionSummary,
  version_id: questionVersionId,
  body: {
    options: [
      { id: "o1", text: "5" },
      { id: "o2", text: "7" },
    ],
  },
  answer_key: { correct: "o1" },
};

const versionItem = {
  question_id: questionId,
  version_id: questionVersionId,
  type: "single_choice",
  stem: "¿Cuánto es 2 + 3?",
  points: "1.00",
  max_points: "2.50",
  position: 0,
};

const draftVersion = {
  id: examVersionId,
  assessment_id: assessmentId,
  assessment_name: "Prueba de sumas",
  version: 1,
  status: "draft",
  blueprint: { instructions: "Resolvé sin calculadora." },
  feedback_policy: { show_score: true, show_keys: false },
  published_at: null,
  created_at: "2026-11-02T00:00:00Z",
  items: [versionItem],
};

const publishedVersion = {
  ...draftVersion,
  status: "published",
  published_at: "2026-11-03T00:00:00Z",
};

const assignment = {
  id: assignmentId,
  group_id: group.id,
  exam_version_id: examVersionId,
  version: 1,
  code: "ABC12345",
  starts_at: "2026-12-01T14:00:00Z",
  ends_at: "2026-12-01T16:00:00Z",
  duration_seconds: 3600,
  max_attempts: 1,
  policy: { order: "fixed", feedback: "score" },
  created_at: "2026-11-04T00:00:00Z",
};

const panelRows = [
  {
    student_id: "c0000000-0000-4000-8000-000000000001",
    external_id: "00123",
    first_name: "Ana",
    last_name: "López",
    attempt_id: null,
    status: "absent",
    started_at: null,
    submitted_at: null,
    last_seen_at: null,
    earned_points: null,
    max_points: null,
    score: null,
  },
  {
    student_id: "c0000000-0000-4000-8000-000000000002",
    external_id: "00124",
    first_name: "Bruno",
    last_name: "Mejía",
    attempt_id: attemptId,
    status: "under_review",
    started_at: "2026-12-01T14:01:00Z",
    submitted_at: "2026-12-01T14:40:00Z",
    last_seen_at: "2026-12-01T14:40:00Z",
    earned_points: null,
    max_points: null,
    score: null,
  },
  {
    student_id: "c0000000-0000-4000-8000-000000000003",
    external_id: "00125",
    first_name: "Carla",
    last_name: "Rivera",
    attempt_id: gradedAttemptId,
    status: "graded",
    started_at: "2026-12-01T14:02:00Z",
    submitted_at: "2026-12-01T14:35:00Z",
    last_seen_at: "2026-12-01T14:35:00Z",
    earned_points: "0.00",
    max_points: "10.00",
    score: "0.0",
  },
];

const reviewItem = {
  item_id: "d0000000-0000-4000-8000-000000000001",
  answer_id: answerId,
  type: "single_choice",
  stem: "¿Cuánto es 2 + 3?",
  max_points: "2.50",
  response: { option_id: "o2" },
  latest: null as null | {
    source: string;
    status: string;
    points: string | null;
    rationale: string | null;
    created_at: string;
  },
};

const auditEvent = {
  id: "e0000000-0000-4000-8000-000000000001",
  actor_user_id: teacherId,
  action: "answer.grade",
  target_type: "answer",
  target_id: answerId,
  result: "success",
  correlation_id: "f0000000-0000-4000-8000-000000000001",
  metadata: { status: "confirmed", source: "manual" },
  created_at: "2026-11-05T12:00:00Z",
};

interface Call {
  method: string;
  path: string;
  body: unknown;
}

interface MockOptions {
  roles?: string[];
  reviewStatus?: string;
  published?: boolean;
  seededAssignments?: boolean;
}

function json(body: unknown, status = 200) {
  return {
    status,
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  };
}

async function bodyOf(route: Route): Promise<unknown> {
  const raw = route.request().postData();
  if (!raw) return null;
  try {
    return JSON.parse(raw) as unknown;
  } catch {
    return raw;
  }
}

async function mockApi(page: Page, options: MockOptions = {}) {
  const roles = options.roles ?? ["teacher"];
  const session = { user_id: teacherId, tenant_id: tenant, roles, csrf_token: csrf };
  const calls: Call[] = [];
  const createdAssignments: Array<Record<string, unknown>> = options.seededAssignments
    ? [{ ...assignment }]
    : [];
  let published = options.published ?? true;
  let latestReview = reviewItem.latest;
  let auditRequested = false;

  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const method = request.method();
    const path = url.pathname;
    const body = method === "GET" ? null : await bodyOf(route);
    calls.push({ method, path, body });

    const prefix = `/api/v1/tenants/${tenant}`;

    if (path === "/api/v1/auth/login" && method === "POST") {
      return route.fulfill(json(session));
    }
    if (path === "/api/v1/auth/me" && method === "GET") {
      return route.fulfill(json(session));
    }
    if (path === `${prefix}/subjects`) return route.fulfill(json([subject]));
    if (path === `${prefix}/groups`) return route.fulfill(json([group]));

    if (path === `${prefix}/questions` && method === "GET") {
      return route.fulfill(json([questionSummary]));
    }
    if (path === `${prefix}/questions` && method === "POST") {
      return route.fulfill(json({ ...questionDetail, ...(body as object) }, 201));
    }
    if (path === `${prefix}/questions/${questionId}` && method === "GET") {
      return route.fulfill(json(questionDetail));
    }
    if (path === `${prefix}/questions/${questionId}/versions/1` && method === "GET") {
      return route.fulfill(json(questionDetail));
    }
    if (path === `${prefix}/questions/${questionId}/versions` && method === "POST") {
      return route.fulfill(json({ ...questionDetail, ...(body as object), version: 2 }, 201));
    }

    if (path === `${prefix}/assessments` && method === "GET") {
      return route.fulfill(
        json([
          {
            id: assessmentId,
            subject_id: subject.id,
            name: "Prueba de sumas",
            created_at: "2026-11-02T00:00:00Z",
            latest_version: 1,
            latest_status: published ? "published" : "draft",
          },
        ]),
      );
    }
    if (path === `${prefix}/assessments` && method === "POST") {
      return route.fulfill(
        json({
          id: assessmentId,
          subject_id: subject.id,
          name: "Prueba de sumas",
          created_at: "2026-11-02T00:00:00Z",
        }, 201),
      );
    }
    if (path === `${prefix}/assessments/${assessmentId}/versions/1` && method === "GET") {
      return route.fulfill(json(published ? publishedVersion : draftVersion));
    }
    if (path === `${prefix}/assessments/${assessmentId}/versions` && method === "POST") {
      return route.fulfill(json({ ...draftVersion, version: 2 }, 201));
    }
    if (
      path === `${prefix}/assessments/${assessmentId}/versions/1/publish` &&
      method === "POST"
    ) {
      published = true;
      return route.fulfill(json(publishedVersion));
    }

    if (path === `${prefix}/assignments` && method === "GET") {
      return route.fulfill(json(createdAssignments));
    }
    if (path === `${prefix}/assignments` && method === "POST") {
      const created = { ...assignment, ...(body as object), id: assignmentId };
      createdAssignments.push(created);
      return route.fulfill(json(created, 201));
    }
    if (path === `${prefix}/assignments/${assignmentId}/pins` && method === "POST") {
      return route.fulfill(
        json([
          {
            student_id: "c0000000-0000-4000-8000-000000000001",
            external_id: "00123",
            first_name: "Ana",
            last_name: "López",
            pin: "Ab3xY9kLmN2p",
          },
          {
            student_id: "c0000000-0000-4000-8000-000000000002",
            external_id: "00124",
            first_name: "Bruno",
            last_name: "Mejía",
            pin: "Qr7tV2wZx4Cd",
          },
        ]),
      );
    }
    if (path === `${prefix}/assignments/${assignmentId}/attempts` && method === "GET") {
      return route.fulfill(json(panelRows));
    }
    if (path === `${prefix}/attempts/${attemptId}/review` && method === "GET") {
      return route.fulfill(
        json({
          attempt_id: attemptId,
          status: options.reviewStatus ?? "submitted",
          items: [{ ...reviewItem, latest: latestReview }],
        }),
      );
    }
    if (path === `${prefix}/attempts/${gradedAttemptId}/review` && method === "GET") {
      return route.fulfill(
        json({
          attempt_id: gradedAttemptId,
          status: "graded",
          items: [
            {
              ...reviewItem,
              answer_id: "a0000000-0000-4000-8000-000000000002",
              latest: {
                source: "objective",
                status: "confirmed",
                points: "0.00",
                rationale: null,
                created_at: "2026-12-01T14:50:00Z",
              },
            },
          ],
        }),
      );
    }
    if (path === `${prefix}/attempts/${attemptId}/grade` && method === "POST") {
      return route.fulfill(
        json({
          attempt_id: attemptId,
          status: "graded",
          earned_points: "2.50",
          max_points: "2.50",
          score: "10.0",
          graded_at: "2026-12-01T15:00:00Z",
        }),
      );
    }
    if (path === `${prefix}/answers/${answerId}/grade` && method === "POST") {
      const input = body as { status: string; points: string | null; rationale: string };
      const revision = {
        id: correctionId,
        answer_id: answerId,
        source: "manual",
        status: input.status,
        points: input.points,
        rationale: input.rationale,
        reviewer_id: teacherId,
        created_at: "2026-12-01T15:10:00Z",
      };
      latestReview = {
        source: revision.source,
        status: revision.status,
        points: revision.points,
        rationale: revision.rationale,
        created_at: revision.created_at,
      };
      return route.fulfill(
        json({
          revision,
          attempt: {
            attempt_id: attemptId,
            status: input.status === "pending" ? "under_review" : "graded",
            earned_points: input.points,
            max_points: "2.50",
            score: input.status === "confirmed" ? "10.0" : null,
            graded_at: input.status === "confirmed" ? "2026-12-01T15:10:00Z" : null,
          },
        }),
      );
    }
    if (path === `${prefix}/groups/${group.id}/grades` && method === "GET") {
      return route.fulfill({
        status: 200,
        headers: {
          "content-type": "text/csv; charset=utf-8",
          "content-disposition": `attachment; filename="grades-${group.id}.csv"`,
        },
        body: "external_id,first,last,status,earned,max,score\r\n00123,Ana,López,absent,,,\r\n",
      });
    }
    if (path === `${prefix}/audit` && method === "GET") {
      auditRequested = true;
      return route.fulfill(json([auditEvent]));
    }

    return route.fulfill(
      json({ code: "not_mocked", message: `Unmocked ${method} ${path}` }, 500),
    );
  });

  return {
    calls,
    get published() {
      return published;
    },
    get auditRequested() {
      return auditRequested;
    },
    posted(segment: string): Call[] {
      return calls.filter((call) => call.method === "POST" && call.path.endsWith(segment));
    },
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

async function enterWorkspace(page: Page) {
  // The parent wires `/app/f2` inside the authenticated staff shell. Sign in at
  // `/app` first so the session cookie exists, then open the workspace route.
  await page.goto("/app");
  await signInIfNeeded(page);
  await page.goto("/app/f2");
  await signInIfNeeded(page);

  const heading = page.getByRole("heading", { level: 1, name: "Espacio docente" });
  if (!(await heading.isVisible().catch(() => false))) {
    const link = page.getByRole("link", { name: /F2|Espacio docente/i });
    if (await link.count()) await link.first().click();
  }
  await expect(heading).toBeVisible();
}

test("question creation posts a per-type key and shows it only to the owner", async ({ page }) => {
  const api = await mockApi(page);
  await enterWorkspace(page);

  await expect(page.getByRole("tab", { name: "Banco de preguntas" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  const questionRow = page
    .getByRole("listitem")
    .filter({ hasText: "¿Cuánto es 2 + 3?" });
  await expect(questionRow).toContainText("Selección simple");
  await expect(questionRow).toContainText("1.00");

  await page.getByLabel("Enunciado").fill("¿Cuál es el resultado de 5 + 2?");
  await page.getByLabel("Opciones: texto del elemento 1").fill("7");
  await page.getByLabel("Opciones: texto del elemento 2").fill("9");
  await page.getByLabel("Etiquetas").fill("sumas, repaso");
  await page.getByRole("radio", { name: /o1/ }).check();
  await page.getByRole("button", { name: "Crear pregunta" }).click();

  const posts = api.posted(`/tenants/${tenant}/questions`);
  expect(posts).toHaveLength(1);
  expect(posts[0].body).toMatchObject({
    subject_id: subject.id,
    type: "single_choice",
    stem: "¿Cuál es el resultado de 5 + 2?",
    points: "1.00",
    bloom: "remember",
    difficulty: 3,
    tags: ["sumas", "repaso"],
    body: {
      options: [
        { id: "o1", text: "7" },
        { id: "o2", text: "9" },
      ],
    },
    answer_key: { correct: "o1" },
  });

  await expect(page.getByRole("status")).toContainText("Pregunta creada con la versión 1");
  await expect(page.getByRole("heading", { name: "Clave de respuestas" })).toBeVisible();
  await expect(page.getByText("Opción correcta: o1")).toBeVisible();

  const storage = await page.evaluate(() => ({
    local: Object.entries(localStorage).map(([key, value]) => `${key}=${value}`),
    session: Object.entries(sessionStorage).map(([key, value]) => `${key}=${value}`),
  }));
  expect(storage.local.join("\n")).not.toContain(csrf);
  expect(storage.session.join("\n")).not.toContain(csrf);
  expect(storage.local.join("\n")).not.toContain('"correct"');

  await page.getByRole("tab", { name: "Banco de preguntas" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Evaluaciones" })).toBeFocused();
});

test("publishing needs explicit confirmation and the preview never shows keys", async ({ page }) => {
  const api = await mockApi(page, { published: false });
  await enterWorkspace(page);

  await page.getByRole("tab", { name: "Evaluaciones" }).click();
  await page.getByRole("button", { name: "Abrir" }).click();

  await expect(page.getByRole("heading", { name: "Vista previa sin claves" })).toBeVisible();
  await expect(page.getByText("Resolvé sin calculadora.")).toBeVisible();
  await expect(page.getByText("¿Cuánto es 2 + 3?").first()).toBeVisible();
  await expect(page.getByText('"correct"')).toHaveCount(0);

  const publish = page.getByRole("button", { name: "Publicar versión 1" });
  await expect(publish).toBeDisabled();
  await page
    .getByLabel("Entiendo que publicar la versión 1 es irreversible.")
    .check();
  await expect(publish).toBeEnabled();
  await publish.click();

  await expect(page.getByRole("status")).toContainText("Versión 1 publicada");
  expect(api.posted("/publish")).toHaveLength(1);
  await expect(page.getByText("La versión 1 está publicada.")).toBeVisible();
});

test("assignment creation and the one-time PIN table stay in memory", async ({ page }) => {
  const api = await mockApi(page);
  await enterWorkspace(page);
  await page.getByRole("tab", { name: "Asignaciones" }).click();

  await page.getByLabel("Inicio de la ventana").fill("2026-12-01T08:00");
  await page.getByLabel("Cierre de la ventana").fill("2026-12-01T10:00");
  await page.getByLabel("Duración (minutos)").fill("60");
  await page.getByRole("button", { name: "Crear asignación" }).click();

  const posts = api.posted(`/tenants/${tenant}/assignments`);
  expect(posts).toHaveLength(1);
  const submitted = posts[0].body as {
    group_id: string;
    exam_version_id: string;
    starts_at: string;
    ends_at: string;
    duration_seconds: number;
    max_attempts: number;
    policy: { order: string; feedback: string };
  };
  expect(submitted).toMatchObject({
    group_id: group.id,
    exam_version_id: examVersionId,
    duration_seconds: 3600,
    max_attempts: 1,
    policy: { order: "fixed", feedback: "score" },
  });
  expect(new Date(submitted.starts_at).getTime()).toBeLessThan(
    new Date(submitted.ends_at).getTime(),
  );

  await expect(page.getByRole("status")).toContainText("Código para estudiantes: ABC12345");

  const pinButton = page.getByRole("button", { name: "PIN de la nómina" });
  await pinButton.click();
  const generate = page.getByRole("button", { name: "Generar PIN" });
  const box = await generate.boundingBox();
  expect(box?.height ?? 0).toBeGreaterThanOrEqual(44);
  await expect(generate).toBeDisabled();
  await page.getByLabel("Entiendo que los PIN anteriores dejarán de funcionar.").check();
  await generate.click();

  await expect(page.getByText("Ab3xY9kLmN2p")).toBeVisible();
  await expect(page.getByText(/Esta tabla no se vuelve a mostrar/)).toBeVisible();
  expect(api.posted(`/assignments/${assignmentId}/pins`)).toHaveLength(1);

  const print = page.getByRole("button", { name: "Imprimir PIN" });
  await print.focus();
  await expect(print).toBeFocused();

  const storage = await page.evaluate(() => ({
    local: Object.entries(localStorage).map(([key, value]) => `${key}=${value}`),
    session: Object.entries(sessionStorage).map(([key, value]) => `${key}=${value}`),
  }));
  expect(storage.local.join("\n")).not.toContain("Ab3xY9kLmN2p");
  expect(storage.session.join("\n")).not.toContain("Ab3xY9kLmN2p");
});

test("the panel separates absent, pending and zero", async ({ page }) => {
  await mockApi(page, { seededAssignments: true });
  await enterWorkspace(page);
  await page.getByRole("tab", { name: "Panel de estado" }).click();

  await expect(page.getByText("No inició el intento")).toBeVisible();
  await expect(page.getByText("Hay respuestas pendientes de confirmación")).toBeVisible();
  await expect(page.getByText("Sin intento")).toBeVisible();
  await expect(page.getByText("Sin nota todavía")).toBeVisible();
  await expect(page.getByText("0.00 / 10.00")).toBeVisible();
  await expect(page.getByText("0.00 / 10.00")).toHaveCount(1);
  await expect(page.getByText(/no es una señal de fraude/)).toBeVisible();

  await page.getByRole("button", { name: "Ver revisión de Carla Rivera" }).click();
  await expect(page.getByRole("tab", { name: "Revisión" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(page.getByRole("heading", { name: /Intento/ })).toBeVisible();
  await expect(page.getByText("Calificación vigente")).toBeVisible();
  await expect(page.getByText("0.00 puntos")).toBeVisible();
});

test("manual pending then confirmed revision keeps the previous revision", async ({ page }) => {
  const api = await mockApi(page, { seededAssignments: true });
  await enterWorkspace(page);
  await page.getByRole("tab", { name: "Revisión" }).click();

  await page.getByLabel("Estudiante con intento").selectOption(attemptId);
  await expect(page.getByRole("heading", { name: "Ítem 1" })).toBeVisible();
  await expect(page.getByText("Sin calificación registrada.")).toBeVisible();

  await page.getByRole("radio", { name: "Pendiente (sin puntos)" }).check();
  await page
    .getByLabel("Motivo de la revisión del ítem 1")
    .fill("Falta evidencia para confirmar la respuesta.");
  await page.getByRole("button", { name: "Registrar revisión" }).click();

  const pendingPost = api.posted(`/answers/${answerId}/grade`).at(-1);
  expect(pendingPost?.body).toMatchObject({
    status: "pending",
    points: null,
    rationale: "Falta evidencia para confirmar la respuesta.",
  });
  await expect(page.getByText("Revisión pendiente registrada sin puntos.")).toBeVisible();

  await page.getByRole("radio", { name: "Confirmada (con puntos)" }).check();
  await page.getByLabel("Puntos confirmados del ítem 1").fill("2,50");
  await page.getByLabel("Motivo de la revisión del ítem 1").fill("Se confirmó contra la clave objetiva.");
  await page.getByRole("button", { name: "Registrar revisión" }).click();

  const confirmedPost = api.posted(`/answers/${answerId}/grade`).at(-1);
  expect(confirmedPost?.body).toMatchObject({
    status: "confirmed",
    points: "2.50",
    rationale: "Se confirmó contra la clave objetiva.",
  });
  await expect(page.getByText(/Revisión confirmada con 2.50 puntos/)).toBeVisible();
  const previousRevision = page
    .locator(".alert")
    .filter({ hasText: "Revisión anterior (solo lectura)" });
  await expect(previousRevision).toBeVisible();
  await expect(previousRevision).toContainText("pending · manual · sin puntos");
});

test("audit shows an explanatory state and no request for teachers", async ({ page }) => {
  const api = await mockApi(page, { roles: ["teacher"] });
  await enterWorkspace(page);
  await page.getByRole("tab", { name: "Auditoría" }).click();

  await expect(
    page.getByText("La auditoría está reservada a administración y dirección."),
  ).toBeVisible();
  await expect(page.getByText(/no realiza ninguna consulta/)).toBeVisible();
  expect(api.auditRequested).toBe(false);
});

test("audit renders read-only events for administration", async ({ page }) => {
  const api = await mockApi(page, { roles: ["admin"] });
  await enterWorkspace(page);
  await page.getByRole("tab", { name: "Auditoría" }).click();

  await expect(page.getByRole("row").filter({ hasText: "Revisión de respuesta" })).toBeVisible();
  await expect(page.getByRole("row").filter({ hasText: "answer.grade" })).toBeVisible();
  expect(api.auditRequested).toBe(true);
  await expect(page.getByRole("button", { name: /Editar|Borrar|Eliminar/ })).toHaveCount(0);

  await page.getByRole("tab", { name: "Banco de preguntas" }).click();
  await page.getByRole("button", { name: /Inspeccionar pregunta/ }).click();
  await expect(page.getByText("Tu rol no recibe claves de respuestas.")).toBeVisible();
  await expect(page.getByText("Opción correcta: o1")).toHaveCount(0);
});
