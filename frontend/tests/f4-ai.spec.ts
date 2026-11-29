/**
 * F4 AI workspace UI-contract test.
 *
 * Intercepts the API with page.route and serves the real backend shapes from
 * `backend/app/ai/api.py` and `backend/app/library/api.py`: the inline job
 * create returns a terminal status without `error_code`/`result` (so the client
 * must read the detail), candidate payloads carry only the eight content keys
 * and `subject_id` travels top-level on accept, library items are flat with
 * `status`, and import returns the created question version.
 *
 * It is NOT proof of the real provider, quotas, database, authorization or
 * cookies; the parent runs it at the integration seam with `/app/f4` mounted.
 */
import { expect, test } from "@playwright/test";
import type { Page, Route } from "@playwright/test";

const tenant = "00000000-0000-4000-8000-000000000001";
const csrf = "f4-ui-contract-csrf-token-not-a-real-secret";
const userId = "70000000-0000-4000-8000-000000000001";
const otherUserId = "70000000-0000-4000-8000-000000000099";
const subject = { id: "10000000-0000-4000-8000-000000000001", code: "MATH", name: "Matemática" };
const jobId = "80000000-0000-4000-8000-000000000001";
const candidateOneId = "90000000-0000-4000-8000-000000000001";
const candidateTwoId = "90000000-0000-4000-8000-000000000002";
const createdQuestionId = "b0000000-0000-4000-8000-000000000001";
const createdVersionId = "c0000000-0000-4000-8000-000000000001";
const draftId = "a1000000-0000-4000-8000-000000000001";
const inReviewId = "a2000000-0000-4000-8000-000000000002";
const approvedId = "a3000000-0000-4000-8000-000000000003";
const createdDraftId = "a4000000-0000-4000-8000-0000000000ff";

function short(id: string): string {
  return id.slice(0, 8);
}

/** Exactly the eight `CANDIDATE_KEYS`; never `subject_id`. */
const candidateOnePayload = {
  type: "single_choice",
  stem: "¿Cuál es la capital de El Salvador?",
  body: {
    options: [
      { id: "o1", text: "San Salvador" },
      { id: "o2", text: "Santa Ana" },
    ],
  },
  answer_key: { correct: "o1" },
  points: "1.00",
  bloom: "remember",
  difficulty: 3,
  tags: [] as string[],
};

const candidateTwoPayload = {
  type: "true_false",
  stem: "El agua hierve a 100 °C al nivel del mar.",
  body: {},
  answer_key: { correct: true },
  points: "1.00",
  bloom: "understand",
  difficulty: 2,
  tags: [] as string[],
};

const generateRequest = {
  topic: "Fracciones equivalentes",
  instructions: "Usá ejemplos cotidianos.",
  objective: "Comprender fracciones equivalentes",
  indicator: "Identifica fracciones equivalentes en contextos cotidianos.",
  subject_id: subject.id,
  subject: subject.name,
  bloom: "apply",
  difficulty: 2,
  count: 2,
  types: ["single_choice", "true_false"],
  language: "es-SV",
  points: "1.00",
};

const gradingRequest = {
  stem: "Explicá por qué el cielo es azul.",
  criteria: [{ criterion_id: "c1", description: "Claridad", max_points: "2.00" }],
  answer: "La luz se dispersa en la atmósfera.",
};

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

function recordOf(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function hasControlCharacter(value: unknown): boolean {
  if (typeof value !== "string") return false;
  for (const character of value) {
    const code = character.codePointAt(0) ?? 0;
    if (code <= 0x1f || code === 0x7f) return true;
  }
  return false;
}

type Outcome = "succeeded" | "provider_disabled" | "timeout" | "invalid_suggestion";

interface LibrarySeed {
  status: "draft" | "in_review" | "approved" | "rejected";
  stem: string;
  source: string | null;
  license: string;
  tags: string[];
  created_by?: string;
  answer_key?: Record<string, unknown>;
}

interface MockLibraryItem {
  id: string;
  subject_id: string;
  type: string;
  stem: string;
  body: Record<string, unknown>;
  answer_key: Record<string, unknown>;
  points: string;
  bloom: string;
  difficulty: number;
  tags: string[];
  license: string;
  alt_text: string | null;
  source: string | null;
  status: string;
  created_by: string;
  reviewed_by: string | null;
  reviewed_at: string | null;
  review_note: string | null;
  created_at: string;
  updated_at: string;
}

function libraryItem(id: string, seed: LibrarySeed): MockLibraryItem {
  return {
    id,
    subject_id: subject.id,
    type: "true_false",
    stem: seed.stem,
    body: {},
    answer_key: seed.answer_key ?? { correct: true },
    points: "1.00",
    bloom: "understand",
    difficulty: 2,
    tags: seed.tags,
    license: seed.license,
    alt_text: null,
    source: seed.source,
    status: seed.status,
    created_by: seed.created_by ?? userId,
    reviewed_by: seed.status === "approved" || seed.status === "rejected" ? otherUserId : null,
    reviewed_at:
      seed.status === "approved" || seed.status === "rejected"
        ? "2026-11-27T12:00:00Z"
        : null,
    review_note: null,
    created_at: "2026-11-27T10:00:00Z",
    updated_at: "2026-11-27T10:00:00Z",
  };
}

const defaultLibrary = (): MockLibraryItem[] => [
  libraryItem(draftId, {
    status: "draft",
    stem: "¿Es 3/4 una fracción propia?",
    source: "Producción interna",
    license: "Uso institucional",
    tags: ["fracciones"],
  }),
  libraryItem(inReviewId, {
    status: "in_review",
    stem: "Júpiter es el planeta más grande del sistema solar.",
    source: "Banco institucional",
    license: "CC BY 4.0",
    tags: ["ciencias"],
  }),
  libraryItem(approvedId, {
    status: "approved",
    stem: "La evaporación forma parte del ciclo del agua.",
    source: "Banco institucional",
    license: "CC BY 4.0",
    tags: ["ciencias", "agua"],
    created_by: otherUserId,
  }),
];

function rubricResult() {
  return {
    criteria: [
      {
        criterion_id: "c1",
        points: "3.00",
        justification: "Menciona la idea central con precisión.",
        uncertainty: "medium",
      },
      {
        criterion_id: "c2",
        points: "2.00",
        justification: "Usa una evidencia del texto.",
        uncertainty: "low",
      },
    ],
    total_points: "5.00",
    total_max: "10.00",
  };
}

function withoutAnswerKey(item: MockLibraryItem): Record<string, unknown> {
  const copy: Record<string, unknown> = { ...item };
  delete copy.answer_key;
  return copy;
}

interface MockOptions {
  roles?: string[];
  outcome?: Outcome;
  library?: MockLibraryItem[];
}

async function mockApi(page: Page, options: MockOptions = {}) {
  const roles = options.roles ?? ["teacher"];
  const isCurator = roles.includes("curator");
  const outcome: Outcome = options.outcome ?? "succeeded";
  const session = { user_id: userId, tenant_id: tenant, roles, csrf_token: csrf };
  const calls: ApiCall[] = [];
  const library = options.library ?? defaultLibrary();

  let createdKind = "generate_items";
  let created = false;
  let lastRequest: Record<string, unknown> | null = null;
  let candidateOneStatus = "proposed";
  let candidateOneCurrent = candidateOnePayload;
  let candidateOneEdited = false;
  let candidateOneDecision: Record<string, unknown> = {};
  let candidateTwoStatus = "proposed";
  let candidateTwoDecision: Record<string, unknown> = {};

  function jobDetail() {
    const succeeded = outcome === "succeeded";
    return {
      id: jobId,
      kind: createdKind,
      status: succeeded ? "succeeded" : "failed",
      error_code: succeeded ? null : outcome,
      attempts: 1,
      latency_ms: 840,
      result: succeeded
        ? createdKind === "suggest_grade"
          ? rubricResult()
          : { candidate_count: Number(lastRequest?.count ?? 2) }
        : null,
      created_at: "2026-11-28T10:00:00Z",
      started_at: "2026-11-28T10:00:00Z",
      finished_at: "2026-11-28T10:00:01Z",
      request: lastRequest,
    };
  }

  /** The real 202 body: id, kind, status, created_at; never error_code/result. */
  function createdJobView() {
    return {
      id: jobId,
      kind: createdKind,
      status: outcome === "succeeded" ? "succeeded" : "failed",
      created_at: "2026-11-28T10:00:00Z",
    };
  }

  function candidateOneView(): Record<string, unknown> {
    return {
      id: candidateOneId,
      position: 1,
      status: candidateOneStatus,
      edited: candidateOneEdited,
      payload: candidateOneCurrent,
      rationale: null,
      decided_by: null,
      decided_at: null,
      question_id: null,
      question_version_id: null,
      ...candidateOneDecision,
    };
  }

  function candidateTwoView(): Record<string, unknown> {
    return {
      id: candidateTwoId,
      position: 2,
      status: candidateTwoStatus,
      edited: false,
      payload: candidateTwoPayload,
      rationale: null,
      decided_by: null,
      decided_at: null,
      question_id: null,
      question_version_id: null,
      ...candidateTwoDecision,
    };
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
    });

    if (path === "/api/v1/auth/login" && method === "POST") return route.fulfill(json(session));
    if (path === "/api/v1/auth/me" && method === "GET") return route.fulfill(json(session));
    if (path === `${prefix}/subjects` && method === "GET") return route.fulfill(json([subject]));

    if (path === `${prefix}/ai/jobs` && method === "POST") {
      const jobRequest = recordOf(body?.request);
      const tooLong = (value: unknown) => typeof value === "string" && value.length > 300;
      if (
        tooLong(jobRequest.objective) ||
        tooLong(jobRequest.indicator) ||
        hasControlCharacter(jobRequest.objective) ||
        hasControlCharacter(jobRequest.indicator)
      ) {
        return route.fulfill(json({ code: "invalid_request", message: "text too long" }, 422));
      }
      createdKind = typeof body?.kind === "string" ? body.kind : "generate_items";
      lastRequest = jobRequest;
      created = true;
      return route.fulfill(json(createdJobView(), 202));
    }
    if (path === `${prefix}/ai/jobs` && method === "GET") {
      return route.fulfill(json(created ? [jobDetail()] : []));
    }
    if (path === `${prefix}/ai/jobs/${jobId}` && method === "GET") {
      return route.fulfill(json(jobDetail()));
    }
    if (path === `${prefix}/ai/jobs/${jobId}/candidates` && method === "GET") {
      return route.fulfill(
        json(outcome === "succeeded" ? [candidateOneView(), candidateTwoView()] : []),
      );
    }
    if (path === `${prefix}/ai/jobs/${jobId}/cancel` && method === "POST") {
      return route.fulfill(json({ ...jobDetail(), status: "cancelled" }));
    }
    if (path === `${prefix}/ai/candidates/${candidateOneId}` && method === "PATCH") {
      candidateOneCurrent = recordOf(body?.payload) as typeof candidateOnePayload;
      candidateOneEdited = true;
      return route.fulfill(json(candidateOneView()));
    }
    if (path === `${prefix}/ai/candidates/${candidateOneId}/accept` && method === "POST") {
      if (body && body.payload !== undefined) {
        candidateOneCurrent = recordOf(body.payload) as typeof candidateOnePayload;
        candidateOneEdited = true;
      }
      candidateOneStatus = "accepted";
      candidateOneDecision = {
        rationale: body?.rationale ?? null,
        decided_by: userId,
        decided_at: "2026-11-28T10:00:02Z",
        question_id: createdQuestionId,
        question_version_id: createdVersionId,
      };
      return route.fulfill(json(candidateOneView()));
    }
    if (path === `${prefix}/ai/candidates/${candidateTwoId}/reject` && method === "POST") {
      candidateTwoStatus = "rejected";
      candidateTwoDecision = {
        rationale: body?.rationale ?? null,
        decided_by: userId,
        decided_at: "2026-11-28T10:00:02Z",
      };
      return route.fulfill(json(candidateTwoView()));
    }

    if (path === `${prefix}/library` && method === "GET") {
      return route.fulfill(
        json(
          library.map((item) =>
            isCurator || item.created_by === userId ? item : withoutAnswerKey(item),
          ),
        ),
      );
    }
    if (path === `${prefix}/library` && method === "POST") {
      if (
        body &&
        ["title", "state", "status", "attribution"].some((key) => key in body)
      ) {
        return route.fulfill(json({ code: "invalid_request" }, 422));
      }
      const createdItem: MockLibraryItem = {
        id: createdDraftId,
        subject_id: String(body?.subject_id ?? subject.id),
        type: String(body?.type ?? "true_false"),
        stem: String(body?.stem ?? ""),
        body: recordOf(body?.body),
        answer_key: recordOf(body?.answer_key),
        points: String(body?.points ?? "1.00"),
        bloom: String(body?.bloom ?? "understand"),
        difficulty: Number(body?.difficulty ?? 3),
        tags: Array.isArray(body?.tags)
          ? body.tags.filter((tag): tag is string => typeof tag === "string")
          : [],
        license: String(body?.license ?? "CC BY 4.0"),
        alt_text: typeof body?.alt_text === "string" ? body.alt_text : null,
        source: typeof body?.source === "string" ? body.source : null,
        status: "draft",
        created_by: userId,
        reviewed_by: null,
        reviewed_at: null,
        review_note: null,
        created_at: "2026-11-28T10:05:00Z",
        updated_at: "2026-11-28T10:05:00Z",
      };
      library.unshift(createdItem);
      return route.fulfill(json(createdItem, 201));
    }

    const libraryMatch = new RegExp(`^${prefix}/library/([^/]+)(?:/([^/]+))?$`).exec(path);
    if (libraryMatch) {
      const itemId = libraryMatch[1];
      const action = libraryMatch[2] ?? null;
      const index = library.findIndex((item) => item.id === itemId);
      if (index < 0) return route.fulfill(json({ code: "library_item_not_found" }, 404));
      const item = library[index];

      if (action === null && method === "PATCH") {
        if (body && "subject_id" in body) {
          return route.fulfill(json({ code: "invalid_request" }, 422));
        }
        const updated: MockLibraryItem = {
          ...item,
          type: typeof body?.type === "string" ? body.type : item.type,
          stem: typeof body?.stem === "string" ? body.stem : item.stem,
          body: body?.body !== undefined ? recordOf(body.body) : item.body,
          answer_key:
            body?.answer_key !== undefined ? recordOf(body.answer_key) : item.answer_key,
          points: body?.points !== undefined ? String(body.points) : item.points,
          bloom: typeof body?.bloom === "string" ? body.bloom : item.bloom,
          difficulty:
            typeof body?.difficulty === "number" ? body.difficulty : item.difficulty,
          tags: Array.isArray(body?.tags)
            ? body.tags.filter((tag): tag is string => typeof tag === "string")
            : item.tags,
          license: typeof body?.license === "string" ? body.license : item.license,
          alt_text:
            body?.alt_text === null
              ? null
              : typeof body?.alt_text === "string"
                ? body.alt_text
                : item.alt_text,
          source:
            body?.source === null
              ? null
              : typeof body?.source === "string"
                ? body.source
                : item.source,
          updated_at: "2026-11-28T10:06:00Z",
        };
        library[index] = updated;
        return route.fulfill(json(updated));
      }
      if (action === "submit" && method === "POST") {
        const updated: MockLibraryItem = {
          ...item,
          status: "in_review",
          updated_at: "2026-11-28T10:06:00Z",
        };
        library[index] = updated;
        return route.fulfill(json(updated));
      }
      if (action === "approve" && method === "POST") {
        const updated: MockLibraryItem = {
          ...item,
          status: "approved",
          reviewed_by: userId,
          reviewed_at: "2026-11-28T10:07:00Z",
          review_note: typeof body?.note === "string" ? body.note : null,
          updated_at: "2026-11-28T10:07:00Z",
        };
        library[index] = updated;
        return route.fulfill(json(updated));
      }
      if (action === "reject" && method === "POST") {
        const updated: MockLibraryItem = {
          ...item,
          status: "rejected",
          reviewed_by: userId,
          reviewed_at: "2026-11-28T10:07:00Z",
          review_note: typeof body?.note === "string" ? body.note : null,
          updated_at: "2026-11-28T10:07:00Z",
        };
        library[index] = updated;
        return route.fulfill(json(updated));
      }
      if (action === "import-into-bank" && method === "POST") {
        return route.fulfill(
          json(
            {
              id: createdQuestionId,
              version_id: createdVersionId,
              version: 1,
              subject_id: item.subject_id,
              type: item.type,
              stem: item.stem,
              body: item.body,
              answer_key: item.answer_key,
              points: item.points,
              bloom: item.bloom,
              difficulty: item.difficulty,
              tags: item.tags.includes("biblioteca")
                ? item.tags
                : [...item.tags, "biblioteca"],
              created_at: "2026-11-28T10:08:00Z",
            },
            201,
          ),
        );
      }
    }

    return route.fulfill(json({ code: "not_mocked", message: `Unmocked ${method} ${path}` }, 500));
  });

  return {
    calls,
    /** Calls whose path matches the given suffix. */
    matched: (suffix: string) => calls.filter((call) => call.path.endsWith(suffix)),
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

async function openWorkspace(page: Page) {
  await page.goto("/app");
  await signInIfNeeded(page);
  await page.goto("/app/f4");
  await signInIfNeeded(page);
  await expect(
    page.getByRole("heading", { level: 1, name: "Asistente de IA y biblioteca" }),
  ).toBeVisible();
}

async function openTab(page: Page, name: string) {
  await page.getByRole("tab", { name }).click();
  await expect(page.getByRole("tab", { name })).toHaveAttribute("aria-selected", "true");
}

async function fillGenerationForm(page: Page) {
  await page.getByLabel("Tema o texto").fill("Fracciones equivalentes");
  await page.getByLabel("Instrucciones adicionales").fill("Usá ejemplos cotidianos.");
  await page.getByLabel("Objetivo").fill("Comprender fracciones equivalentes");
  await page
    .getByLabel("Indicador")
    .fill("Identifica fracciones equivalentes en contextos cotidianos.");
  await page.getByLabel("Nivel de Bloom").selectOption("apply");
  await page.getByLabel("Dificultad").selectOption("2");
  await page.getByLabel("Cantidad de ítems").fill("2");
  await page.getByLabel("Verdadero o falso").check();
  await page.getByRole("button", { name: "Crear trabajo de generación" }).click();
}

test("generation creates a job, reads the terminal detail and opens its candidates", async ({
  page,
}) => {
  const api = await mockApi(page, { outcome: "succeeded" });
  await openWorkspace(page);

  await fillGenerationForm(page);

  await expect(page.getByText("Trabajo completado.", { exact: false })).toBeVisible();
  await expect(page.getByText("Se generaron 2 candidatos para revisión.")).toBeVisible();

  const jobPost = api.matched("/ai/jobs").find((call) => call.method === "POST");
  expect(jobPost).toBeTruthy();
  expect(jobPost?.csrf).toBe(csrf);
  expect(jobPost?.body).toEqual({
    kind: "generate_items",
    request: generateRequest,
  });
  expect(
    api
      .matched(`/ai/jobs/${jobId}`)
      .some((call) => call.method === "GET"),
  ).toBe(true);

  const stored = await page.evaluate(() => ({
    local: JSON.stringify(localStorage),
    session: JSON.stringify(sessionStorage),
  }));
  expect(stored.local).not.toContain(csrf);
  expect(stored.session).not.toContain(csrf);

  await page.getByRole("button", { name: "Revisar candidatos" }).click();
  await expect(page.getByRole("tab", { name: "Revisar candidatos" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(page.getByRole("heading", { name: "Candidato 1" })).toBeVisible();
  await expect(page.getByText(candidateOnePayload.stem)).toBeVisible();
  await expect(page.getByText(candidateTwoPayload.stem)).toBeVisible();
  await expect(
    page.getByText("Nada se publica hasta que aceptes.", { exact: false }),
  ).toBeVisible();
});

test("generation requires a topic and omits an empty optional instruction", async ({ page }) => {
  const api = await mockApi(page, { outcome: "succeeded" });
  await openWorkspace(page);

  await page.getByRole("button", { name: "Crear trabajo de generación" }).click();
  await expect(page.getByText("Escribí un tema para generar los ítems.")).toBeVisible();
  expect(api.matched("/ai/jobs").filter((call) => call.method === "POST")).toHaveLength(0);

  await page.getByLabel("Tema o texto").fill("Fracciones equivalentes");
  await page.getByRole("button", { name: "Crear trabajo de generación" }).click();
  await expect(page.getByText("Trabajo completado.", { exact: false })).toBeVisible();

  const jobPost = api.matched("/ai/jobs").find((call) => call.method === "POST");
  const request = recordOf(jobPost?.body?.request);
  expect(request.topic).toBe("Fracciones equivalentes");
  expect(request.subject_id).toBe(subject.id);
  expect(request).not.toHaveProperty("instructions");
  expect(request).not.toHaveProperty("objective");
  expect(request).not.toHaveProperty("indicator");
});

test("an over-length objective is shown as a field error from the 422", async ({ page }) => {
  const api = await mockApi(page, { outcome: "succeeded" });
  await openWorkspace(page);

  await page.getByLabel("Tema o texto").fill("Fracciones equivalentes");
  await page.getByLabel("Objetivo").evaluate((element, value) => {
    const input = element as HTMLInputElement;
    const descriptor = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value");
    descriptor?.set?.call(input, value);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  }, "x".repeat(301));

  await page.getByRole("button", { name: "Crear trabajo de generación" }).click();

  await expect(page.getByText("El objetivo admite hasta 300 caracteres.")).toBeVisible();
  await expect(page.getByLabel("Objetivo")).toHaveAttribute("aria-invalid", "true");
  await expect(page.getByText("Trabajo completado", { exact: false })).toHaveCount(0);

  const post = api.matched("/ai/jobs").find((call) => call.method === "POST");
  expect(post).toBeTruthy();
  expect(recordOf(post?.body?.request).objective).toBe("x".repeat(301));
});

test("a disabled provider explains the manual path instead of faking a result", async ({ page }) => {
  await mockApi(page, { outcome: "provider_disabled" });
  await openWorkspace(page);

  await fillGenerationForm(page);

  const alert = page
    .getByRole("alert")
    .filter({ hasText: "El proveedor de IA está deshabilitado" });
  await expect(alert).toBeVisible();
  await expect(alert.getByText("El proveedor de IA está deshabilitado", { exact: true })).toBeVisible();
  await expect(alert.getByText("provider_disabled", { exact: true })).toBeVisible();
  await expect(alert.getByRole("link", { name: "Ir al banco de preguntas" })).toBeVisible();
  await expect(page.getByText("Se generaron", { exact: false })).toHaveCount(0);
  await expect(page.getByText("Trabajo completado", { exact: false })).toHaveCount(0);
});

test("a timeout failure is actionable and produces no candidate", async ({ page }) => {
  await mockApi(page, { outcome: "timeout" });
  await openWorkspace(page);

  await fillGenerationForm(page);

  const alert = page.getByRole("alert").filter({ hasText: "El proveedor no respondió a tiempo" });
  await expect(alert).toBeVisible();
  await expect(alert.getByText("El proveedor no respondió a tiempo", { exact: true })).toBeVisible();
  await expect(alert.getByText("no produjo contenido", { exact: false })).toBeVisible();
  await expect(alert.getByRole("link", { name: "Ir al banco de preguntas" })).toBeVisible();
  await expect(page.getByText("Se generaron", { exact: false })).toHaveCount(0);
});

test("a candidate accepts the edited content with a top-level subject and a second is rejected", async ({
  page,
}) => {
  const api = await mockApi(page, { outcome: "succeeded" });
  await openWorkspace(page);

  await fillGenerationForm(page);
  await expect(page.getByText("Se generaron 2 candidatos para revisión.")).toBeVisible();
  await page.getByRole("button", { name: "Revisar candidatos" }).click();
  await expect(page.getByRole("heading", { name: "Candidato 1" })).toBeVisible();

  await page.getByRole("button", { name: "Editar el candidato 1" }).click();
  const editedStem = "¿Cuál es la capital de El Salvador según el material del curso?";
  await page.getByLabel("Enunciado").fill(editedStem);
  await page.getByRole("button", { name: "Guardar cambios" }).click();
  await expect(
    page.getByText("Cambios guardados en el candidato 1. Todavía no se publicó nada."),
  ).toBeVisible();

  await page.getByLabel("Motivo para el candidato 1").fill("La adapto al vocabulario del curso.");
  await page.getByRole("button", { name: "Aceptar el candidato 1" }).click();
  await expect(page.getByText("Candidato 1 aceptado.", { exact: false })).toBeVisible();

  const patch = api.matched(`/ai/candidates/${candidateOneId}`).find((call) => call.method === "PATCH");
  expect(patch).toBeTruthy();
  const patchedPayload = recordOf(patch?.body?.payload);
  expect(patchedPayload.stem).toBe(editedStem);
  expect(patchedPayload.answer_key).toEqual({ correct: "o1" });
  expect(patchedPayload).not.toHaveProperty("subject_id");

  const accept = api.matched(`/ai/candidates/${candidateOneId}/accept`).find(
    (call) => call.method === "POST",
  );
  expect(accept).toBeTruthy();
  const acceptedPayload = recordOf(accept?.body?.payload);
  expect(acceptedPayload.stem).toBe(editedStem);
  expect(acceptedPayload.answer_key).toEqual({ correct: "o1" });
  expect(acceptedPayload).not.toHaveProperty("subject_id");
  expect(accept?.body?.subject_id).toBe(subject.id);
  expect(accept?.body?.rationale).toBe("La adapto al vocabulario del curso.");
  expect(accept?.csrf).toBe(csrf);

  await page.getByLabel("Motivo para el candidato 2").fill("No cubre el indicador de la unidad.");
  await page.getByRole("button", { name: "Rechazar el candidato 2" }).click();
  await expect(page.getByText("Candidato 2 rechazado.", { exact: false })).toBeVisible();

  const reject = api.matched(`/ai/candidates/${candidateTwoId}/reject`).find(
    (call) => call.method === "POST",
  );
  expect(reject?.body).toEqual({ rationale: "No cubre el indicador de la unidad." });
});

test("accepting an unchanged candidate omits the payload and keeps edited=false", async ({
  page,
}) => {
  const api = await mockApi(page, { outcome: "succeeded" });
  await openWorkspace(page);

  await fillGenerationForm(page);
  await expect(page.getByText("Se generaron 2 candidatos para revisión.")).toBeVisible();
  await page.getByRole("button", { name: "Revisar candidatos" }).click();
  await expect(page.getByRole("heading", { name: "Candidato 1" })).toBeVisible();
  await expect(page.getByText("Editado", { exact: true })).toHaveCount(0);

  await page.getByLabel("Motivo para el candidato 1").fill("Cumple el indicador sin cambios.");
  await page.getByRole("button", { name: "Aceptar el candidato 1" }).click();
  await expect(page.getByText("Candidato 1 aceptado.", { exact: false })).toBeVisible();

  const accept = api.matched(`/ai/candidates/${candidateOneId}/accept`).find(
    (call) => call.method === "POST",
  );
  expect(accept?.body).toEqual({
    rationale: "Cumple el indicador sin cambios.",
    subject_id: subject.id,
  });
  expect(accept?.body).not.toHaveProperty("payload");
});

test("an over-max rubric suggestion is rejected by the server and never approved locally", async ({
  page,
}) => {
  const api = await mockApi(page, { outcome: "invalid_suggestion" });
  await openWorkspace(page);
  await openTab(page, "Sugerir puntuación");

  await page.getByLabel("Enunciado del ítem").fill("Explicá por qué el cielo es azul.");
  await page.getByLabel("Respuesta desidentificada").fill("La luz se dispersa en la atmósfera.");
  await page.getByLabel("Descripción del criterio 1").fill("Claridad");
  await page.getByLabel("Máximo del criterio 1").fill("2.00");
  await page.getByRole("button", { name: "Solicitar sugerencia de puntuación" }).click();

  const alert = page
    .getByRole("alert")
    .filter({ hasText: "La sugerencia excedió el máximo de un criterio" });
  await expect(alert).toBeVisible();
  await expect(alert.getByText("invalid_suggestion", { exact: true })).toBeVisible();
  await expect(alert.getByText("no se registró ninguna nota", { exact: false })).toBeVisible();

  const panel = page.getByRole("tabpanel");
  await expect(panel.getByText("Aprobado", { exact: true })).toHaveCount(0);
  await expect(panel.getByRole("table")).toHaveCount(0);

  const jobPost = api.matched("/ai/jobs").find((call) => call.method === "POST");
  expect(jobPost?.body).toEqual({ kind: "suggest_grade", request: gradingRequest });
});

test("a successful rubric suggestion shows server points, justification and total", async ({
  page,
}) => {
  await mockApi(page, { outcome: "succeeded" });
  await openWorkspace(page);
  await openTab(page, "Sugerir puntuación");

  await page.getByLabel("Enunciado del ítem").fill("Explicá el ciclo del agua.");
  await page.getByLabel("Respuesta desidentificada").fill("El agua se evapora y luego condensa.");
  await page.getByLabel("Descripción del criterio 1").fill("Claridad");
  await page.getByLabel("Máximo del criterio 1").fill("5.00");
  await page.getByRole("button", { name: "Agregar criterio" }).click();
  await page.getByLabel("Descripción del criterio 2").fill("Uso de evidencia");
  await page.getByLabel("Máximo del criterio 2").fill("5.00");
  await page.getByRole("button", { name: "Solicitar sugerencia de puntuación" }).click();

  await expect(page.getByText("Sugerencia recibida.", { exact: false })).toBeVisible();
  const table = page.getByRole("table", { name: "Sugerencia de puntuación por criterio" });
  await expect(table).toBeVisible();
  await expect(table.locator("tbody").getByText("3.00")).toBeVisible();
  await expect(table.locator("tbody").getByText("2.00")).toBeVisible();
  await expect(table.getByText("Menciona la idea central con precisión.")).toBeVisible();
  await expect(table.getByText("Usa una evidencia del texto.")).toBeVisible();
  await expect(table.getByText("Media")).toBeVisible();
  await expect(table.getByText("Total calculado por el servidor")).toBeVisible();
  await expect(table.locator("tfoot").getByText("5.00")).toBeVisible();
  await expect(table.locator("tfoot").getByText("10.00")).toBeVisible();
  await expect(
    page.getByText("Esta tabla es una sugerencia con justificación verificable;", {
      exact: false,
    }),
  ).toBeVisible();
});

test("a non-curator sees library states but no approval controls", async ({ page }) => {
  await mockApi(page, { roles: ["teacher"] });
  await openWorkspace(page);
  await openTab(page, "Biblioteca curada");

  await expect(page.getByRole("heading", { name: "¿Es 3/4 una fracción propia?" })).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Júpiter es el planeta más grande del sistema solar." }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "La evaporación forma parte del ciclo del agua." }),
  ).toBeVisible();
  await expect(page.getByText("Borrador", { exact: true })).toBeVisible();
  await expect(page.getByText("En revisión", { exact: true })).toBeVisible();
  await expect(page.getByText("Aprobado", { exact: true })).toBeVisible();
  await expect(
    page.getByText("En revisión. Solo curaduría puede aprobar o rechazar.", { exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: /Aprobar/ })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Rechazar/ })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Nuevo borrador" })).toBeVisible();
  // The approved item belongs to another author, so the API omits its key.
  await expect(
    page.getByText("La clave de respuestas no se incluye en esta vista."),
  ).toBeVisible();
});

test("a curator approves with a note and imports an approved item with derived attribution", async ({
  page,
}) => {
  const api = await mockApi(page, { roles: ["teacher", "curator"] });
  await openWorkspace(page);
  await openTab(page, "Biblioteca curada");

  const reviewStem = "Júpiter es el planeta más grande del sistema solar.";
  await expect(page.getByRole("button", { name: `Aprobar «${reviewStem}»` })).toBeVisible();
  await page
    .getByLabel(`Nota de revisión para «${reviewStem}»`)
    .fill("Cumple la revisión de licencia.");
  await page.getByRole("button", { name: `Aprobar «${reviewStem}»` }).click();
  await expect(
    page.getByText(`«${reviewStem}» aprobado.`, { exact: false }),
  ).toBeVisible();

  const approve = api.matched(`/library/${inReviewId}/approve`).find((call) => call.method === "POST");
  expect(approve?.body).toEqual({ note: "Cumple la revisión de licencia." });
  expect(approve?.csrf).toBe(csrf);

  const approvedStem = "La evaporación forma parte del ciclo del agua.";
  const approvedShort = short(approvedId);
  const derived = `Banco institucional · ítem ${approvedShort}`;
  await page.getByRole("button", { name: `Importar «${approvedStem}» al banco` }).click();
  const confirmation = page.getByRole("group", {
    name: `Confirmar importación de «${approvedStem}»`,
  });
  await expect(confirmation).toBeVisible();
  await expect(confirmation.getByText(derived, { exact: true })).toBeVisible();

  await confirmation.getByRole("button", { name: "Confirmar importación" }).click();
  const status = page.getByRole("status");
  await expect(
    status.getByText("Importado al banco como versión nueva:", { exact: false }),
  ).toBeVisible();
  await expect(status.getByText(`Atribución derivada: ${derived}.`, { exact: false })).toBeVisible();
  await expect(status.getByText("Etiqueta de atribución «biblioteca» aplicada.", { exact: false })).toBeVisible();
  await expect(api.matched(`/library/${approvedId}/import-into-bank`)).toHaveLength(1);
});

test("library creates a flat draft with the real content fields", async ({ page }) => {
  const api = await mockApi(page, { roles: ["teacher"] });
  await openWorkspace(page);
  await openTab(page, "Biblioteca curada");

  await page.getByRole("button", { name: "Nuevo borrador" }).click();
  await expect(
    page.getByText("Las imágenes y su carga llegarán con la fase de almacenamiento.", {
      exact: false,
    }),
  ).toBeVisible();
  await page.getByLabel("Enunciado").fill("La fotosíntesis ocurre en las plantas.");
  await page.getByRole("textbox", { name: "Etiquetas", exact: true }).fill("biología, repaso");
  await page.getByLabel("Fuente").fill("Producción interna");
  await page.getByRole("button", { name: "Guardar borrador" }).click();

  await expect(
    page.getByText("Borrador creado: «La fotosíntesis ocurre en las plantas.»", { exact: false }),
  ).toBeVisible();

  const create = api.matched("/library").find((call) => call.method === "POST");
  expect(create?.body).toEqual({
    subject_id: subject.id,
    type: "true_false",
    stem: "La fotosíntesis ocurre en las plantas.",
    body: {},
    answer_key: { correct: true },
    points: "1.00",
    bloom: "understand",
    difficulty: 3,
    tags: ["biología", "repaso"],
    license: "CC BY 4.0",
    alt_text: null,
    source: "Producción interna",
  });
  expect(create?.body).not.toHaveProperty("title");
  expect(create?.body).not.toHaveProperty("status");
  expect(create?.body).not.toHaveProperty("state");
  expect(create?.body).not.toHaveProperty("attribution");
  await expect(
    page.getByRole("heading", { name: "La fotosíntesis ocurre en las plantas." }),
  ).toBeVisible();
  const createdCard = page
    .getByRole("listitem")
    .filter({ hasText: "La fotosíntesis ocurre en las plantas." });
  await expect(createdCard.getByText("Borrador", { exact: true })).toBeVisible();
});
