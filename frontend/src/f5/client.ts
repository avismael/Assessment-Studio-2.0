/**
 * F5 paper and hybrid API client.
 *
 * Calls only the documented `/tenants/{tid}/assignments` variant, print, sheet
 * and `/tenants/{tid}/paper/sheets` endpoints of `backend/app/hybrid/api.py`. The
 * F1 client in `../api` does not export its fetcher or CSRF token, so this
 * module keeps one small fetcher with the same conventions (`/api/v1`,
 * `credentials: "include"`, `X-CSRF-Token`) and reuses its exported `ApiError`.
 *
 * The staff CSRF token is fetched from `GET /auth/me` and kept in a module
 * variable: it is never written to localStorage, sessionStorage or IndexedDB.
 * Sheet codes are component state only; they are never persisted in the
 * browser. Answer keys never reach this module because the paper flow grades on
 * the server.
 *
 * Real shapes consumed (F5 backend):
 * - `VariantView` list items: `{id, label, item_count, created_at}`; the frozen
 *   mapping comes from `GET .../variants/{id}` (`VariantDetailView`).
 * - `VariantItemView`: `{item_id, position, question_version_id, type,
 *   max_points, option_order}`. The API does not return option texts or stems in
 *   JSON; the print document owns those. `option_order` is the frozen order and
 *   matches the A/B/C letters printed on the sheet.
 * - `SheetView`: `{id, code, variant_id, variant_label, student, attempt_id,
 *   attempt_status}` with `student = {id, external_id, first_name, last_name}`.
 * - `PaperSheetView`: `{code, assignment_id, assignment_code, exam_version_id,
 *   variant_id, variant_label, student, attempt, attempt_status}`.
 * - Assign: `POST .../paper/sheets/{sheet_id}/assign` with `{student_id}` returns
 *   the updated `PaperSheetView`; `409 sheet_already_entered` once entries exist
 *   and `422 invalid_sheet` for a student outside the assignment group.
 * - Paper entry result: `{sheet_code, attempt_id, status, earned_points,
 *   max_points, score, graded_at, item_count, outcome}`.
 */

import { ApiError } from "../api";
import type { Assignment } from "../f2/teacher/client";

const apiBase = "/api/v1";

let csrfToken: string | null = null;

type HttpMethod = "GET" | "POST";

interface RequestOptions {
  method?: HttpMethod;
  json?: unknown;
  csrf?: boolean;
  idempotencyKey?: string;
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
  variant_not_found: "No encontramos esa versión. Actualizá la lista de versiones.",
  invalid_variants:
    "Las versiones no son válidas: usá entre una y cuatro etiquetas de una a ocho letras mayúsculas, sin repetir.",
  invalid_labels:
    "Las versiones no son válidas: usá entre una y cuatro etiquetas de una a ocho letras mayúsculas, sin repetir.",
  invalid_sheet:
    "La hoja no es válida: revisá la versión y que el estudiante esté inscrito en el grupo.",
  invalid_student: "El estudiante no pertenece al grupo de la asignación.",
  student_not_enrolled: "El estudiante no pertenece al grupo de la asignación.",
  invalid_assign:
    "No se pudo asignar el estudiante a la hoja. Revisá la hoja y el estudiante e intentá de nuevo.",
  sheet_already_entered:
    "La hoja ya tiene entradas registradas; no se puede asignar ni cambiar el estudiante. Usá una hoja nueva.",
  sheet_conflict:
    "El estudiante ya tiene otra hoja para esta versión. Revisá la tabla antes de asignar.",
  sheet_not_found: "No encontramos esa hoja. Revisá el código e intentá de nuevo.",
  invalid_idempotency_key:
    "La clave de envío no es válida. Volvé a intentar la digitación para generar una nueva.",
  entry_conflict:
    "Esa clave de envío ya se usó con otra respuesta. Actualizá la hoja y registrá una corrección.",
  idempotency_conflict:
    "Esa clave de envío ya se usó con otra respuesta. Actualizá la hoja y registrá una corrección.",
  invalid_entry:
    "La digitación no cumple el contrato: revisá la respuesta de cada ítem y volvé a enviar.",
  invalid_answers:
    "La digitación no cumple el contrato: revisá la respuesta de cada ítem y volvé a enviar.",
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

export interface F5ErrorParts {
  code: string | null;
  message: string;
}

/** Maps any thrown value to a Spanish message; never exposes raw server text. */
export function describeF5Error(error: unknown): F5ErrorParts {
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
  if (options.idempotencyKey) headers.set("Idempotency-Key", options.idempotencyKey);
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
export async function ensureF5Csrf(): Promise<void> {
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

function positiveInt(value: unknown, fallback: number): number {
  const number = typeof value === "number" ? value : Number(value);
  return Number.isFinite(number) && number >= 0 ? Math.trunc(number) : fallback;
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

/** One option of a variant's frozen display order. */
export interface VariantOption {
  id: string;
  text: string;
}

/** One item of a variant's frozen mapping. */
export interface VariantItem {
  item_id: string;
  position: number;
  question_version_id: string;
  type: string;
  max_points: string;
  option_order: string[];
  options: VariantOption[];
}

export interface Variant {
  id: string;
  exam_version_id: string;
  label: string;
  item_count: number;
  created_at: string;
  items: VariantItem[];
}

function normalizeDeclaredOptions(value: unknown): VariantOption[] {
  return asList(value).flatMap((entry) => {
    if (typeof entry === "string") return [{ id: entry, text: entry }];
    const record = asRecord(entry);
    if (!record) return [];
    const id = textField(record, "id");
    if (!id) return [];
    return [{ id, text: textField(record, "text", id) }];
  });
}

function normalizeVariantItem(value: unknown): VariantItem | null {
  const record = asRecord(value);
  if (!record) return null;
  const itemId = textField(record, "item_id");
  if (!itemId) return null;
  const order = stringList(record.option_order);
  const declared = normalizeDeclaredOptions(record.options);
  const options =
    order.length === 0
      ? declared
      : order.map((id) => declared.find((option) => option.id === id) ?? { id, text: id });
  return {
    item_id: itemId,
    position: positiveInt(record.position, 0),
    question_version_id: textField(record, "question_version_id"),
    type: textField(record, "type", "unknown"),
    max_points: textField(record, "max_points", textField(record, "points", "—")),
    option_order: order,
    options,
  };
}

function normalizeVariantSummary(value: unknown): Variant | null {
  const record = asRecord(value);
  if (!record) return null;
  const id = textField(record, "id");
  if (!id) return null;
  return {
    id,
    exam_version_id: textField(record, "exam_version_id"),
    label: textField(record, "label", "Sin etiqueta"),
    item_count: positiveInt(record.item_count, 0),
    created_at: textField(record, "created_at"),
    items: asList(record.items).flatMap((entry) => {
      const item = normalizeVariantItem(entry);
      return item ? [item] : [];
    }),
  };
}

/** Reads the detail that carries the frozen mapping for one variant. */
export async function readVariant(
  tenantId: string,
  assignmentId: string,
  variantId: string,
): Promise<Variant> {
  const raw = await request<unknown>(
    `${assignmentPath(tenantId, assignmentId)}/variants/${encodeURIComponent(variantId)}`,
  );
  const variant = normalizeVariantSummary(asRecord(raw)?.variant ?? raw);
  if (!variant) {
    throw new ApiError(0, "invalid_response", errorMessages.invalid_response);
  }
  return variant;
}

async function withDetails(
  tenantId: string,
  assignmentId: string,
  summaries: Variant[],
): Promise<Variant[]> {
  return Promise.all(
    summaries.map((summary) =>
      summary.items.length > 0
        ? Promise.resolve(summary)
        : readVariant(tenantId, assignmentId, summary.id),
    ),
  );
}

export async function listVariants(
  tenantId: string,
  assignmentId: string,
): Promise<Variant[]> {
  const raw = await request<unknown>(`${assignmentPath(tenantId, assignmentId)}/variants`);
  const summaries = listFrom(raw, "variants", "id").flatMap((entry) => {
    const variant = normalizeVariantSummary(entry);
    return variant ? [variant] : [];
  });
  return withDetails(tenantId, assignmentId, summaries);
}

export async function createVariants(
  tenantId: string,
  assignmentId: string,
  labels: string[],
): Promise<Variant[]> {
  const raw = await request<unknown>(`${assignmentPath(tenantId, assignmentId)}/variants`, {
    method: "POST",
    json: { labels },
    csrf: true,
  });
  const summaries = listFrom(raw, "variants", "id").flatMap((entry) => {
    const variant = normalizeVariantSummary(entry);
    return variant ? [variant] : [];
  });
  return withDetails(tenantId, assignmentId, summaries);
}

/** URL of the print-ready HTML document for one variant. */
export function printUrl(tenantId: string, assignmentId: string, variantId: string): string {
  return `${apiBase}${assignmentPath(tenantId, assignmentId)}/print/${encodeURIComponent(variantId)}`;
}

export interface PaperSheet {
  id: string;
  code: string;
  assignment_id: string;
  variant_id: string;
  variant_label: string;
  student_id: string | null;
  student_name: string | null;
  external_id: string | null;
  attempt_id: string | null;
  attempt_status: string;
  earned_points: string | null;
  max_points: string | null;
  score: string | null;
}

function nullableText(record: Record<string, unknown>, key: string): string | null {
  const value = scalarText(record[key]);
  return value === null || value === "" ? null : value;
}

function normalizeSheet(value: unknown, fallbackCode = ""): PaperSheet | null {
  const record = asRecord(value);
  if (!record) return null;
  const code = textField(record, "code", fallbackCode);
  if (!code) return null;
  const student = asRecord(record.student);
  const attempt = asRecord(record.attempt);
  const studentId = student ? textField(student, "id") : textField(record, "student_id");
  const firstName = student ? textField(student, "first_name") : "";
  const lastName = student ? textField(student, "last_name") : "";
  const studentName = student ? `${firstName} ${lastName}`.trim() : textField(record, "student_name");
  const attemptStatus =
    textField(record, "attempt_status") ||
    (attempt ? textField(attempt, "status") : "") ||
    (studentId ? "absent" : "unassigned");
  return {
    id: textField(record, "id"),
    code,
    assignment_id: textField(record, "assignment_id"),
    variant_id: textField(record, "variant_id"),
    variant_label: textField(record, "variant_label", "Sin versión"),
    student_id: studentId || null,
    student_name: studentName || null,
    external_id: student ? nullableText(student, "external_id") : null,
    attempt_id: nullableText(record, "attempt_id") ?? (attempt ? nullableText(attempt, "id") : null),
    attempt_status: attemptStatus,
    earned_points: nullableText(record, "earned_points") ?? (attempt ? nullableText(attempt, "earned_points") : null),
    max_points: nullableText(record, "max_points") ?? (attempt ? nullableText(attempt, "max_points") : null),
    score: nullableText(record, "score") ?? (attempt ? nullableText(attempt, "score") : null),
  };
}

function normalizeSheets(raw: unknown): PaperSheet[] {
  return listFrom(raw, "sheets", "code").flatMap((entry) => {
    const sheet = normalizeSheet(entry);
    return sheet ? [sheet] : [];
  });
}

export interface CreateSheetInput {
  variant_id: string;
  student_id?: string;
}

export function listSheets(
  tenantId: string,
  assignmentId: string,
): Promise<PaperSheet[]> {
  return request<unknown>(`${assignmentPath(tenantId, assignmentId)}/sheets`).then(
    normalizeSheets,
  );
}

export function createSheet(
  tenantId: string,
  assignmentId: string,
  input: CreateSheetInput,
): Promise<PaperSheet[]> {
  const body: Record<string, string> = { variant_id: input.variant_id };
  if (input.student_id) body.student_id = input.student_id;
  return request<unknown>(`${assignmentPath(tenantId, assignmentId)}/sheets`, {
    method: "POST",
    json: body,
    csrf: true,
  }).then(normalizeSheets);
}

export function generateSheets(
  tenantId: string,
  assignmentId: string,
  variantId: string,
): Promise<PaperSheet[]> {
  return request<unknown>(
    `${assignmentPath(tenantId, assignmentId)}/sheets/generate`,
    { method: "POST", json: { variant_id: variantId }, csrf: true },
  ).then(normalizeSheets);
}

/**
 * Assigns an enrolled student to a printed sheet. The endpoint takes the sheet
 * UUID (`SheetView.id`), not the code, and the server refuses the change with
 * `409 sheet_already_entered` once paper entries exist for the sheet.
 */
export function assignSheet(
  tenantId: string,
  sheetId: string,
  studentId: string,
): Promise<PaperSheet[]> {
  return request<unknown>(
    `${tenantPath(tenantId)}/paper/sheets/${encodeURIComponent(sheetId)}/assign`,
    { method: "POST", json: { student_id: studentId }, csrf: true },
  ).then(normalizeSheets);
}

export interface PaperSheetDetail extends PaperSheet {
  assignment_code: string;
  exam_version_id: string;
  /** Frozen mapping; null when its detail could not be loaded. */
  variant: Variant | null;
}

export interface PaperResult {
  sheet_code: string;
  attempt_id: string;
  status: string;
  earned_points: string | null;
  max_points: string | null;
  score: string | null;
  graded_at: string | null;
  item_count: number;
  /** `created` for the first entry, `corrected` when the attempt existed. */
  outcome: string;
  /** Present only if a future backend adds it; the F5 API records an audit event. */
  audit_note: string | null;
}

function normalizeResult(value: unknown): PaperResult | null {
  const record = asRecord(value);
  if (!record) return null;
  const attemptId = textField(record, "attempt_id");
  if (!attemptId) return null;
  return {
    sheet_code: textField(record, "sheet_code"),
    attempt_id: attemptId,
    status: textField(record, "status", "—"),
    earned_points: scalarText(record.earned_points),
    max_points: scalarText(record.max_points),
    score: scalarText(record.score),
    graded_at: scalarText(record.graded_at),
    item_count: positiveInt(record.item_count, 0),
    outcome: textField(record, "outcome", "created"),
    audit_note: scalarText(record.audit_note),
  };
}

/**
 * Reads one paper sheet. The sheet view carries the variant id but not its
 * items, so the frozen mapping is loaded separately for the digitization form.
 */
export async function readPaperSheet(
  tenantId: string,
  code: string,
): Promise<PaperSheetDetail> {
  const raw = await request<unknown>(
    `${tenantPath(tenantId)}/paper/sheets/${encodeURIComponent(code)}`,
  );
  const record = asRecord(raw);
  const sheetRecord = asRecord(record?.sheet) ?? record;
  const sheet = normalizeSheet(sheetRecord, code);
  if (!sheet) {
    throw new ApiError(0, "invalid_response", errorMessages.invalid_response);
  }
  let variant: Variant | null = null;
  if (sheet.variant_id && sheet.assignment_id) {
    try {
      variant = await readVariant(tenantId, sheet.assignment_id, sheet.variant_id);
    } catch {
      variant = null;
    }
  }
  return {
    ...sheet,
    assignment_code: textField(sheetRecord ?? {}, "assignment_code"),
    exam_version_id: textField(sheetRecord ?? {}, "exam_version_id"),
    variant,
  };
}

export interface PaperAnswerInput {
  item_id: string;
  response: unknown;
}

export interface PaperEntryOutcome {
  sheet: PaperSheetDetail;
  result: PaperResult | null;
}

/**
 * Submits one digitization and re-reads the sheet so the attempt totals are the
 * server's. The caller owns the idempotency key and must reuse it for retries of
 * the same body; a correction after a success uses a new key.
 */
export async function submitPaperEntry(
  tenantId: string,
  code: string,
  answers: PaperAnswerInput[],
  idempotencyKey: string,
): Promise<PaperEntryOutcome> {
  const raw = await request<unknown>(
    `${tenantPath(tenantId)}/paper/sheets/${encodeURIComponent(code)}/entries`,
    { method: "POST", json: { answers }, csrf: true, idempotencyKey },
  );
  const result = normalizeResult(raw);
  const sheet = await readPaperSheet(tenantId, code);
  return { sheet, result };
}

/** One key per submission body; reused on retries and replaced after success. */
export function newIdempotencyKey(): string {
  const cryptoApi = globalThis.crypto;
  if (typeof cryptoApi?.randomUUID === "function") return cryptoApi.randomUUID();
  if (typeof cryptoApi?.getRandomValues === "function") {
    const bytes = new Uint8Array(16);
    cryptoApi.getRandomValues(bytes);
    return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  }
  return `f5-${Date.now().toString(36)}-${Math.floor(Math.random() * 1e9).toString(36)}`;
}

export type { Assignment };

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
