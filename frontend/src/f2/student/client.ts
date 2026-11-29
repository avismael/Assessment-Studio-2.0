/**
 * Student portal API client.
 *
 * Only the documented student attempt endpoints are called: the portal never
 * requests grading data or answer keys. The access CSRF token lives in memory
 * and is never written to localStorage, sessionStorage or IndexedDB.
 */

import type { AttemptEvent, EventBatchResult } from "../../f3/events";

const apiBase = "/api/v1";

/** Matches `ACCESS_SESSION_SECONDS` in `backend/app/attempts/store.py`. */
export const ACCESS_SESSION_SECONDS = 30 * 60;

export class StudentApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly retryAfter: number | null;

  constructor(status: number, code: string, message: string, retryAfter: number | null = null) {
    super(message);
    this.name = "StudentApiError";
    this.status = status;
    this.code = code;
    this.retryAfter = retryAfter;
  }
}

export function isStudentApiError(error: unknown): error is StudentApiError {
  return error instanceof StudentApiError;
}

export interface AccessInput {
  tenant_slug: string;
  assignment_code: string;
  nie: string;
  pin: string;
}

export interface AccessGrant {
  first_name: string;
  last_name: string;
  assignment_id: string;
  starts_at: string;
  ends_at: string;
  csrf_token: string;
  expires_at: string;
}

export interface AttemptItem {
  item_id: string;
  position: number;
  type: string;
  stem: string;
  body: Record<string, unknown>;
  points: string;
  max_points: string;
}

export interface AttemptAnswer {
  item_id: string;
  response: unknown;
  revision: number;
  server_received_at: string;
}

export interface AttemptView {
  attempt_id: string;
  status: string;
  started_at: string;
  deadline_at: string;
  submitted_at: string | null;
  assignment_code: string;
  items: AttemptItem[];
  answers: AttemptAnswer[];
}

export interface SavedAnswer {
  item_id: string;
  revision: number;
  server_received_at: string;
}

/**
 * Live support state of one attempt. It is additive to `AttemptView` and comes
 * from `GET /student/attempts/{id}/support`: the portal fetches it on attempt
 * load and polls it while the attempt is open.
 */
export interface AttemptMessage {
  id: string;
  body: string;
  created_at: string;
  acknowledged_at: string | null;
}

export interface AttemptSupport {
  attempt_id: string;
  status: string;
  paused: boolean;
  paused_at: string | null;
  extra_attempts: number;
  deadline_at: string;
  messages: AttemptMessage[];
}

export interface Receipt {
  attempt_id: string;
  submitted_at: string;
  exam_version: number;
  status: string;
  assignment_code: string;
}

type HttpMethod = "GET" | "POST" | "PUT";

interface RequestOptions {
  json?: unknown;
  csrf?: boolean;
  idempotencyKey?: string;
}

async function readError(response: Response): Promise<StudentApiError> {
  let parsed: unknown = null;
  try {
    parsed = JSON.parse(await response.text());
  } catch {
    parsed = null;
  }
  const record =
    typeof parsed === "object" && parsed !== null ? (parsed as Record<string, unknown>) : null;
  const code =
    typeof record?.code === "string" && record.code ? record.code : "unexpected_response";
  const retryHeader = Number(response.headers.get("Retry-After"));
  return new StudentApiError(
    response.status,
    code,
    `Student API responded ${response.status}.`,
    Number.isFinite(retryHeader) && retryHeader > 0 ? retryHeader : null,
  );
}

export class StudentClient {
  private csrfToken: string | null = null;

  async access(input: AccessInput): Promise<AccessGrant> {
    const grant = await this.request<AccessGrant>("POST", "/student/access", { json: input });
    this.csrfToken = grant.csrf_token;
    return grant;
  }

  startAttempt(): Promise<AttemptView> {
    return this.request<AttemptView>("POST", "/student/attempts", { csrf: true });
  }

  readAttempt(attemptId: string): Promise<AttemptView> {
    return this.request<AttemptView>(
      "GET",
      `/student/attempts/${encodeURIComponent(attemptId)}`,
    );
  }

  saveAnswer(
    attemptId: string,
    itemId: string,
    response: unknown,
    expectedRevision: number,
  ): Promise<SavedAnswer> {
    return this.request<SavedAnswer>(
      "PUT",
      `/student/attempts/${encodeURIComponent(attemptId)}/answers/${encodeURIComponent(itemId)}`,
      { json: { response, expected_revision: expectedRevision }, csrf: true },
    );
  }

  submit(attemptId: string, idempotencyKey: string): Promise<Receipt> {
    return this.request<Receipt>(
      "POST",
      `/student/attempts/${encodeURIComponent(attemptId)}/submit`,
      { csrf: true, idempotencyKey },
    );
  }

  /** Pause, extra attempts, deadline and inbox; never includes keys or answers. */
  readSupport(attemptId: string): Promise<AttemptSupport> {
    return this.request<AttemptSupport>(
      "GET",
      `/student/attempts/${encodeURIComponent(attemptId)}/support`,
    );
  }

  /** Sends one bounded batch of technical events; duplicates are harmless. */
  postEvents(attemptId: string, events: AttemptEvent[]): Promise<EventBatchResult> {
    return this.request<EventBatchResult>(
      "POST",
      `/student/attempts/${encodeURIComponent(attemptId)}/events`,
      { json: { events }, csrf: true },
    );
  }

  ackMessage(attemptId: string, messageId: string): Promise<void> {
    return this.request<void>(
      "POST",
      `/student/attempts/${encodeURIComponent(attemptId)}/messages/${encodeURIComponent(messageId)}/ack`,
      { csrf: true },
    );
  }

  private async request<T>(
    method: HttpMethod,
    path: string,
    options: RequestOptions = {},
  ): Promise<T> {
    const headers = new Headers({ Accept: "application/json" });
    if (options.json !== undefined) headers.set("Content-Type", "application/json");
    if (options.idempotencyKey) headers.set("Idempotency-Key", options.idempotencyKey);
    if (options.csrf) {
      if (!this.csrfToken) {
        throw new StudentApiError(0, "missing_csrf", "No student CSRF token in memory.");
      }
      headers.set("X-CSRF-Token", this.csrfToken);
    }

    let response: Response;
    try {
      response = await fetch(`${apiBase}${path}`, {
        method,
        headers,
        credentials: "include",
        body: options.json === undefined ? undefined : JSON.stringify(options.json),
      });
    } catch {
      throw new StudentApiError(0, "network_error", "Could not reach the student API.");
    }

    if (!response.ok) {
      const error = await readError(response);
      if (response.status === 401 && error.code === "invalid_session") {
        this.csrfToken = null;
      }
      throw error;
    }

    if (response.status === 204) return undefined as T;
    const text = await response.text();
    if (!text) return undefined as T;
    try {
      return JSON.parse(text) as T;
    } catch {
      throw new StudentApiError(
        response.status,
        "invalid_response",
        "The API did not return JSON.",
      );
    }
  }
}

const errorMessages: Record<string, string> = {
  invalid_access:
    "No pudimos validar el acceso. Revisá los datos que te entregó tu docente e intentá de nuevo.",
  assignment_closed: "La ventana de esta evaluación no está abierta. Consultá con tu docente.",
  attempt_limit_reached: "No te quedan intentos disponibles para esta evaluación.",
  attempt_not_found: "No encontramos tu intento. Volvé a ingresar con tu PIN.",
  item_not_found: "No encontramos esa pregunta dentro de tu intento.",
  invalid_answer: "No pudimos guardar esa respuesta. Revisá el formato e intentá de nuevo.",
  attempt_closed: "Este intento ya no está activo.",
  attempt_paused:
    "La evaluación está en pausa. Tu respuesta queda guardada en este dispositivo y se envía al reanudar.",
  support_unavailable:
    "No pudimos consultar los mensajes y la pausa del intento. Tus respuestas siguen guardadas.",
  attempt_expired: "El plazo de esta evaluación venció.",
  invalid_session: "Tu sesión de acceso venció. Ingresá tu PIN de nuevo.",
  missing_csrf: "Tu sesión de acceso venció. Ingresá tu PIN de nuevo.",
  submit_conflict:
    "La entrega no coincide con un intento anterior. Recargá la página y revisá el estado.",
  receipt_unavailable: "El recibo todavía no está disponible.",
  invalid_csrf: "La sesión no es válida. Volvé a ingresar tu PIN.",
  invalid_origin: "El servidor rechazó el origen de la petición. Recargá la página.",
  network_error:
    "No pudimos conectar con el servidor. Tus respuestas quedan guardadas en este dispositivo.",
};

export function studentErrorMessage(error: unknown): string {
  if (!isStudentApiError(error)) {
    return "Ocurrió un error inesperado. Reintentá.";
  }
  if (error.code === "access_limited") {
    return error.retryAfter
      ? `Demasiados intentos de acceso. Esperá ${error.retryAfter} segundos y volvé a intentar.`
      : "Demasiados intentos de acceso. Esperá un momento y volvé a intentar.";
  }
  const known = errorMessages[error.code];
  if (known) return known;
  if (error.status >= 500) {
    return "El servidor no está disponible en este momento. Reintentá en unos segundos.";
  }
  return "Ocurrió un error inesperado. Reintentá.";
}

const dateTimeFormat = new Intl.DateTimeFormat("es-SV", {
  dateStyle: "medium",
  timeStyle: "short",
});

export function formatServerTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return dateTimeFormat.format(date);
}
