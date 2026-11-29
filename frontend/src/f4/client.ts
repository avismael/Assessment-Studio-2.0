/**
 * F4 AI workspace API client.
 *
 * Calls only the documented `/tenants/{tid}/ai` and `/tenants/{tid}/library`
 * endpoints of the real backend (`backend/app/ai/api.py` and
 * `backend/app/library/api.py`). The F1 client in `../api` does not export its
 * fetcher or CSRF token, so this module keeps one small fetcher with the same
 * conventions (`/api/v1`, `credentials: "include"`, `X-CSRF-Token`) and reuses
 * its exported `ApiError`.
 *
 * The staff CSRF token is fetched from `GET /auth/me` and kept in a module
 * variable: it is never written to localStorage, sessionStorage or IndexedDB.
 * Answer keys are returned to the component that asked for them and never
 * cached here.
 */

import { ApiError } from "../api";

const apiBase = "/api/v1";

let csrfToken: string | null = null;

/** The backend runs the job inline in F4; the bounded poll covers a real queue. */
export const POLL_INTERVAL_MS = 500;
export const MAX_POLL_ATTEMPTS = 30;

export type AiJobKind = "generate_items" | "suggest_grade";

export type AiJobStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled";

export interface AiJob {
  id: string;
  kind: string;
  status: string;
  error_code?: string | null;
  attempts?: number;
  latency_ms?: number | null;
  result?: unknown;
  created_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  /** Included only for the owning teacher (`job_view`). */
  request?: Record<string, unknown> | null;
}

export interface AiJobFilters {
  kind?: AiJobKind | "";
  status?: AiJobStatus | "";
  limit?: number;
}

export type BloomLevel =
  | "remember"
  | "understand"
  | "apply"
  | "analyze"
  | "evaluate"
  | "create";

export type QuestionType =
  | "single_choice"
  | "multiple_choice"
  | "true_false"
  | "short_answer"
  | "numeric"
  | "fill_blank"
  | "matching"
  | "ordering";

/** Keys accepted by `GENERATION_KEYS` in `backend/app/ai/domain.py`. */
export interface GenerateItemsRequest {
  topic: string;
  instructions?: string;
  objective?: string;
  indicator?: string;
  subject_id: string;
  subject?: string;
  bloom?: BloomLevel;
  difficulty?: number;
  count: number;
  types: QuestionType[];
  language: string;
  points: string;
}

export interface RubricCriterionInput {
  criterion_id: string;
  description: string;
  max_points: string;
}

export interface SuggestGradeRequest {
  stem: string;
  criteria: RubricCriterionInput[];
  answer: string;
}

export interface CreateJobInput {
  kind: AiJobKind;
  request: GenerateItemsRequest | SuggestGradeRequest;
}

/** `CANDIDATE_KEYS`: the payload never carries `subject_id`. */
export const CANDIDATE_KEYS = [
  "type",
  "stem",
  "body",
  "answer_key",
  "points",
  "bloom",
  "difficulty",
  "tags",
] as const;

export interface AiCandidate {
  id: string;
  position: number;
  status: string;
  edited: boolean;
  payload: Record<string, unknown>;
  rationale?: string | null;
  decided_by?: string | null;
  decided_at?: string | null;
  question_id?: string | null;
  question_version_id?: string | null;
}

export interface CandidateDecisionInput {
  payload?: Record<string, unknown>;
  rationale?: string;
  /** Top-level `AcceptInput.subject_id`; never inside `payload`. */
  subject_id?: string;
}

export interface GradeSuggestionCriterion {
  criterion_id: string;
  points: string;
  justification: string;
  uncertainty?: string | number | boolean | null;
}

export interface GradeSuggestion {
  criteria: GradeSuggestionCriterion[];
  total_points: string;
  total_max: string;
}

export type LibraryStatus = "draft" | "in_review" | "approved" | "rejected";

/** Flat `item_view` from `backend/app/library/api.py`. */
export interface LibraryItem {
  id: string;
  subject_id: string;
  type: string;
  stem: string;
  body: Record<string, unknown>;
  answer_key?: Record<string, unknown> | null;
  points: string | number;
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

export interface LibraryContentInput {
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
}

export interface LibraryCreateInput extends LibraryContentInput {
  subject_id: string;
}

/** `LibraryUpdateInput` forbids `subject_id` (`extra="forbid"`). */
export type LibraryUpdateInput = LibraryContentInput;

/** `question_view(created)` returned by import-into-bank. */
export interface LibraryImport {
  id: string;
  version_id: string;
  version: number;
  subject_id: string;
  type: string;
  stem: string;
  body: Record<string, unknown>;
  answer_key: Record<string, unknown>;
  points: string | number;
  bloom: string;
  difficulty: number;
  tags: string[];
  created_at: string;
}

/** Tenant preference: `inherit` means "use the deployment default". */
export type AiSettingsProvider = "inherit" | "disabled" | "synthetic";

/** `ai_settings_view` from `backend/app/ai/api.py`; never carries a secret. */
export interface AiSettings {
  provider: AiSettingsProvider;
  effective_provider: string;
  deployment_provider: string;
  daily_job_quota: number | null;
  effective_quota: number;
  deployment_quota: number;
  used_today: number;
  limit_reached: boolean;
  timeout_seconds: number;
}

export interface AiSettingsInput {
  provider: AiSettingsProvider;
  daily_job_quota: number | null;
}

type HttpMethod = "GET" | "POST" | "PATCH" | "PUT";

interface RequestOptions {
  method?: HttpMethod;
  json?: unknown;
  csrf?: boolean;
}

const errorMessages: Record<string, string> = {
  missing_csrf:
    "La sesión no tiene un token de seguridad en memoria. Recargá la página para renovarlo.",
  invalid_csrf: "La sesión rechazó el token de seguridad. Recargá la página e intentá de nuevo.",
  invalid_origin:
    "El servidor rechazó el origen de la petición. Abrí la aplicación desde la dirección indicada.",
  invalid_session: "La sesión de personal venció. Volvé a iniciar sesión en el panel.",
  permission_denied: "Tu rol no permite esta operación.",
  tenant_not_found: "La institución de la sesión no coincide con la solicitada.",
  ai_quota_exceeded:
    "Se alcanzó la cuota diaria de trabajos de IA de esta institución. Probá mañana o creá el contenido manualmente.",
  job_not_found: "No encontramos ese trabajo de IA. Actualizá la lista e intentá de nuevo.",
  job_finished: "El trabajo ya terminó y no se puede cancelar.",
  invalid_request:
    "La solicitud no cumple el contrato del servidor. Revisá el tema, la rúbrica y los campos obligatorios.",
  invalid_question:
    "El contenido no cumple el esquema de preguntas: revisá tipo, cuerpo, clave, puntos y etiquetas.",
  candidate_not_found: "No encontramos ese candidato. Actualizá el trabajo.",
  candidate_decided: "El candidato ya fue aceptado o rechazado; no admite más cambios.",
  subject_not_found: "No encontramos esa materia en la institución.",
  library_item_not_found: "No encontramos ese ítem de la biblioteca. Actualizá la lista.",
  invalid_transition: "El ítem no permite esa acción en su estado actual. Actualizá la lista.",
  access_limited: "Demasiadas solicitudes. Esperá un momento y reintentá.",
  network_error:
    "No se pudo contactar la API. Verificá que el backend esté en marcha e intentá de nuevo.",
  invalid_response: "El servidor respondió con un formato inesperado. Reintentá la operación.",
  unexpected_response: "El servidor respondió con un formato inesperado. Reintentá la operación.",
};

function spanishMessage(code: string, status: number): string {
  const known = errorMessages[code];
  if (known) return known;
  if (status === 401) return errorMessages.invalid_session;
  if (status === 403) return errorMessages.permission_denied;
  if (status === 404) return "No encontramos el recurso solicitado. Actualizá los datos.";
  if (status === 409) return "La operación no aplica al estado actual. Actualizá los datos.";
  if (status === 422) return errorMessages.invalid_question;
  if (status === 429) return errorMessages.access_limited;
  if (status >= 500) {
    return "El servidor no está disponible en este momento. Reintentá en unos segundos.";
  }
  return "La operación no se pudo completar. Revisá los datos e intentá de nuevo.";
}

export interface AiErrorParts {
  code: string | null;
  message: string;
}

/** Maps any thrown value to a Spanish message; never exposes raw server text. */
export function describeAiError(error: unknown): AiErrorParts {
  if (error instanceof ApiError) {
    return { code: error.code || null, message: spanishMessage(error.code, error.status) };
  }
  return { code: null, message: "Ocurrió un error inesperado. Reintentá la operación." };
}

async function envelopeError(response: Response): Promise<ApiError> {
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
  return new ApiError(response.status, code, spanishMessage(code, response.status));
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers = new Headers({ Accept: "application/json" });
  if (options.json !== undefined) headers.set("Content-Type", "application/json");
  if (options.csrf) {
    if (!csrfToken) {
      throw new ApiError(
        0,
        "missing_csrf",
        "La sesión no tiene un token de seguridad en memoria. Recargá la página.",
      );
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
    throw new ApiError(
      0,
      "network_error",
      "No se pudo contactar la API. Verificá que el backend esté en marcha.",
    );
  }

  if (!response.ok) {
    const error = await envelopeError(response);
    if (response.status === 401 && error.code === "invalid_session") csrfToken = null;
    throw error;
  }

  if (response.status === 204) return undefined as T;
  const text = await response.text();
  if (!text) return undefined as T;
  try {
    return JSON.parse(text) as T;
  } catch {
    throw new ApiError(
      response.status,
      "invalid_response",
      "La API devolvió una respuesta que no es JSON.",
    );
  }
}

function tenantPath(tenantId: string): string {
  return `/tenants/${encodeURIComponent(tenantId)}`;
}

function queryString(filters: Record<string, string | number | undefined>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value === undefined || value === "") continue;
    params.set(key, String(value));
  }
  const rendered = params.toString();
  return rendered ? `?${rendered}` : "";
}

/** Loads the staff CSRF token into memory from the authenticated cookie session. */
export async function ensureAiCsrf(): Promise<void> {
  const data = await request<{ csrf_token: string }>("/auth/me");
  csrfToken = data.csrf_token;
}

export function isTerminal(status: string): boolean {
  return status === "succeeded" || status === "failed" || status === "cancelled";
}

/**
 * Keeps exactly the eight keys the server accepts as candidate content. The
 * authoring editor adds `subject_id`; the backend rejects extras, so the
 * subject travels only as `AcceptInput.subject_id`.
 */
export function candidateContent(payload: Record<string, unknown>): Record<string, unknown> {
  const content: Record<string, unknown> = {};
  for (const key of CANDIDATE_KEYS) {
    if (payload[key] !== undefined) content[key] = payload[key];
  }
  return content;
}

/** Reads the tenant AI preferences plus the resolved values and today's usage. */
export function getAiSettings(tenantId: string): Promise<AiSettings> {
  return request<AiSettings>(`${tenantPath(tenantId)}/ai/settings`);
}

/** Changes only the two preferences; API keys never travel through this call. */
export function updateAiSettings(
  tenantId: string,
  input: AiSettingsInput,
): Promise<AiSettings> {
  return request<AiSettings>(`${tenantPath(tenantId)}/ai/settings`, {
    method: "PUT",
    json: input,
    csrf: true,
  });
}

export function createJob(tenantId: string, input: CreateJobInput): Promise<AiJob> {
  return request<AiJob>(`${tenantPath(tenantId)}/ai/jobs`, {
    method: "POST",
    json: input,
    csrf: true,
  });
}

export function getJob(tenantId: string, jobId: string): Promise<AiJob> {
  return request<AiJob>(
    `${tenantPath(tenantId)}/ai/jobs/${encodeURIComponent(jobId)}`,
  );
}

export function listJobs(tenantId: string, filters: AiJobFilters = {}): Promise<AiJob[]> {
  return request<AiJob[]>(
    `${tenantPath(tenantId)}/ai/jobs${queryString({
      kind: filters.kind,
      status: filters.status,
      limit: filters.limit ?? 50,
    })}`,
  );
}

export function cancelJob(tenantId: string, jobId: string): Promise<AiJob> {
  return request<AiJob>(
    `${tenantPath(tenantId)}/ai/jobs/${encodeURIComponent(jobId)}/cancel`,
    { method: "POST", csrf: true },
  );
}

export function listCandidates(tenantId: string, jobId: string): Promise<AiCandidate[]> {
  return request<AiCandidate[]>(
    `${tenantPath(tenantId)}/ai/jobs/${encodeURIComponent(jobId)}/candidates`,
  );
}

export function acceptCandidate(
  tenantId: string,
  candidateId: string,
  input: CandidateDecisionInput = {},
): Promise<AiCandidate> {
  const body: Record<string, unknown> = {};
  if (input.payload !== undefined) body.payload = candidateContent(input.payload);
  if (input.rationale) body.rationale = input.rationale;
  if (input.subject_id) body.subject_id = input.subject_id;
  return request<AiCandidate>(
    `${tenantPath(tenantId)}/ai/candidates/${encodeURIComponent(candidateId)}/accept`,
    { method: "POST", json: body, csrf: true },
  );
}

export function rejectCandidate(
  tenantId: string,
  candidateId: string,
  rationale: string,
): Promise<AiCandidate> {
  return request<AiCandidate>(
    `${tenantPath(tenantId)}/ai/candidates/${encodeURIComponent(candidateId)}/reject`,
    { method: "POST", json: { rationale }, csrf: true },
  );
}

export function patchCandidate(
  tenantId: string,
  candidateId: string,
  payload: Record<string, unknown>,
): Promise<AiCandidate> {
  return request<AiCandidate>(
    `${tenantPath(tenantId)}/ai/candidates/${encodeURIComponent(candidateId)}`,
    { method: "PATCH", json: { payload: candidateContent(payload) }, csrf: true },
  );
}

export interface JobRunUpdate {
  job: AiJob;
  /** Completed polls, starting at 1 for the first status read. */
  attempt: number;
}

export interface JobRunResult {
  job: AiJob;
  /** True when the bounded poll stopped before a terminal status. */
  exhausted: boolean;
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => {
    window.setTimeout(resolve, ms);
  });
}

/**
 * Creates a job and resolves its full view.
 *
 * The real backend executes the job inline, so the 202 body already carries a
 * terminal `status` but not `error_code` or `result`; a terminal create is
 * always followed by one detail read. A queued or running job (a future worker)
 * is polled with a bounded, visible attempt count.
 */
export async function runJob(
  tenantId: string,
  input: CreateJobInput,
  onUpdate: (update: JobRunUpdate) => void,
): Promise<JobRunResult> {
  const created = await createJob(tenantId, input);

  if (isTerminal(created.status)) {
    // The inline backend returns a terminal status without `error_code` or
    // `result`; read the full view before rendering a failure.
    const job = await getJob(tenantId, created.id);
    onUpdate({ job, attempt: 0 });
    return { job, exhausted: false };
  }

  onUpdate({ job: created, attempt: 0 });
  let job = created;
  let attempt = 0;
  while (!isTerminal(job.status) && attempt < MAX_POLL_ATTEMPTS) {
    await delay(POLL_INTERVAL_MS);
    attempt += 1;
    job = await getJob(tenantId, created.id);
    onUpdate({ job, attempt });
  }
  return { job, exhausted: !isTerminal(job.status) };
}

function asRecord(value: unknown): Record<string, unknown> | null {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return null;
  return value as Record<string, unknown>;
}

function scalarText(value: unknown): string | null {
  if (typeof value === "string" && value) return value;
  if (typeof value === "number" && Number.isFinite(value)) return String(value);
  return null;
}

/** Reads `result` without trusting its shape; an unexpected shape returns null. */
export function asGradeSuggestion(result: unknown): GradeSuggestion | null {
  const record = asRecord(result);
  if (!record) return null;
  const rawCriteria = record.criteria;
  if (!Array.isArray(rawCriteria) || rawCriteria.length === 0) return null;

  const criteria: GradeSuggestionCriterion[] = [];
  for (const entry of rawCriteria) {
    const row = asRecord(entry);
    if (!row) continue;
    const criterionId = typeof row.criterion_id === "string" ? row.criterion_id : null;
    const points = scalarText(row.points);
    if (!criterionId || points === null) continue;
    const uncertainty = row.uncertainty ?? row.uncertain;
    criteria.push({
      criterion_id: criterionId,
      points,
      justification:
        typeof row.justification === "string" && row.justification
          ? row.justification
          : "Sin justificación informada por el servidor.",
      uncertainty:
        typeof uncertainty === "string" ||
        typeof uncertainty === "number" ||
        typeof uncertainty === "boolean"
          ? uncertainty
          : null,
    });
  }
  if (criteria.length === 0) return null;

  const totalPoints = scalarText(record.total_points);
  const totalMax = scalarText(record.total_max);
  if (totalPoints === null || totalMax === null) return null;
  return { criteria, total_points: totalPoints, total_max: totalMax };
}

export function createLibraryItem(
  tenantId: string,
  input: LibraryCreateInput,
): Promise<LibraryItem> {
  return request<LibraryItem>(`${tenantPath(tenantId)}/library`, {
    method: "POST",
    json: input,
    csrf: true,
  });
}

export function updateLibraryItem(
  tenantId: string,
  itemId: string,
  input: LibraryUpdateInput,
): Promise<LibraryItem> {
  return request<LibraryItem>(
    `${tenantPath(tenantId)}/library/${encodeURIComponent(itemId)}`,
    { method: "PATCH", json: input, csrf: true },
  );
}

export function submitLibraryItem(tenantId: string, itemId: string): Promise<LibraryItem> {
  return request<LibraryItem>(
    `${tenantPath(tenantId)}/library/${encodeURIComponent(itemId)}/submit`,
    { method: "POST", csrf: true },
  );
}

export function approveLibraryItem(
  tenantId: string,
  itemId: string,
  note?: string,
): Promise<LibraryItem> {
  return request<LibraryItem>(
    `${tenantPath(tenantId)}/library/${encodeURIComponent(itemId)}/approve`,
    { method: "POST", json: note ? { note } : {}, csrf: true },
  );
}

export function rejectLibraryItem(
  tenantId: string,
  itemId: string,
  note: string,
): Promise<LibraryItem> {
  return request<LibraryItem>(
    `${tenantPath(tenantId)}/library/${encodeURIComponent(itemId)}/reject`,
    { method: "POST", json: { note }, csrf: true },
  );
}

export function listLibrary(
  tenantId: string,
  filters: { subject_id?: string; status?: string } = {},
): Promise<LibraryItem[]> {
  return request<LibraryItem[]>(
    `${tenantPath(tenantId)}/library${queryString({
      subject_id: filters.subject_id,
      status: filters.status,
    })}`,
  );
}

export function importLibraryItem(
  tenantId: string,
  itemId: string,
): Promise<LibraryImport> {
  return request<LibraryImport>(
    `${tenantPath(tenantId)}/library/${encodeURIComponent(itemId)}/import-into-bank`,
    { method: "POST", csrf: true },
  );
}

const dateTimeFormat = new Intl.DateTimeFormat("es-SV", {
  dateStyle: "medium",
  timeStyle: "short",
});

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return dateTimeFormat.format(date);
}

export function pointsText(value: unknown): string {
  const text = scalarText(value);
  return text ?? "—";
}

export function shortId(value: string | null | undefined): string {
  return value ? value.slice(0, 8) : "—";
}
