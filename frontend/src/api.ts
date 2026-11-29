/**
 * F1 demo API client.
 *
 * Keeps the CSRF token in a module variable: it is never written to
 * localStorage, sessionStorage or IndexedDB. Every call sends cookies
 * (`credentials: "include"`) and writes send `X-CSRF-Token` from memory.
 */

const base = "/api/v1";

let csrfToken: string | null = null;
let unauthorizedHandler: (() => void) | null = null;

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

export function clearSessionToken(): void {
  csrfToken = null;
}

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

export interface Session {
  user_id: string;
  tenant_id: string;
  roles: string[];
}

interface SessionEnvelope extends Session {
  csrf_token: string;
}

export interface LoginInput {
  email: string;
  password: string;
  tenant_id: string;
}

export interface Subject {
  id: string;
  code: string;
  name: string;
}

export interface Group {
  id: string;
  subject_id: string;
  school_year: number;
  grade: string;
  section: string;
}

export interface GroupInput {
  subject_id: string;
  school_year: number;
  grade: string;
  section: string;
}

export interface Accommodation {
  extra_time_percent: number;
  read_aloud: boolean;
}

export interface Enrollment {
  student_id: string;
  external_id: string;
  first_name: string;
  last_name: string;
  accommodation: Accommodation;
}

export type ImportStatus = "new" | "existing" | "already_enrolled" | "enrolled" | "invalid";

export interface ImportRow {
  line: number;
  nie: string;
  first_name: string;
  last_name: string;
  status: ImportStatus;
  errors: string[];
}

export interface ImportSummary {
  rows: number;
  valid: number;
  errors: number;
  new_students: number;
  enrolled: number;
  already_enrolled: number;
}

export interface ImportResult {
  mode: "preview" | "confirm";
  rows: ImportRow[];
  summary: ImportSummary;
}

export interface CurriculumVersion {
  id: string;
  subject_id: string;
  label: string;
  version: number;
  created_at: string;
}

export interface CurriculumIndicator {
  id: string;
  statement: string;
  position: number;
}

export interface CurriculumObjective {
  id: string;
  statement: string;
  position: number;
  indicators: CurriculumIndicator[];
}

export interface CurriculumUnit {
  id: string;
  code: string;
  name: string;
  position: number;
  objectives: CurriculumObjective[];
}

export interface CurriculumDetail extends CurriculumVersion {
  units: CurriculumUnit[];
}

interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH";
  json?: unknown;
  csv?: string;
  csrf?: boolean;
}

async function responseError(response: Response): Promise<ApiError> {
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
  const message =
    typeof record?.message === "string" && record.message
      ? record.message
      : `La API respondió ${response.status}.`;
  return new ApiError(response.status, code, message);
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers = new Headers({ Accept: "application/json" });
  if (options.json !== undefined) headers.set("Content-Type", "application/json");
  if (options.csv !== undefined) headers.set("Content-Type", "text/csv");
  if (options.csrf) {
    if (!csrfToken) {
      throw new ApiError(0, "missing_csrf", "La sesión no tiene un token CSRF en memoria.");
    }
    headers.set("X-CSRF-Token", csrfToken);
  }

  let response: Response;
  try {
    response = await fetch(`${base}${path}`, {
      method: options.method ?? "GET",
      headers,
      credentials: "include",
      body: options.json !== undefined ? JSON.stringify(options.json) : options.csv,
    });
  } catch {
    throw new ApiError(
      0,
      "network_error",
      "No se pudo contactar la API. Verificá que el backend esté en marcha.",
    );
  }

  if (!response.ok) {
    const error = await responseError(response);
    if (response.status === 401 && error.code === "invalid_session") {
      csrfToken = null;
      unauthorizedHandler?.();
    }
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

export async function login(input: LoginInput): Promise<Session> {
  const data = await request<SessionEnvelope>("/auth/login", {
    method: "POST",
    json: input,
  });
  csrfToken = data.csrf_token;
  return { user_id: data.user_id, tenant_id: data.tenant_id, roles: data.roles };
}

export function logout(): Promise<void> {
  return request<void>("/auth/logout", { method: "POST", csrf: true });
}

export function listSubjects(tenantId: string): Promise<Subject[]> {
  return request<Subject[]>(`${tenantPath(tenantId)}/subjects`);
}

export interface SubjectInput {
  code: string;
  name: string;
}

export function createSubject(tenantId: string, input: SubjectInput): Promise<Subject> {
  return request<Subject>(`${tenantPath(tenantId)}/subjects`, {
    method: "POST",
    json: input,
    csrf: true,
  });
}

export function listGroups(tenantId: string): Promise<Group[]> {
  return request<Group[]>(`${tenantPath(tenantId)}/groups`);
}

export function createGroup(tenantId: string, input: GroupInput): Promise<Group> {
  return request<Group>(`${tenantPath(tenantId)}/groups`, {
    method: "POST",
    json: input,
    csrf: true,
  });
}

export function listEnrollments(tenantId: string, groupId: string): Promise<Enrollment[]> {
  return request<Enrollment[]>(
    `${tenantPath(tenantId)}/groups/${encodeURIComponent(groupId)}/enrollments`,
  );
}

export function updateAccommodation(
  tenantId: string,
  groupId: string,
  studentId: string,
  input: Accommodation,
): Promise<Enrollment> {
  return request<Enrollment>(
    `${tenantPath(tenantId)}/groups/${encodeURIComponent(groupId)}/enrollments/${encodeURIComponent(studentId)}/accommodation`,
    { method: "PUT", json: input, csrf: true },
  );
}

export function importRoster(
  tenantId: string,
  groupId: string,
  csv: string,
  mode: "preview" | "confirm",
): Promise<ImportResult> {
  return request<ImportResult>(
    `${tenantPath(tenantId)}/groups/${encodeURIComponent(groupId)}/imports?mode=${mode}`,
    { method: "POST", csv, csrf: true },
  );
}

export function listCurriculum(tenantId: string): Promise<CurriculumVersion[]> {
  return request<CurriculumVersion[]>(`${tenantPath(tenantId)}/curriculum`);
}

export function readCurriculum(
  tenantId: string,
  versionId: string,
): Promise<CurriculumDetail> {
  return request<CurriculumDetail>(
    `${tenantPath(tenantId)}/curriculum/${encodeURIComponent(versionId)}`,
  );
}

export function updateCurriculumLabel(
  tenantId: string,
  versionId: string,
  label: string,
): Promise<CurriculumVersion> {
  return request<CurriculumVersion>(
    `${tenantPath(tenantId)}/curriculum/${encodeURIComponent(versionId)}`,
    { method: "PATCH", json: { label }, csrf: true },
  );
}

export type InvitationRole = "director" | "teacher" | "supervisor" | "committee" | "curator";

export interface Invitation {
  id: string;
  email: string;
  role: string;
  created_at: string;
  expires_at: string;
  accepted_at: string | null;
}

export interface CreateInvitationInput {
  email: string;
  role: InvitationRole;
}

export interface CreatedInvitation {
  id: string;
  email: string;
  role: string;
  expires_at: string;
  token: string;
}

export interface AcceptInvitationInput {
  token: string;
  password: string;
}

export interface AcceptedInvitation {
  tenant_id: string;
  email: string;
  roles: string[];
}

export function listInvitations(tenantId: string): Promise<Invitation[]> {
  return request<Invitation[]>(`${tenantPath(tenantId)}/invitations`);
}

export function createInvitation(
  tenantId: string,
  input: CreateInvitationInput,
): Promise<CreatedInvitation> {
  return request<CreatedInvitation>(`${tenantPath(tenantId)}/invitations`, {
    method: "POST",
    json: input,
    csrf: true,
  });
}

export function acceptInvitation(input: AcceptInvitationInput): Promise<AcceptedInvitation> {
  return request<AcceptedInvitation>("/auth/invitations/accept", {
    method: "POST",
    json: input,
  });
}
