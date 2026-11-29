/**
 * F7 Classroom API client.
 *
 * Matches the adapter implemented in `backend/app/integrations/classroom`:
 *
 * - `GET  /tenants/{tid}/classroom/status`
 *   → `{ configured, provider, reason }` (administration only)
 * - `POST /tenants/{tid}/classroom/publish`
 *   `{ assignment_id, course_id, task_id? }` → `{ job_id, status: "preview",
 *   course, task, assignment, alternative, expires_in_seconds, confirm }`
 * - `POST /tenants/{tid}/classroom/publish/{job_id}/confirm`
 *   → `{ status: "published", reference, published_at, applied, ... }`
 *
 * Boundaries (ADR-017):
 * - The adapter is disabled by default; the UI explains that real publishing
 *   needs institutional authorization and project credentials.
 * - No OAuth flow lives here. No token is read, stored, logged or rendered: the
 *   normalizers keep only the documented fields, so an unexpected
 *   `access_token` or `client_secret` never reaches component state.
 */

import { ApiError } from "../api";

const apiBase = "/api/v1";

let csrfToken: string | null = null;
let sessionPromise: Promise<ClassroomSession> | null = null;

export interface ClassroomSession {
  user_id: string;
  tenant_id: string;
  roles: string[];
}

function tenantPath(tenantId: string): string {
  return `/tenants/${encodeURIComponent(tenantId)}`;
}

export const CLASSROOM_ENDPOINTS = {
  status: (tenantId: string) => `${tenantPath(tenantId)}/classroom/status`,
  preview: (tenantId: string) => `${tenantPath(tenantId)}/classroom/publish`,
  confirm: (tenantId: string, jobId: string) =>
    `${tenantPath(tenantId)}/classroom/publish/${encodeURIComponent(jobId)}/confirm`,
} as const;

/** The manual export identifier the server returns as the alternative. */
export const MANUAL_EXPORT_ALTERNATIVE = "manual_export";

const errorMessages: Record<string, string> = {
  missing_csrf:
    "La sesión no tiene un token de seguridad en memoria. Recargá la página para renovarlo.",
  invalid_csrf: "La sesión rechazó el token de seguridad. Recargá la página e intentá de nuevo.",
  invalid_session: "La sesión de personal venció. Volvé a iniciar sesión en el panel.",
  permission_denied: "Tu rol no permite publicar en Classroom.",
  tenant_not_found: "La institución de la sesión no coincide con la solicitada.",
  provider_disabled:
    "Classroom no está habilitado en esta instalación. Requiere credenciales del proyecto y autorización institucional; mientras tanto, usá la exportación manual del enlace y de las notas.",
  task_not_owned:
    "La tarea indicada pertenece a otro proyecto de Classroom o no existe en el proyecto configurado. No se modificó nada: usá la exportación manual.",
  course_not_found: "El curso indicado no existe en el proyecto configurado.",
  preview_not_found:
    "La vista previa venció o ya se usó. Preparala de nuevo antes de confirmar.",
  confirmation_required: "Confirmá el envío antes de publicar en Classroom.",
  invalid_grades:
    "Las notas borrador no son válidas: revisá los identificadores, los puntos y el máximo.",
  assignment_not_found: "No encontramos esa evaluación. Actualizá la lista.",
  access_limited: "Demasiadas solicitudes. Esperá un momento y reintentá.",
  network_error:
    "No se pudo contactar la API. Verificá que el backend esté en marcha e intentá de nuevo.",
  invalid_response: "El servidor respondió con un formato inesperado. Reintentá la operación.",
  unexpected_response: "El servidor respondió con un formato inesperado. Reintentá la operación.",
};

export function classroomErrorMessage(code: string | null, status = 0): string {
  if (code && errorMessages[code]) return errorMessages[code];
  if (status === 401) return errorMessages.invalid_session;
  if (status === 403) return errorMessages.permission_denied;
  if (status === 404) return "No encontramos el recurso de Classroom. Actualizá los datos.";
  if (status === 409) {
    return "La solicitud choca con el estado actual de Classroom. Revisá la vista previa e intentá de nuevo.";
  }
  if (status === 422) {
    return "La solicitud no cumple el contrato del servidor. Revisá los IDs y la evaluación.";
  }
  if (status === 429) return errorMessages.access_limited;
  if (status >= 500) return "El servidor no está disponible en este momento. Reintentá en unos segundos.";
  return "La operación no se pudo completar. Revisá los datos e intentá de nuevo.";
}

export interface ClassroomErrorParts {
  code: string | null;
  message: string;
  /** `manual_export` when the server offers the manual path, otherwise `null`. */
  alternative: string | null;
}

export function describeClassroomError(error: unknown): ClassroomErrorParts {
  if (error instanceof ApiError) {
    return {
      code: error.code || null,
      message: classroomErrorMessage(error.code || null, error.status),
      alternative: error.code === "provider_disabled" || error.code === "task_not_owned"
        ? MANUAL_EXPORT_ALTERNATIVE
        : null,
    };
  }
  return {
    code: null,
    message: "Ocurrió un error inesperado. Reintentá la operación.",
    alternative: null,
  };
}

function asRecord(value: unknown): Record<string, unknown> | null {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return null;
  return value as Record<string, unknown>;
}

function textOf(value: unknown): string | null {
  if (typeof value === "string" && value.trim() !== "") return value;
  if (typeof value === "number" && Number.isFinite(value)) return String(value);
  return null;
}

function fieldText(record: Record<string, unknown> | null, ...keys: string[]): string | null {
  if (!record) return null;
  for (const key of keys) {
    const text = textOf(record[key]);
    if (text !== null) return text;
  }
  return null;
}

function fieldBool(record: Record<string, unknown> | null, ...keys: string[]): boolean {
  if (!record) return false;
  for (const key of keys) {
    const value = record[key];
    if (typeof value === "boolean") return value;
  }
  return false;
}

async function envelopeError(response: Response): Promise<ApiError> {
  let parsed: unknown = null;
  try {
    parsed = JSON.parse(await response.text());
  } catch {
    parsed = null;
  }
  const code = fieldText(asRecord(parsed), "code") ?? "unexpected_response";
  return new ApiError(response.status, code, classroomErrorMessage(code, response.status));
}

async function request<T>(
  path: string,
  options: { method?: "GET" | "POST"; json?: unknown; csrf?: boolean } = {},
): Promise<T> {
  const headers = new Headers({ Accept: "application/json" });
  if (options.json !== undefined) headers.set("Content-Type", "application/json");
  if (options.csrf) {
    if (!csrfToken) {
      throw new ApiError(0, "missing_csrf", errorMessages.missing_csrf);
    }
    headers.set("X-CSRF-Token", csrfToken);
  }

  let response: Response;
  try {
    response = await fetch(`${apiBase}${path}`, {
      method: options.method ?? "GET",
      headers,
      credentials: "include",
      body: options.json === undefined ? undefined : JSON.stringify(options.json),
    });
  } catch {
    throw new ApiError(0, "network_error", errorMessages.network_error);
  }

  if (!response.ok) {
    const error = await envelopeError(response);
    if (response.status === 401 && error.code === "invalid_session") {
      csrfToken = null;
      sessionPromise = null;
    }
    throw error;
  }

  if (response.status === 204) return undefined as T;
  const text = await response.text();
  if (!text) return undefined as T;
  try {
    return JSON.parse(text) as T;
  } catch {
    throw new ApiError(response.status, "invalid_response", errorMessages.invalid_response);
  }
}

/**
 * Loads the staff session and keeps the CSRF token in memory only. The promise
 * is cached for the page lifetime, so a panel mounted by F4/F6 or by the F7
 * slice performs at most one `GET /auth/me`.
 */
export function ensureClassroomSession(): Promise<ClassroomSession> {
  sessionPromise ??= request<unknown>("/auth/me")
    .then((raw) => {
      const record = asRecord(raw) ?? {};
      const token = fieldText(record, "csrf_token");
      if (token) csrfToken = token;
      return {
        user_id: fieldText(record, "user_id") ?? "",
        tenant_id: fieldText(record, "tenant_id") ?? "",
        roles: Array.isArray(record.roles)
          ? record.roles.filter((role): role is string => typeof role === "string")
          : [],
      };
    })
    .catch((error: unknown) => {
      sessionPromise = null;
      throw error;
    });
  return sessionPromise;
}

/* ------------------------------------------------------------------------- */
/* Status                                                                     */
/* ------------------------------------------------------------------------- */

export interface ClassroomStatus {
  /** Only an explicit `true` enables the adapter; anything else stays disabled. */
  configured: boolean;
  /** `disabled` or `synthetic`; a real provider is never assumed. */
  provider: string;
  /** Server explanation of the current state. */
  reason: string | null;
}

export function normalizeClassroomStatus(raw: unknown): ClassroomStatus {
  const record = asRecord(raw) ?? {};
  return {
    configured: fieldBool(record, "configured", "enabled"),
    provider: fieldText(record, "provider", "adapter") ?? "disabled",
    reason: fieldText(record, "reason", "detail"),
  };
}

export function readClassroomStatus(tenantId: string): Promise<ClassroomStatus> {
  return request<unknown>(CLASSROOM_ENDPOINTS.status(tenantId)).then(normalizeClassroomStatus);
}

/* ------------------------------------------------------------------------- */
/* Preview and confirmation                                                   */
/* ------------------------------------------------------------------------- */

export interface ClassroomCourse {
  id: string;
  name: string;
  state: string | null;
}

export interface ClassroomTask {
  id: string;
  title: string;
}

export interface ClassroomPreview {
  job_id: string;
  status: string;
  provider: string;
  course: ClassroomCourse | null;
  task: ClassroomTask | null;
  assignment: { id: string; code: string } | null;
  /** `manual_export` when the server offers the alternative. */
  alternative: string | null;
  expires_in_seconds: number | null;
}

export interface ClassroomPublication {
  job_id: string | null;
  status: string;
  provider: string;
  /** `false` unless the server reported the publication as applied. */
  published: boolean;
  reference: string | null;
  published_at: string | null;
  course: ClassroomCourse | null;
  task: ClassroomTask | null;
  assignment: { id: string; code: string } | null;
  alternative: string | null;
}

function normalizeCourse(value: unknown): ClassroomCourse | null {
  const record = asRecord(value);
  const id = fieldText(record, "id", "course_id");
  if (!record || !id) return null;
  return { id, name: fieldText(record, "name", "title") ?? id, state: fieldText(record, "state") };
}

function normalizeTask(value: unknown): ClassroomTask | null {
  const record = asRecord(value);
  const id = fieldText(record, "id", "item_id", "task_id");
  if (!record || !id) return null;
  return { id, title: fieldText(record, "title", "name") ?? id };
}

function normalizeAssignment(value: unknown): { id: string; code: string } | null {
  const record = asRecord(value);
  const id = fieldText(record, "id", "assignment_id");
  if (!record || !id) return null;
  return { id, code: fieldText(record, "code") ?? "" };
}

export function normalizeClassroomPreview(raw: unknown): ClassroomPreview {
  const record = asRecord(raw) ?? {};
  const expires = record.expires_in_seconds;
  return {
    job_id: fieldText(record, "job_id") ?? "",
    status: fieldText(record, "status", "state") ?? "preview",
    provider: fieldText(record, "provider", "adapter") ?? "unknown",
    course: normalizeCourse(record.course),
    task: normalizeTask(record.task),
    assignment: normalizeAssignment(record.assignment),
    alternative: fieldText(record, "alternative"),
    expires_in_seconds:
      typeof expires === "number" && Number.isFinite(expires) ? expires : null,
  };
}

export function normalizeClassroomPublication(raw: unknown): ClassroomPublication {
  const record = asRecord(raw) ?? {};
  const status = fieldText(record, "status", "state") ?? "unknown";
  const applied = record.applied === undefined ? status === "published" : fieldBool(record, "applied");
  return {
    job_id: fieldText(record, "job_id"),
    status,
    provider: fieldText(record, "provider", "adapter") ?? "unknown",
    published: applied && status === "published",
    reference: fieldText(record, "reference"),
    published_at: fieldText(record, "published_at"),
    course: normalizeCourse(record.course),
    task: normalizeTask(record.task),
    assignment: normalizeAssignment(record.assignment),
    alternative: fieldText(record, "alternative"),
  };
}

export interface PreviewInput {
  assignmentId: string;
  courseId: string;
  /** Empty means "no linked task": the server decides what to create. */
  taskId?: string;
}

export async function prepareClassroomPreview(
  tenantId: string,
  input: PreviewInput,
): Promise<ClassroomPreview> {
  const body: Record<string, unknown> = {
    assignment_id: input.assignmentId,
    course_id: input.courseId,
  };
  if (input.taskId) body.task_id = input.taskId;
  const raw = await request<unknown>(CLASSROOM_ENDPOINTS.preview(tenantId), {
    method: "POST",
    json: body,
    csrf: true,
  });
  return normalizeClassroomPreview(raw);
}

/**
 * Applies a prepared preview. The job id is the only thing sent: the browser
 * never re-sends the course or the task, so the confirmation cannot publish a
 * different mapping than the one previewed.
 */
export async function confirmClassroomPublication(
  tenantId: string,
  jobId: string,
): Promise<ClassroomPublication> {
  const raw = await request<unknown>(CLASSROOM_ENDPOINTS.confirm(tenantId, jobId), {
    method: "POST",
    csrf: true,
  });
  return normalizeClassroomPublication(raw);
}

/** Publishing accepts administration and teaching; the server re-checks it. */
export function canPublishToClassroom(roles: string[]): boolean {
  return roles.includes("admin") || roles.includes("teacher");
}
