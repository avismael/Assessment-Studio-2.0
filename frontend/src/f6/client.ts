/**
 * F6 analytics and gradebook API client.
 *
 * Calls only the documented ADR-016 endpoints:
 * - `GET  /tenants/{tid}/assignments/{aid}/analytics?policy=&attempt_id=`
 * - `GET|POST /tenants/{tid}/gradebook/policies`, `PATCH .../policies/{id}`,
 *   `POST .../policies/{id}/publish`
 * - `GET|POST /tenants/{tid}/gradebook/entries`, `GET .../gradebook`,
 *   `GET .../gradebook/export`
 * - `POST /tenants/{tid}/assignments/{aid}/review-draft`
 *
 * The F1 client in `../api` does not export its fetcher or CSRF token, so this
 * module keeps one small fetcher with the same conventions (`/api/v1`,
 * `credentials: "include"`, `X-CSRF-Token`) and reuses its exported `ApiError`.
 * The staff CSRF token comes from `GET /auth/me` and stays in a module
 * variable: it is never written to localStorage, sessionStorage or IndexedDB.
 *
 * Two rules shape the normalizers:
 * 1. A `null` indicator stays `null`. The UI renders «No calculable» with its
 *    `reason` instead of inventing a number (ADR-016 indicator guards).
 * 2. Answer keys never reach this module. Analytics carries counts and rates,
 *    and the review draft returns version references, not option keys.
 */

import { ApiError } from "../api";

const apiBase = "/api/v1";

let csrfToken: string | null = null;

type HttpMethod = "GET" | "POST" | "PATCH";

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
  assignment_not_found: "No encontramos esa asignación. Actualizá la lista.",
  attempt_not_found: "No encontramos ese intento. Actualizá la lista de intentos.",
  invalid_attempt:
    "El intento elegido no está calificado o no pertenece a la versión actual de la evaluación.",
  analytics_not_found:
    "No hay intentos elegibles para analizar con esta política. Revisá el intento oficial.",
  invalid_policy:
    "La política no cumple el contrato: revisá el período, las categorías y los pesos.",
  invalid_weights:
    "Los pesos de la política deben sumar 100 % y usar categorías distintas sin repetir.",
  weights_not_100:
    "Los pesos de la política deben sumar 100 % y usar categorías distintas sin repetir.",
  policy_not_found: "No encontramos esa política. Actualizá la lista.",
  policy_published:
    "La política ya está publicada y no admite cambios. Creá una versión nueva para modificarla.",
  invalid_entry:
    "La entrada no cumple el contrato: revisá el estudiante, la categoría, los puntos y el estado.",
  invalid_status: "El estado de la entrada debe ser ausente, pendiente o confirmada.",
  invalid_period: "El período no es válido: usá un rótulo corto, por ejemplo 2026-1.",
  invalid_items:
    "El repaso no es válido: elegí ítems de la versión actual sin repetirlos.",
  invalid_review_draft:
    "El repaso necesita al menos un ítem difícil de la analítica de esta asignación.",
  insufficient_items: "No hay ítems difíciles suficientes para crear el borrador de repaso.",
  group_not_found: "No encontramos ese grupo entre los que podés consultar.",
  student_not_found: "El estudiante no pertenece a un grupo a tu cargo.",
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
  if (status === 409) {
    return "La solicitud choca con el estado actual. Actualizá los datos y volvé a intentar.";
  }
  if (status === 422) {
    return "La solicitud no cumple el contrato del servidor. Revisá los datos e intentá de nuevo.";
  }
  if (status === 429) return errorMessages.access_limited;
  if (status >= 500) {
    return "El servidor no está disponible en este momento. Reintentá en unos segundos.";
  }
  return "La operación no se pudo completar. Revisá los datos e intentá de nuevo.";
}

export interface F6ErrorParts {
  code: string | null;
  message: string;
}

/** Maps any thrown value to a Spanish message; never exposes raw server text. */
export function describeF6Error(error: unknown): F6ErrorParts {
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
  const record = asRecord(parsed);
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

function assignmentPath(tenantId: string, assignmentId: string): string {
  return `${tenantPath(tenantId)}/assignments/${encodeURIComponent(assignmentId)}`;
}

/** Loads the staff CSRF token into memory from the authenticated cookie session. */
export async function ensureF6Csrf(): Promise<void> {
  const data = await request<{ csrf_token: string }>("/auth/me");
  csrfToken = data.csrf_token;
}

function asRecord(value: unknown): Record<string, unknown> | null {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return null;
  return value as Record<string, unknown>;
}

function asList(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function scalarText(value: unknown): string | null {
  if (typeof value === "string") return value;
  if (typeof value === "number" && Number.isFinite(value)) return String(value);
  return null;
}

function textField(record: Record<string, unknown>, key: string, fallback = ""): string {
  return scalarText(record[key]) ?? fallback;
}

/** Keeps `null` for absent numbers: an indicator without denominator is never zero. */
function numberOf(value: unknown): number | null {
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value === "string" && value.trim() !== "") {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

function nullableNumberOf(record: Record<string, unknown>, key: string): number | null {
  return numberOf(record[key]);
}

function intField(record: Record<string, unknown>, key: string, fallback = 0): number {
  const value = numberOf(record[key]);
  return value === null ? fallback : Math.trunc(value);
}

function boolField(record: Record<string, unknown>, key: string, fallback = false): boolean {
  const value = record[key];
  return typeof value === "boolean" ? value : fallback;
}

function nullableText(record: Record<string, unknown>, key: string): string | null {
  const value = scalarText(record[key]);
  return value === null || value === "" ? null : value;
}

function stringList(value: unknown): string[] {
  return asList(value).flatMap((entry) => {
    const text = scalarText(entry);
    return text === null ? [] : [text];
  });
}

function listFrom(raw: unknown, key: string, identity: string): unknown[] {
  if (Array.isArray(raw)) return raw;
  const record = asRecord(raw);
  if (!record) return [];
  const envelope = record[key];
  if (Array.isArray(envelope)) return envelope;
  if (record[identity] !== undefined) return [record];
  return [];
}

/* ------------------------------------------------------------------------- */
/* Analytics                                                                  */
/* ------------------------------------------------------------------------- */

export const OFFICIAL_POLICIES = ["last", "best", "selected"] as const;

export type OfficialPolicy = (typeof OFFICIAL_POLICIES)[number];

export const POLICY_LABELS: Record<OfficialPolicy, string> = {
  last: "Último intento",
  best: "Mejor intento",
  selected: "Intento seleccionado",
};

export function isOfficialPolicy(value: string): value is OfficialPolicy {
  return (OFFICIAL_POLICIES as readonly string[]).includes(value);
}

/**
 * Role gates mirror `backend/app/analytics/api.py` and
 * `backend/app/gradebook/api.py`; the server re-checks every call, so the UI
 * only hides what would be refused anyway.
 */
export const ANALYTICS_READ_ROLES = ["admin", "director", "supervisor", "teacher"] as const;

export function canReadAnalytics(roles: string[]): boolean {
  return ANALYTICS_READ_ROLES.some((role) => roles.includes(role));
}

/** Policies are administered by `admin`; publishing freezes the version. */
export function canAuthorPolicies(roles: string[]): boolean {
  return roles.includes("admin");
}

/** Entries accept `admin` and `teacher`, never `director` or `committee`. */
export function canWriteEntries(roles: string[]): boolean {
  return roles.includes("admin") || roles.includes("teacher");
}

/** The review draft endpoint requires the owning `teacher` role. */
export function canCreateReviewDraft(roles: string[]): boolean {
  return roles.includes("teacher");
}

export interface AnalyticsCounts {
  eligible: number;
  answered: number;
  missing: number;
}

/** One option of a choice item with its count and share of answers. */
export interface DistractorCount {
  option_id: string;
  /** Declared label when the API sends one; empty otherwise (the UI uses A/B/C). */
  label: string;
  count: number;
  /** Ratio (0–1) or percentage, exactly as the API sent it; `null` when absent. */
  rate: number | null;
}

export interface AnalyticsItem {
  item_id: string;
  position: number;
  type: string;
  max_points: string;
  correct_rate: number | null;
  partial_rate: number | null;
  answered: number;
  distractors: DistractorCount[];
  difficulty: number | null;
  discrimination: number | null;
  flags: string[];
  /** Machine-readable motive that always accompanies a `null` indicator. */
  reason: string | null;
}

export interface Reliability {
  alpha: number | null;
  k: number | null;
  n: number | null;
  reason: string | null;
}

export interface AnalyticsView {
  assignment_id: string;
  assignment_code: string;
  policy: OfficialPolicy;
  attempt_id: string | null;
  n: AnalyticsCounts;
  items: AnalyticsItem[];
  reliability: Reliability;
  generated_at: string | null;
}

function normalizeDistractor(value: unknown): DistractorCount | null {
  if (typeof value === "string") return { option_id: value, label: "", count: 0, rate: null };
  const record = asRecord(value);
  if (!record) return null;
  const optionId =
    textField(record, "option_id") ||
    textField(record, "option") ||
    textField(record, "key");
  if (!optionId) return null;
  return {
    option_id: optionId,
    label: textField(record, "label"),
    count: intField(record, "count"),
    rate: numberOf(record.rate ?? record.share ?? record.percent),
  };
}

/** Accepts a declared list of options or the `{option_id: count}` map form. */
function normalizeDistractors(value: unknown): DistractorCount[] {
  if (Array.isArray(value)) {
    return value.flatMap((entry) => {
      const distractor = normalizeDistractor(entry);
      return distractor ? [distractor] : [];
    });
  }
  const record = asRecord(value);
  if (!record) return [];
  return Object.entries(record).flatMap(([optionId, count]) => {
    const numeric = numberOf(count);
    return numeric === null
      ? []
      : [{ option_id: optionId, label: "", count: Math.trunc(numeric), rate: null }];
  });
}

function normalizeItem(value: unknown): AnalyticsItem | null {
  const record = asRecord(value);
  if (!record) return null;
  const itemId = textField(record, "item_id");
  if (!itemId) return null;
  return {
    item_id: itemId,
    position: intField(record, "position"),
    type: textField(record, "type", "unknown"),
    max_points: textField(record, "max_points", scalarText(record.points) ?? "—"),
    correct_rate: nullableNumberOf(record, "correct_rate"),
    partial_rate: nullableNumberOf(record, "partial_rate"),
    answered: intField(record, "answered"),
    distractors: normalizeDistractors(record.distractors),
    difficulty: nullableNumberOf(record, "difficulty"),
    discrimination: nullableNumberOf(record, "discrimination"),
    flags: stringList(record.flags),
    reason: nullableText(record, "reason"),
  };
}

function normalizeReliability(value: unknown): Reliability {
  const record = asRecord(value);
  if (!record) return { alpha: null, k: null, n: null, reason: null };
  return {
    alpha: nullableNumberOf(record, "alpha"),
    k: numberOf(record.k) === null ? null : intField(record, "k"),
    n: numberOf(record.n) === null ? null : intField(record, "n"),
    reason: nullableText(record, "reason"),
  };
}

export interface AnalyticsQuery {
  policy: OfficialPolicy;
  attemptId?: string | null;
}

/**
 * Reads the analytics view for one assignment. `selected` requires an explicit
 * attempt id: the UI never infers it, and the policy never rewrites a grade.
 */
export async function readAnalytics(
  tenantId: string,
  assignmentId: string,
  query: AnalyticsQuery,
): Promise<AnalyticsView> {
  const search = new URLSearchParams({ policy: query.policy });
  if (query.policy === "selected" && query.attemptId) {
    search.set("attempt_id", query.attemptId);
  }
  const raw = await request<unknown>(
    `${assignmentPath(tenantId, assignmentId)}/analytics?${search.toString()}`,
  );
  const record = asRecord(raw) ?? {};
  const assignmentRecord = asRecord(record.assignment);
  const counts = asRecord(record.n ?? record.counts) ?? {};
  const declaredPolicy = textField(record, "policy", query.policy);
  return {
    assignment_id: assignmentRecord
      ? textField(assignmentRecord, "id", assignmentId)
      : textField(record, "assignment_id", assignmentId),
    assignment_code: assignmentRecord
      ? textField(assignmentRecord, "code")
      : textField(record, "assignment_code"),
    policy: isOfficialPolicy(declaredPolicy) ? declaredPolicy : query.policy,
    attempt_id: nullableText(record, "attempt_id") ?? nullableText(record, "attempt"),
    n: {
      eligible: intField(counts, "eligible"),
      answered: intField(counts, "answered"),
      missing: intField(counts, "missing", intField(counts, "unanswered")),
    },
    items: asList(record.items).flatMap((entry) => {
      const item = normalizeItem(entry);
      return item ? [item] : [];
    }),
    reliability: normalizeReliability(record.reliability),
    generated_at: nullableText(record, "generated_at"),
  };
}

/* ------------------------------------------------------------------------- */
/* Gradebook policies                                                         */
/* ------------------------------------------------------------------------- */

export interface PolicyWeight {
  category: string;
  weight: number;
}

export interface GradebookPolicy {
  id: string;
  period_label: string;
  version: number;
  /** `draft` or `published`; publishing freezes the policy. */
  state: string;
  weights: PolicyWeight[];
  absent_as_zero: boolean;
  recovery_precedence: string;
  created_at: string | null;
  published_at: string | null;
}

export interface PolicyInput {
  period_label: string;
  weights: PolicyWeight[];
  absent_as_zero: boolean;
  recovery_precedence: string;
}

function normalizeWeights(value: unknown): PolicyWeight[] {
  return asList(value).flatMap((entry) => {
    const record = asRecord(entry);
    if (!record) return [];
    const category = textField(record, "category");
    if (!category) return [];
    return [{ category, weight: numberOf(record.weight) ?? 0 }];
  });
}

function normalizePolicy(value: unknown): GradebookPolicy | null {
  const record = asRecord(value);
  if (!record) return null;
  const id = textField(record, "id");
  if (!id) return null;
  return {
    id,
    period_label: textField(record, "period_label"),
    version: intField(record, "version", 1),
    state: textField(record, "status", textField(record, "state", "draft")),
    weights: normalizeWeights(record.weights),
    absent_as_zero: boolField(record, "absent_as_zero"),
    recovery_precedence: textField(record, "recovery_precedence", "original"),
    created_at: nullableText(record, "created_at"),
    published_at: nullableText(record, "published_at"),
  };
}

function normalizePolicyList(raw: unknown): GradebookPolicy[] {
  return listFrom(raw, "policies", "id").flatMap((entry) => {
    const policy = normalizePolicy(entry);
    return policy ? [policy] : [];
  });
}

export function listPolicies(tenantId: string): Promise<GradebookPolicy[]> {
  return request<unknown>(`${tenantPath(tenantId)}/gradebook/policies`).then(
    normalizePolicyList,
  );
}

export function createPolicy(
  tenantId: string,
  input: PolicyInput,
): Promise<GradebookPolicy> {
  return request<unknown>(`${tenantPath(tenantId)}/gradebook/policies`, {
    method: "POST",
    json: input,
    csrf: true,
  }).then((raw) => {
    const policy = normalizePolicy(asRecord(raw)?.policy ?? raw);
    if (!policy) throw new ApiError(0, "invalid_response", errorMessages.invalid_response);
    return policy;
  });
}

/** Only drafts can change; a published policy requires a new version. */
export function updatePolicy(
  tenantId: string,
  policyId: string,
  input: PolicyInput,
): Promise<GradebookPolicy> {
  return request<unknown>(
    `${tenantPath(tenantId)}/gradebook/policies/${encodeURIComponent(policyId)}`,
    { method: "PATCH", json: input, csrf: true },
  ).then((raw) => {
    const policy = normalizePolicy(asRecord(raw)?.policy ?? raw);
    if (!policy) throw new ApiError(0, "invalid_response", errorMessages.invalid_response);
    return policy;
  });
}

export function publishPolicy(
  tenantId: string,
  policyId: string,
): Promise<GradebookPolicy> {
  return request<unknown>(
    `${tenantPath(tenantId)}/gradebook/policies/${encodeURIComponent(policyId)}/publish`,
    { method: "POST", csrf: true },
  ).then((raw) => {
    const policy = normalizePolicy(asRecord(raw)?.policy ?? raw);
    if (!policy) throw new ApiError(0, "invalid_response", errorMessages.invalid_response);
    return policy;
  });
}

/* ------------------------------------------------------------------------- */
/* Gradebook entries and totals                                               */
/* ------------------------------------------------------------------------- */

export const ENTRY_STATUSES = ["absent", "pending", "confirmed"] as const;

export type EntryStatus = (typeof ENTRY_STATUSES)[number];

export const ENTRY_STATUS_LABELS: Record<EntryStatus, string> = {
  absent: "Ausente",
  pending: "Pendiente",
  confirmed: "Confirmada",
};

export const ENTRY_SOURCES = ["evaluation", "manual", "recovery"] as const;

export type EntrySource = (typeof ENTRY_SOURCES)[number];

export const ENTRY_SOURCE_LABELS: Record<EntrySource, string> = {
  evaluation: "Evaluación",
  manual: "Tarea manual",
  recovery: "Recuperación",
};

/** `original` keeps the original entry; `recovery` applies the recovery one. */
export const RECOVERY_PRECEDENCES = ["original", "recovery"] as const;

export type RecoveryPrecedence = (typeof RECOVERY_PRECEDENCES)[number];

export const RECOVERY_PRECEDENCE_LABELS: Record<RecoveryPrecedence, string> = {
  original: "Conserva la original",
  recovery: "Aplica la recuperación",
};

export interface GradebookEntry {
  id: string;
  policy_id: string | null;
  student_id: string;
  period_label: string;
  category: string;
  source: string;
  assignment_id: string | null;
  attempt_id: string | null;
  label: string;
  /** `null` for pending and absent entries: only confirmed entries carry points. */
  points: number | null;
  max_points: number | null;
  status: string;
  supersedes_id: string | null;
  created_at: string | null;
}

/**
 * Per-student totals computed by the server (`gradebook.api._totals`). The
 * weighted grade only counts confirmed entries; pending and absent labels stay
 * listed apart and the browser never recomputes the number.
 */
export interface StudentTotals {
  student_id: string;
  external_id: string | null;
  first_name: string;
  last_name: string;
  /** Server text with two decimals, e.g. `"7.40"`; `null` without a policy. */
  weighted: string | null;
  /** `null` while any entry is pending or an absent is not declared zero. */
  final: string | null;
  pending: string[];
  absent: string[];
  confirmed: number;
}

export interface GradebookView {
  period: string;
  policy: GradebookPolicy | null;
  entries: GradebookEntry[];
  totals: StudentTotals[];
}

export interface GradebookFilters {
  /** Required by the API: the gradebook is always scoped to one period. */
  period: string;
  student?: string;
  group?: string;
}

export interface CreateEntryInput {
  policy_id?: string;
  student_id: string;
  period_label: string;
  category: string;
  source: EntrySource;
  assignment_id?: string;
  attempt_id?: string;
  label: string;
  points: number | null;
  max_points: number;
  status: EntryStatus;
  supersedes_id?: string;
}

function normalizeEntry(value: unknown): GradebookEntry | null {
  const record = asRecord(value);
  if (!record) return null;
  const id = textField(record, "id");
  const studentId = textField(record, "student_id") || textField(record, "student");
  if (!id || !studentId) return null;
  return {
    id,
    policy_id: nullableText(record, "policy_id"),
    student_id: studentId,
    period_label: textField(record, "period_label", textField(record, "period")),
    category: textField(record, "category"),
    source: textField(record, "source", "manual"),
    assignment_id: nullableText(record, "assignment_id"),
    attempt_id: nullableText(record, "attempt_id"),
    label: textField(record, "label"),
    points: nullableNumberOf(record, "points"),
    max_points: nullableNumberOf(record, "max_points"),
    status: textField(record, "status", "pending"),
    supersedes_id: nullableText(record, "supersedes_id"),
    created_at: nullableText(record, "created_at"),
  };
}

function normalizeStudentTotals(value: unknown): StudentTotals | null {
  const record = asRecord(value);
  if (!record) return null;
  const studentId = textField(record, "student_id");
  if (!studentId) return null;
  return {
    student_id: studentId,
    external_id: nullableText(record, "external_id"),
    first_name: textField(record, "first_name"),
    last_name: textField(record, "last_name"),
    weighted: scalarText(record.weighted),
    final: scalarText(record.final),
    pending: stringList(record.pending),
    absent: stringList(record.absent),
    confirmed: intField(record, "confirmed"),
  };
}

function normalizeGradebook(raw: unknown): GradebookView {
  const record = asRecord(raw);
  const entries = (
    Array.isArray(raw) ? raw : asList(record?.entries ?? record?.rows)
  ).flatMap((entry) => {
    const normalized = normalizeEntry(entry);
    return normalized ? [normalized] : [];
  });
  const totals = asList(record?.totals).flatMap((entry) => {
    const normalized = normalizeStudentTotals(entry);
    return normalized ? [normalized] : [];
  });
  const policy = normalizePolicy(record?.policy ?? null);
  return {
    period: textField(record ?? {}, "period"),
    policy,
    entries,
    totals,
  };
}

export function listGradebook(
  tenantId: string,
  filters: GradebookFilters,
): Promise<GradebookView> {
  const search = new URLSearchParams({ period: filters.period });
  if (filters.student) search.set("student", filters.student);
  if (filters.group) search.set("group", filters.group);
  return request<unknown>(
    `${tenantPath(tenantId)}/gradebook?${search.toString()}`,
  ).then(normalizeGradebook);
}

/** Posts one entry; optional keys are omitted so the server applies its defaults. */
export async function createEntry(
  tenantId: string,
  input: CreateEntryInput,
): Promise<GradebookEntry> {
  const body: Record<string, unknown> = {
    student_id: input.student_id,
    period_label: input.period_label,
    category: input.category,
    source: input.source,
    label: input.label,
    points: input.points,
    max_points: input.max_points,
    status: input.status,
  };
  if (input.policy_id) body.policy_id = input.policy_id;
  if (input.assignment_id) body.assignment_id = input.assignment_id;
  if (input.attempt_id) body.attempt_id = input.attempt_id;
  if (input.supersedes_id) body.supersedes_id = input.supersedes_id;

  const raw = await request<unknown>(`${tenantPath(tenantId)}/gradebook/entries`, {
    method: "POST",
    json: body,
    csrf: true,
  });
  const entry = normalizeEntry(asRecord(raw)?.entry ?? raw);
  if (!entry) throw new ApiError(0, "invalid_response", errorMessages.invalid_response);
  return entry;
}

export interface CsvDownload {
  blob: Blob;
  filename: string;
}

/** Downloads the gradebook CSV through the authenticated cookie session. */
export async function exportGradebookCsv(
  tenantId: string,
  filters: { period: string; group: string },
): Promise<CsvDownload> {
  const search = new URLSearchParams({ period: filters.period });
  if (filters.group) search.set("group", filters.group);

  let response: Response;
  try {
    response = await fetch(
      `${apiBase}${tenantPath(tenantId)}/gradebook/export?${search.toString()}`,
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
    filename: match?.[1] ?? `gradebook-${filters.period}.csv`,
  };
}

/* ------------------------------------------------------------------------- */
/* Review draft                                                               */
/* ------------------------------------------------------------------------- */

export interface ReviewDraft {
  /** Id of the new draft assessment (`draft_id`). */
  id: string;
  /** Id of the review-draft record that links it to the assignment. */
  review_id: string | null;
  item_count: number;
}

function normalizeReviewDraft(raw: unknown): ReviewDraft {
  const record = asRecord(asRecord(raw)?.draft) ?? asRecord(raw) ?? {};
  return {
    id: textField(record, "draft_id", textField(record, "id")),
    review_id: nullableText(record, "review_draft_id") ?? nullableText(record, "review_id"),
    item_count: intField(record, "item_count"),
  };
}

/**
 * Creates a new draft assessment from hard items. The request only names item
 * ids: the server copies version references, never answer keys, and nothing is
 * published.
 */
export function createReviewDraft(
  tenantId: string,
  assignmentId: string,
  itemIds: string[],
): Promise<ReviewDraft> {
  return request<unknown>(`${assignmentPath(tenantId, assignmentId)}/review-draft`, {
    method: "POST",
    json: { item_ids: itemIds },
    csrf: true,
  }).then(normalizeReviewDraft);
}

/* ------------------------------------------------------------------------- */
/* Formatting helpers                                                         */
/* ------------------------------------------------------------------------- */

const percentFormat = new Intl.NumberFormat("es-SV", { maximumFractionDigits: 1 });
const scoreFormat = new Intl.NumberFormat("es-SV", { maximumFractionDigits: 2 });

/**
 * Renders a rate without inventing one: `null` becomes `null` so the caller can
 * print «No calculable». Fractions (0–1) are shown as percentages.
 */
export function formatRate(value: number | null): string | null {
  if (value === null) return null;
  const percent = value <= 1 ? value * 100 : value;
  return `${percentFormat.format(Math.round(percent * 10) / 10)} %`;
}

/** Fixed two decimals for difficulty and discrimination; `null` stays `null`. */
export function formatDecimal(value: number | null): string | null {
  if (value === null) return null;
  return value.toFixed(2);
}

export function formatPoints(value: number | null): string {
  if (value === null) return "—";
  return value.toFixed(2);
}

export function formatScore(value: number | null): string {
  if (value === null) return "—";
  return scoreFormat.format(value);
}

const reasonLabels: Record<string, string> = {
  insufficient_n: "muestra insuficiente",
  no_variance: "sin varianza en la muestra",
  insufficient_items: "pocos ítems comparables",
};

/** Human gloss for a machine-readable `reason`; unknown codes stay visible. */
export function reasonLabel(reason: string | null): string | null {
  if (!reason) return null;
  return reasonLabels[reason] ?? null;
}

export const ITEM_FLAG_LABELS: Record<string, string> = {
  hard: "Difícil",
  review: "Revisar",
  negative_discrimination: "Discriminación negativa",
  insufficient_n: "n insuficiente",
  no_variance: "Sin varianza",
};

export function itemFlagLabel(flag: string): string {
  return ITEM_FLAG_LABELS[flag] ?? flag;
}

export const QUESTION_TYPE_LABELS: Record<string, string> = {
  single_choice: "Selección simple",
  multiple_choice: "Selección múltiple",
  true_false: "Verdadero o falso",
  short_answer: "Respuesta corta",
  numeric: "Respuesta numérica",
  matching: "Relacionar",
  ordering: "Ordenar",
  fill_blanks: "Completar espacios",
};

export function questionTypeLabel(type: string): string {
  return QUESTION_TYPE_LABELS[type] ?? type;
}

export const POLICY_STATE_LABELS: Record<string, string> = {
  draft: "Borrador",
  published: "Publicada",
};

export function policyStateLabel(state: string): string {
  return POLICY_STATE_LABELS[state] ?? state;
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
