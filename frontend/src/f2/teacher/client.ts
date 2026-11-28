/**
 * Teacher workspace API client (F2).
 *
 * Calls only the documented staff endpoints of the question bank, assessment,
 * grading and audit routers. The F1 client in `../../api` does not export its
 * base URL, fetcher or CSRF token, so this module keeps one small fetcher with
 * the same conventions (`/api/v1`, `credentials: "include"`, `X-CSRF-Token`)
 * and reuses its exported `ApiError`, `listGroups` and `listSubjects`.
 *
 * The staff CSRF token is fetched from `GET /auth/me` and kept in a module
 * variable: it is never written to localStorage, sessionStorage or IndexedDB.
 * Answer keys and PINs are returned to the component that asked for them and
 * never cached here.
 */

import { ApiError } from "../../api";

export { listGroups, listSubjects } from "../../api";
export type { Group, Subject } from "../../api";

const apiBase = "/api/v1";

let csrfToken: string | null = null;

interface SessionEnvelope {
  user_id: string;
  tenant_id: string;
  roles: string[];
  csrf_token: string;
}

/**
 * Loads the staff CSRF token into memory from the authenticated cookie session.
 * The workspace never renders a login form; the parent shell owns access.
 */
export async function ensureStaffCsrf(): Promise<void> {
  const data = await request<SessionEnvelope>("/auth/me");
  csrfToken = data.csrf_token;
}

export type QuestionType =
  | "single_choice"
  | "multiple_choice"
  | "true_false"
  | "short_answer"
  | "numeric"
  | "fill_blank"
  | "matching"
  | "ordering";

export type BloomLevel =
  | "remember"
  | "understand"
  | "apply"
  | "analyze"
  | "evaluate"
  | "create";

export interface QuestionContentInput {
  subject_id: string;
  type: QuestionType;
  stem: string;
  body: Record<string, unknown>;
  answer_key: Record<string, unknown>;
  points: string;
  bloom: BloomLevel;
  difficulty: number;
  tags: string[];
}

export interface QuestionSummary {
  id: string;
  subject_id: string;
  type: string;
  stem: string;
  points: string;
  bloom: string;
  difficulty: number;
  tags: string[];
  version: number;
  created_at: string;
}

/**
 * `GET /questions/{id}` returns the full version only to its owning teacher.
 * Accounts that also hold admin or director receive a summary, so `body`,
 * `answer_key` and `version_id` may be missing. The UI must handle that.
 */
export interface QuestionDetail extends QuestionSummary {
  version_id?: string;
  body?: Record<string, unknown>;
  answer_key?: Record<string, unknown>;
}

export interface QuestionFilters {
  subject_id?: string;
  type?: string;
  bloom?: string;
  difficulty?: string;
  tag?: string;
}

export interface AssessmentSummary {
  id: string;
  subject_id: string;
  name: string;
  created_at: string;
  latest_version: number | null;
  latest_status: string | null;
}

export interface Assessment {
  id: string;
  subject_id: string;
  name: string;
  created_at: string;
}

export interface ExamVersionItem {
  question_id: string;
  version_id: string;
  type: string;
  stem: string;
  points: string;
  max_points: string;
  position: number;
}

/** `id` is the exam-version UUID required to create an assignment. */
export interface ExamVersion {
  id: string;
  assessment_id: string;
  assessment_name: string;
  version: number;
  status: string;
  blueprint: Record<string, unknown>;
  feedback_policy: Record<string, unknown>;
  published_at: string | null;
  created_at: string;
  items: ExamVersionItem[];
}

export interface ExamVersionInput {
  blueprint: Record<string, unknown>;
  feedback_policy: Record<string, unknown>;
  items: Array<{ question_version_id: string; position: number; max_points: string }>;
}

export interface AssignmentPolicy {
  order: "fixed" | "random";
  feedback: "score" | "none";
}

export interface Assignment {
  id: string;
  group_id: string;
  exam_version_id: string;
  version: number;
  code: string;
  starts_at: string;
  ends_at: string;
  duration_seconds: number;
  max_attempts: number;
  policy: Record<string, unknown>;
  created_at: string;
}

export interface AssignmentInput {
  group_id: string;
  exam_version_id: string;
  starts_at: string;
  ends_at: string;
  duration_seconds: number;
  max_attempts: number;
  policy: AssignmentPolicy;
}

export interface PinRow {
  student_id: string;
  external_id: string;
  first_name: string;
  last_name: string;
  pin: string;
}

export interface PanelRow {
  student_id: string;
  external_id: string;
  first_name: string;
  last_name: string;
  attempt_id: string | null;
  status: string;
  started_at: string | null;
  submitted_at: string | null;
  last_seen_at: string | null;
  earned_points: string | null;
  max_points: string | null;
  score: string | null;
}

export interface LatestGrade {
  source: string;
  status: string;
  points: string | null;
  rationale: string | null;
  created_at: string;
}

export interface ReviewItem {
  item_id: string;
  answer_id: string | null;
  type: string;
  stem: string;
  max_points: string;
  response: unknown;
  latest: LatestGrade | null;
}

export interface ReviewView {
  attempt_id: string;
  status: string;
  items: ReviewItem[];
}

export interface AttemptTotals {
  attempt_id: string;
  status: string;
  earned_points: string | null;
  max_points: string | null;
  score: string | null;
  graded_at: string | null;
}

export interface GradeRevision {
  id: string;
  answer_id: string;
  source: string;
  status: string;
  points: string | null;
  rationale: string | null;
  reviewer_id: string | null;
  created_at: string;
}

export interface ManualGradeInput {
  points: string | null;
  rationale: string;
  status: "pending" | "confirmed";
}

export interface ManualGradeResult {
  revision: GradeRevision;
  attempt: AttemptTotals;
}

export interface AuditEvent {
  id: string;
  actor_user_id: string | null;
  action: string;
  target_type: string;
  target_id: string | null;
  result: string;
  correlation_id: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

type HttpMethod = "GET" | "POST";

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
  staff_unavailable: "La autenticación de personal no está disponible en este momento.",
  tenant_not_found: "La institución de la sesión no coincide con la solicitada.",
  permission_denied: "Tu rol no permite esta operación.",
  question_not_found: "No encontramos esa pregunta. Actualizá el banco e intentá de nuevo.",
  subject_not_found: "No encontramos esa materia en la institución.",
  invalid_question:
    "La pregunta no cumple el contrato: revisá el enunciado, las opciones y la clave de respuestas.",
  assessment_not_found: "No encontramos esa evaluación. Actualizá la lista.",
  exam_version_not_found: "No encontramos esa versión de la evaluación.",
  invalid_exam_version:
    "La versión no es válida: revisá los ítems, sus puntos y que el orden sea contiguo desde 0.",
  already_published:
    "Esa versión ya está publicada. Publicar es irreversible: creá una versión nueva para cambiar el contenido.",
  group_not_found: "No encontramos ese grupo entre los que podés administrar.",
  invalid_assignment:
    "La asignación no es válida: revisá la ventana, la duración, los intentos y la política.",
  code_conflict: "No se pudo asignar un código único. Reintentá la creación.",
  assignment_not_found: "No encontramos esa asignación. Actualizá la lista.",
  pin_conflict: "No se pudieron generar PIN únicos. Reintentá la generación.",
  attempt_not_found: "No encontramos ese intento entre los que podés revisar.",
  answer_not_found: "No encontramos esa respuesta para calificar.",
  attempt_not_submitted: "El intento todavía no fue entregado; no se puede calificar.",
  already_graded:
    "El intento ya fue calificado. Recargá la revisión para ver la revisión vigente.",
  invalid_grade:
    "La revisión no es válida: pendiente no lleva puntos y confirmada exige puntos dentro del máximo del ítem.",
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
  if (status >= 500) {
    return "El servidor no está disponible en este momento. Reintentá en unos segundos.";
  }
  return "La operación no se pudo completar. Revisá los datos e intentá de nuevo.";
}

export interface ErrorParts {
  code: string | null;
  message: string;
}

/** Maps any thrown value to a Spanish message; never exposes raw server text. */
export function describeError(error: unknown): ErrorParts {
  if (error instanceof ApiError) {
    return {
      code: error.code || null,
      message: spanishMessage(error.code, error.status),
    };
  }
  return {
    code: null,
    message: "Ocurrió un error inesperado. Reintentá la operación.",
  };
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

function queryString(filters: Record<string, string | undefined>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    const clean = value?.trim();
    if (clean) params.set(key, clean);
  }
  const rendered = params.toString();
  return rendered ? `?${rendered}` : "";
}

export function listQuestions(
  tenantId: string,
  filters: QuestionFilters = {},
): Promise<QuestionSummary[]> {
  return request<QuestionSummary[]>(
    `${tenantPath(tenantId)}/questions${queryString({
      subject_id: filters.subject_id,
      type: filters.type,
      bloom: filters.bloom,
      difficulty: filters.difficulty,
      tag: filters.tag,
    })}`,
  );
}

export function createQuestion(
  tenantId: string,
  input: QuestionContentInput,
): Promise<QuestionDetail> {
  return request<QuestionDetail>(`${tenantPath(tenantId)}/questions`, {
    method: "POST",
    json: input,
    csrf: true,
  });
}

export function readQuestion(tenantId: string, questionId: string): Promise<QuestionDetail> {
  return request<QuestionDetail>(
    `${tenantPath(tenantId)}/questions/${encodeURIComponent(questionId)}`,
  );
}

export function readQuestionVersion(
  tenantId: string,
  questionId: string,
  number: number,
): Promise<QuestionDetail> {
  return request<QuestionDetail>(
    `${tenantPath(tenantId)}/questions/${encodeURIComponent(questionId)}/versions/${number}`,
  );
}

export function createQuestionVersion(
  tenantId: string,
  questionId: string,
  input: QuestionContentInput,
): Promise<QuestionDetail> {
  return request<QuestionDetail>(
    `${tenantPath(tenantId)}/questions/${encodeURIComponent(questionId)}/versions`,
    { method: "POST", json: input, csrf: true },
  );
}

export function listAssessments(tenantId: string): Promise<AssessmentSummary[]> {
  return request<AssessmentSummary[]>(`${tenantPath(tenantId)}/assessments`);
}

export function createAssessment(
  tenantId: string,
  input: { subject_id: string; name: string },
): Promise<Assessment> {
  return request<Assessment>(`${tenantPath(tenantId)}/assessments`, {
    method: "POST",
    json: input,
    csrf: true,
  });
}

export function createAssessmentVersion(
  tenantId: string,
  assessmentId: string,
  input: ExamVersionInput,
): Promise<ExamVersion> {
  return request<ExamVersion>(
    `${tenantPath(tenantId)}/assessments/${encodeURIComponent(assessmentId)}/versions`,
    { method: "POST", json: input, csrf: true },
  );
}

export function readAssessmentVersion(
  tenantId: string,
  assessmentId: string,
  number: number,
): Promise<ExamVersion> {
  return request<ExamVersion>(
    `${tenantPath(tenantId)}/assessments/${encodeURIComponent(assessmentId)}/versions/${number}`,
  );
}

export function publishAssessmentVersion(
  tenantId: string,
  assessmentId: string,
  number: number,
): Promise<ExamVersion> {
  return request<ExamVersion>(
    `${tenantPath(tenantId)}/assessments/${encodeURIComponent(assessmentId)}/versions/${number}/publish`,
    { method: "POST", csrf: true },
  );
}

export function listAssignments(tenantId: string): Promise<Assignment[]> {
  return request<Assignment[]>(`${tenantPath(tenantId)}/assignments`);
}

export function createAssignment(
  tenantId: string,
  input: AssignmentInput,
): Promise<Assignment> {
  return request<Assignment>(`${tenantPath(tenantId)}/assignments`, {
    method: "POST",
    json: input,
    csrf: true,
  });
}

/** Rotates every enrollment PIN; previously issued access sessions are revoked. */
export function rotatePins(tenantId: string, assignmentId: string): Promise<PinRow[]> {
  return request<PinRow[]>(
    `${tenantPath(tenantId)}/assignments/${encodeURIComponent(assignmentId)}/pins`,
    { method: "POST", csrf: true },
  );
}

export function listAssignmentPanel(
  tenantId: string,
  assignmentId: string,
): Promise<PanelRow[]> {
  return request<PanelRow[]>(
    `${tenantPath(tenantId)}/assignments/${encodeURIComponent(assignmentId)}/attempts`,
  );
}

export function readAttemptReview(tenantId: string, attemptId: string): Promise<ReviewView> {
  return request<ReviewView>(
    `${tenantPath(tenantId)}/attempts/${encodeURIComponent(attemptId)}/review`,
  );
}

export function gradeAttempt(tenantId: string, attemptId: string): Promise<AttemptTotals> {
  return request<AttemptTotals>(
    `${tenantPath(tenantId)}/attempts/${encodeURIComponent(attemptId)}/grade`,
    { method: "POST", csrf: true },
  );
}

export function gradeAnswer(
  tenantId: string,
  answerId: string,
  input: ManualGradeInput,
): Promise<ManualGradeResult> {
  return request<ManualGradeResult>(
    `${tenantPath(tenantId)}/answers/${encodeURIComponent(answerId)}/grade`,
    { method: "POST", json: input, csrf: true },
  );
}

export function listAudit(tenantId: string, limit = 50): Promise<AuditEvent[]> {
  return request<AuditEvent[]>(`${tenantPath(tenantId)}/audit?limit=${limit}`);
}

export interface GradeDownload {
  blob: Blob;
  filename: string;
}

/** Downloads the group grades CSV through the authenticated session cookie. */
export async function downloadGroupGrades(
  tenantId: string,
  groupId: string,
): Promise<GradeDownload> {
  let response: Response;
  try {
    response = await fetch(
      `${apiBase}${tenantPath(tenantId)}/groups/${encodeURIComponent(groupId)}/grades`,
      { method: "GET", headers: { Accept: "text/csv" }, credentials: "include" },
    );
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
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const match = /filename="?([^";]+)"?/.exec(disposition);
  return {
    blob: await response.blob(),
    filename: match?.[1] ?? `notas-${groupId}.csv`,
  };
}

export const QUESTION_TYPE_OPTIONS: ReadonlyArray<{
  value: QuestionType;
  label: string;
  hint: string;
}> = [
  {
    value: "single_choice",
    label: "Selección simple",
    hint: "Una sola opción correcta entre las alternativas.",
  },
  {
    value: "multiple_choice",
    label: "Selección múltiple",
    hint: "Dos o más opciones correctas; se exige el conjunto exacto.",
  },
  {
    value: "true_false",
    label: "Verdadero o falso",
    hint: "Sin alternativas: la clave es un valor booleano.",
  },
  {
    value: "short_answer",
    label: "Respuesta corta",
    hint: "Respuestas aceptadas explícitas; sin expresiones regulares.",
  },
  {
    value: "numeric",
    label: "Numérica",
    hint: "Valor decimal exacto con tolerancia absoluta.",
  },
  {
    value: "fill_blank",
    label: "Completar espacios",
    hint: "Cada espacio se marca con {{id}} en el enunciado.",
  },
  {
    value: "matching",
    label: "Relacionar columnas",
    hint: "Pares izquierda–derecha; cada par correcto suma una fracción.",
  },
  {
    value: "ordering",
    label: "Ordenar elementos",
    hint: "El orden de la lista es la respuesta correcta.",
  },
];

export const BLOOM_OPTIONS: ReadonlyArray<{ value: BloomLevel; label: string }> = [
  { value: "remember", label: "Recordar" },
  { value: "understand", label: "Comprender" },
  { value: "apply", label: "Aplicar" },
  { value: "analyze", label: "Analizar" },
  { value: "evaluate", label: "Evaluar" },
  { value: "create", label: "Crear" },
];

export function questionTypeLabel(type: string): string {
  return QUESTION_TYPE_OPTIONS.find((option) => option.value === type)?.label ?? type;
}

export function bloomLabel(bloom: string): string {
  return BLOOM_OPTIONS.find((option) => option.value === bloom)?.label ?? bloom;
}

export interface AttemptStatusLabel {
  label: string;
  detail: string;
  badge: string;
}

const attemptStatuses: Record<string, AttemptStatusLabel> = {
  absent: {
    label: "Ausente",
    detail: "No inició el intento",
    badge: "badge-neutral",
  },
  active: {
    label: "En curso",
    detail: "Intento iniciado sin entregar",
    badge: "badge-info",
  },
  submitted: {
    label: "Entregado",
    detail: "Entregado, pendiente de calificación",
    badge: "badge-info",
  },
  expired: {
    label: "Expirado",
    detail: "No entregó dentro del plazo",
    badge: "badge-warning",
  },
  under_review: {
    label: "En revisión",
    detail: "Hay respuestas pendientes de confirmación",
    badge: "badge-secondary",
  },
  graded: {
    label: "Calificado",
    detail: "Nota vigente disponible",
    badge: "badge-success",
  },
};

export function attemptStatus(status: string): AttemptStatusLabel {
  return (
    attemptStatuses[status] ?? {
      label: status,
      detail: "Estado informado por el servidor",
      badge: "badge-neutral",
    }
  );
}

export function canReadAudit(roles: string[]): boolean {
  return roles.includes("admin") || roles.includes("director");
}

/** Only the teacher role may author, publish, assign or grade. */
export function canWrite(roles: string[]): boolean {
  return roles.includes("teacher");
}

/** Owning teachers receive answer keys; admin/director accounts receive summaries. */
export function canReadAnswerKeys(roles: string[]): boolean {
  return roles.includes("teacher") && !roles.includes("admin") && !roles.includes("director");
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

const compactDateTimeFormat = new Intl.DateTimeFormat("es-SV", {
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

/** Compact numeric date for dense tables, e.g. `28/11/2026, 16:40`. */
export function formatCompactDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return compactDateTimeFormat.format(date);
}

export function formatDuration(seconds: number): string {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.round((seconds % 3600) / 60);
  if (hours > 0) return minutes > 0 ? `${hours} h ${minutes} min` : `${hours} h`;
  return `${minutes} min`;
}

/** Renders a Decimal string from the API without inventing precision. */
export function formatPoints(value: string | null | undefined): string {
  return value === null || value === undefined ? "—" : value;
}
