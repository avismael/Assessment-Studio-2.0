/**
 * F3 live support client for staff.
 *
 * Two transports back the panel:
 *
 * - REST for the assignment snapshot, the attempt timeline, incident resolution
 *   and every command. Writes send the staff CSRF token from memory and the
 *   command Idempotency-Key.
 * - One WebSocket per assignment for live frames. The state is authoritative in
 *   PostgreSQL, so any sequence gap, reconnect or close code other than the
 *   revocation codes rebuilds the panel from REST instead of trusting local
 *   accumulation.
 *
 * The CSRF token is derived by the server from the session cookie, so this
 * module fetches its own copy from `/auth/me` rather than reaching into the F2
 * teacher client, which keeps its token private. It is never written to
 * localStorage, sessionStorage or IndexedDB.
 */

import { ApiError } from "../api";

const apiBase = "/api/v1";
const PING_INTERVAL_MS = 20_000;
const BACKOFF_BASE_MS = 1_000;
const BACKOFF_CAP_MS = 15_000;
const MAX_RECONNECTS = 6;
const STALE_AFTER_MS = PING_INTERVAL_MS * 3;

/**
 * 4401/4403/4404/4408 mean the session or the membership no longer allows the
 * hub. 4408 is the hub's re-check of the staff session, not a transient timeout,
 * so it stops reconnecting like the rest of the revocation codes.
 */
const REVOKED_CODES = new Set([4401, 4403, 4404, 4408]);

/** Local close code for a stale connection; never sent by the hub. */
const STALE_CLOSE_CODE = 4001;

let csrfToken: string | null = null;

export type ConnectionState = "connected" | "stale" | "offline";

export interface LiveStudent {
  external_id: string;
  first_name: string;
  last_name: string;
}

export interface LiveIncident {
  kind: string;
  severity: string;
  occurrences: number;
  last_occurred_at: string;
}

export interface LiveAttempt {
  attempt_id: string;
  status: string;
  student: LiveStudent;
  connection: ConnectionState;
  last_seen_at: string | null;
  paused: boolean;
  paused_at: string | null;
  deadline_at: string;
  answered: number;
  total: number;
  open_incidents: LiveIncident[];
  unread_messages: number;
}

export interface LiveAssignmentHeader {
  id?: string;
  code?: string;
  group_id?: string;
  starts_at?: string;
  ends_at?: string;
  duration_seconds?: number;
  version?: number;
}

export interface LiveSnapshot {
  assignment: LiveAssignmentHeader;
  attempts: LiveAttempt[];
}

/** Assignment row used by the picker; the same shape the F2 client returns. */
export interface LiveAssignment {
  id: string;
  group_id: string;
  version: number;
  code: string;
  starts_at: string;
  ends_at: string;
  duration_seconds: number;
}

/** One alternative question of the same type offered for an unanswered item. */
export interface ReplacementCandidate {
  question_version_id: string;
  question_id?: string;
  version?: number;
  stem?: string;
  type?: string;
  points?: string | number;
}

export interface TimelineItem {
  item_id: string;
  position?: number;
  type?: string;
  stem?: string;
  answered?: boolean;
  question_version_id?: string;
  /** Up to 20 same-type versions, excluding the item's current version. */
  replacement_candidates?: ReplacementCandidate[];
}

export interface TimelineEvent {
  event_id?: string;
  type: string;
  occurred_at: string;
  received_at?: string;
  payload?: Record<string, unknown>;
}

export interface TimelineIncident {
  id: string;
  kind: string;
  severity: string;
  /** The API reports `state`; `status` is accepted for older payloads. */
  state?: string;
  status?: string;
  occurrences: number;
  first_occurred_at: string;
  last_occurred_at: string;
  resolved_at?: string | null;
  resolved_by?: string | null;
  resolution_note?: string | null;
}

export interface TimelineMessage {
  id: string;
  body: string;
  created_at: string;
  acknowledged_at: string | null;
}

export interface TimelineCommand {
  /** The API returns `id`; `command_id` is accepted for the documented alias. */
  id?: string;
  command_id?: string;
  kind: string;
  motive?: string | null;
  status?: string;
  actor_user_id?: string | null;
  created_at?: string | null;
  result?: Record<string, unknown>;
}

export interface TimelineAttempt {
  attempt_id: string;
  status?: string;
  student?: LiveStudent;
  paused?: boolean;
  paused_at?: string | null;
  deadline_at?: string;
  answered?: number;
  total?: number;
  /** Present only when the API includes the attempt items; the panel degrades. */
  items?: TimelineItem[];
  /** Alternative field for the items still open to replacement. */
  unanswered_items?: TimelineItem[];
}

export interface AttemptTimeline {
  attempt: TimelineAttempt;
  events: TimelineEvent[];
  incidents: TimelineIncident[];
  messages: TimelineMessage[];
  commands: TimelineCommand[];
}

export type CommandKind = "pause" | "resume" | "message" | "extend" | "new_attempt" | "replace_item";

export interface CommandInput {
  kind: CommandKind;
  motive: string;
  payload: Record<string, unknown>;
}

export interface CommandAck {
  /** The API returns `id`; `command_id` is accepted for the documented alias. */
  id?: string;
  command_id?: string;
  kind: string;
  status: string;
  result: Record<string, unknown>;
}

export function commandId(command: { id?: string; command_id?: string }): string {
  return command.command_id ?? command.id ?? "";
}

export interface ResolvedIncident {
  id: string;
  /** The API returns `state`; `status` is tolerated for older payloads. */
  state: string;
  status?: string;
  resolution_note?: string | null;
}

export interface LiveFrame {
  event_id?: string;
  type: string;
  sequence: number;
  occurred_at?: string;
  payload?: Record<string, unknown>;
}

export type LiveStatus = "connecting" | "open" | "reconnecting" | "revoked" | "stopped";

export interface LiveSocketHandlers {
  onSnapshot: (snapshot: LiveSnapshot) => void;
  onFrame: (frame: LiveFrame) => void;
  /** A frame was missed or arrived without a sequence: rebuild from REST. */
  onGap: () => void;
  /** The socket closed or reopened: the REST snapshot is authoritative again. */
  onRefetch: () => void;
  onStatus: (status: LiveStatus) => void;
}

export const LIVE_FRAME_TYPES = [
  "snapshot",
  "attempt_updated",
  "incident_open",
  "incident_resolved",
  "message",
  "command",
] as const;

const errorMessages: Record<string, string> = {
  invalid_session: "La sesión de personal venció. Volvé a iniciar sesión en el panel.",
  missing_csrf:
    "La sesión no tiene un token de seguridad en memoria. Recargá la página para renovarlo.",
  invalid_csrf: "La sesión rechazó el token de seguridad. Recargá la página e intentá de nuevo.",
  invalid_origin: "El servidor rechazó el origen de la petición. Abrí la aplicación desde la dirección indicada.",
  permission_denied: "Tu rol no permite esta operación.",
  assignment_not_found: "No encontramos esa asignación entre las que podés supervisar.",
  attempt_not_found: "No encontramos ese intento entre los que podés supervisar.",
  incident_not_found: "No encontramos esa incidencia. Actualizá la línea de tiempo.",
  incident_already_resolved: "Esa incidencia ya estaba resuelta. Actualizá la línea de tiempo.",
  invalid_note: "La nota de resolución debe tener entre 1 y 500 caracteres.",
  invalid_command_kind: "El comando elegido no existe. Recargá la página.",
  invalid_command_payload: "Los datos del comando no cumplen el contrato. Revisalos y reintentá.",
  command_conflict: "Ese comando ya se envió con otro contenido. Recargá la línea de tiempo.",
  invalid_command_state: "El intento no permite ese comando en su estado actual.",
  item_answered: "Ese ítem ya tiene respuesta; no se puede reemplazar.",
  question_type_mismatch: "La pregunta de repuesto no coincide con el tipo del ítem.",
  question_version_not_found: "No encontramos esa versión de la pregunta de repuesto.",
  item_conflict: "Esa pregunta de repuesto ya se usa en el intento.",
  invalid_motive: "El motivo es obligatorio y debe tener entre 1 y 500 caracteres.",
  motive_required: "El motivo es obligatorio. Escribí por qué aplicás este comando.",
  invalid_idempotency_key: "La operación no tiene una clave de idempotencia válida. Recargá la página.",
  command_not_applicable: "El intento no permite ese comando en su estado actual.",
  item_already_answered: "Ese ítem ya tiene respuesta; no se puede reemplazar.",
  invalid_extension: "La extensión debe estar entre 60 y 3600 segundos.",
  reason_required: "Este comando exige un motivo antes de aplicarse.",
  network_error: "No se pudo contactar la API. Verificá que el backend esté en marcha.",
  invalid_response: "El servidor respondió con un formato inesperado. Reintentá la operación.",
  access_limited: "Demasiadas solicitudes. Esperá un momento y reintentá.",
};

function spanishMessage(code: string, status: number): string {
  const known = errorMessages[code];
  if (known) return known;
  if (status === 401) return errorMessages.invalid_session;
  if (status === 403) return errorMessages.permission_denied;
  if (status === 404) return "No encontramos el recurso solicitado. Actualizá los datos.";
  if (status === 409) return "La operación no aplica al estado actual del intento. Actualizá los datos.";
  if (status >= 500) return "El servidor no está disponible en este momento. Reintentá en unos segundos.";
  return "La operación no se pudo completar. Revisá los datos e intentá de nuevo.";
}

export interface LiveErrorParts {
  code: string | null;
  message: string;
}

/** Maps any thrown value to a Spanish message; never exposes raw server text. */
export function describeLiveError(error: unknown): LiveErrorParts {
  if (error instanceof ApiError) {
    return { code: error.code || null, message: spanishMessage(error.code, error.status) };
  }
  return { code: null, message: "Ocurrió un error inesperado. Reintentá la operación." };
}

export function isSessionError(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    (error.code === "invalid_session" || error.code === "missing_csrf" || error.code === "invalid_csrf")
  );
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

interface RequestOptions {
  method?: "GET" | "POST";
  json?: unknown;
  csrf?: boolean;
  idempotencyKey?: string;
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

/** Loads the staff CSRF token from the authenticated cookie session. */
export async function ensureLiveCsrf(): Promise<void> {
  const data = await request<{ csrf_token: string }>("/auth/me");
  csrfToken = data.csrf_token;
}

export function listLiveAssignments(tenantId: string): Promise<LiveAssignment[]> {
  return request<LiveAssignment[]>(`${tenantPath(tenantId)}/assignments`);
}

export function loadLiveSnapshot(tenantId: string, assignmentId: string): Promise<LiveSnapshot> {
  return request<LiveSnapshot>(
    `${tenantPath(tenantId)}/assignments/${encodeURIComponent(assignmentId)}/live`,
  );
}

export function loadTimeline(tenantId: string, attemptId: string): Promise<AttemptTimeline> {
  return request<AttemptTimeline>(
    `${tenantPath(tenantId)}/attempts/${encodeURIComponent(attemptId)}/timeline`,
  );
}

export function sendCommand(
  tenantId: string,
  attemptId: string,
  input: CommandInput,
  idempotencyKey: string,
): Promise<CommandAck> {
  return request<CommandAck>(
    `${tenantPath(tenantId)}/attempts/${encodeURIComponent(attemptId)}/commands`,
    { method: "POST", json: input, csrf: true, idempotencyKey },
  );
}

export function resolveIncident(
  tenantId: string,
  incidentId: string,
  note: string,
): Promise<ResolvedIncident> {
  return request<ResolvedIncident>(
    `${tenantPath(tenantId)}/incidents/${encodeURIComponent(incidentId)}/resolve`,
    { method: "POST", json: { note }, csrf: true },
  );
}

export function createIdempotencyKey(): string {
  const cryptoApi = globalThis.crypto;
  if (typeof cryptoApi?.randomUUID === "function") return cryptoApi.randomUUID();
  if (typeof cryptoApi?.getRandomValues === "function") {
    const bytes = new Uint8Array(16);
    cryptoApi.getRandomValues(bytes);
    return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  }
  return `command-${Date.now().toString(36)}-${Math.floor(Math.random() * 1e9).toString(36)}`;
}

const eventLabels: Record<string, string> = {
  // Logical incident kinds aggregated by the server.
  focus_lost: "Foco en otra ventana",
  connection_lost: "Conexión interrumpida",
  camera_issue: "Cámara no disponible",
  preflight_issue: "Revisión previa del equipo",
  // Raw technical events, kept for the timeline and for older payloads.
  visibility_hidden: "Pestaña oculta",
  visibility_visible: "Pestaña visible",
  fullscreen_exit: "Salió de pantalla completa",
  fullscreen_enter: "Entró a pantalla completa",
  heartbeat_missed: "Latido perdido",
  network_lost: "Red interrumpida",
  network_restored: "Red restaurada",
  camera_unavailable: "Cámara no disponible",
  permission_denied: "Permiso denegado",
  preflight_failed: "Revisión previa fallida",
};

export function eventLabel(type: string): string {
  return eventLabels[type] ?? type;
}

const severityLabels: Record<string, string> = {
  notice: "aviso",
  alert: "atención",
  info: "informativa",
  informational: "informativa",
  low: "informativa",
  warning: "aviso",
  medium: "aviso",
  high: "atención",
  critical: "atención",
};

export function severityLabel(severity: string): string {
  return severityLabels[severity] ?? severity;
}

const connectionLabels: Record<ConnectionState, string> = {
  connected: "Conectado",
  stale: "Con retraso",
  offline: "Sin conexión",
};

export function connectionLabel(state: ConnectionState): string {
  return connectionLabels[state] ?? "Sin dato";
}

const connectionHints: Record<ConnectionState, string> = {
  connected: "El navegador del estudiante contactó el servidor hace menos de un minuto.",
  stale: "Más de un minuto sin contacto.",
  offline: "Sin contacto reciente.",
};

export function connectionHint(state: ConnectionState): string {
  return connectionHints[state] ?? "Sin datos de conexión.";
}

const commandLabels: Record<CommandKind, string> = {
  pause: "Pausar",
  resume: "Reanudar",
  message: "Enviar mensaje",
  extend: "Extender tiempo",
  new_attempt: "Habilitar nuevo intento",
  replace_item: "Reemplazar ítem",
};

export function commandLabel(kind: string): string {
  return commandLabels[kind as CommandKind] ?? kind;
}

export const COMMAND_OPTIONS: ReadonlyArray<{ value: CommandKind; label: string; hint: string }> = [
  { value: "pause", label: "Pausar", hint: "Detiene el plazo del servidor sin perder respuestas." },
  { value: "resume", label: "Reanudar", hint: "Devuelve el tiempo pausado al plazo del intento." },
  { value: "message", label: "Enviar mensaje", hint: "El estudiante lo ve y puede confirmar lectura." },
  { value: "extend", label: "Extender tiempo", hint: "Suma entre 60 y 3600 segundos al plazo." },
  { value: "new_attempt", label: "Habilitar nuevo intento", hint: "Autoriza un intento adicional." },
  {
    value: "replace_item",
    label: "Reemplazar ítem",
    hint: "Solo para ítems sin responder, con equivalencia y motivo.",
  },
];

export function canReadLive(roles: string[]): boolean {
  return ["teacher", "admin", "director", "supervisor"].some((role) => roles.includes(role));
}

/** Director is read-only; commands belong to the owning teacher, admin and supervisor. */
export function canCommand(roles: string[]): boolean {
  return ["teacher", "admin", "supervisor"].some((role) => roles.includes(role));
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

const clockFormat = new Intl.DateTimeFormat("es-SV", {
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

export function formatClock(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return clockFormat.format(date);
}

export function formatClockFromNow(now: number = Date.now()): string {
  return clockFormat.format(new Date(now));
}

export function shortId(value: string | null | undefined): string {
  return value ? value.slice(0, 8) : "—";
}

function socketUrl(assignmentId: string): string {
  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  return `${scheme}://${window.location.host}/ws/v1/assignments/${encodeURIComponent(assignmentId)}`;
}

function asRecord(value: unknown): Record<string, unknown> | null {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return null;
  return value as Record<string, unknown>;
}

/** Reads a frame without trusting its shape; unknown types are ignored. */
function asFrame(value: unknown): LiveFrame | null {
  const record = asRecord(value);
  if (!record) return null;
  const type = typeof record.type === "string" ? record.type : null;
  if (type === null) return null;
  const sequence = typeof record.sequence === "number" ? record.sequence : null;
  const payload = asRecord(record.payload);
  return {
    event_id: typeof record.event_id === "string" ? record.event_id : undefined,
    type,
    sequence: sequence ?? Number.NaN,
    occurred_at: typeof record.occurred_at === "string" ? record.occurred_at : undefined,
    payload: payload ?? undefined,
  };
}

function asLiveSnapshot(value: unknown): LiveSnapshot | null {
  const record = asRecord(value);
  if (!record) return null;
  const attempts = Array.isArray(record.attempts) ? (record.attempts as LiveAttempt[]) : [];
  if (!Array.isArray(record.attempts)) return null;
  return { assignment: asRecord(record.assignment) ?? {}, attempts };
}

function asLiveAttempt(value: unknown): LiveAttempt | null {
  const record = asRecord(value);
  if (!record || typeof record.attempt_id !== "string") return null;
  // A partial payload (for example only `attempt_id` plus an incident) must not
  // become a row: require the student block and the item count.
  if (!asRecord(record.student) || typeof record.total !== "number") return null;
  return record as unknown as LiveAttempt;
}

/**
 * Extracts the attempt a frame refers to. The hub may send the attempt inline or
 * only its identifier, so both shapes are accepted.
 */
export function frameAttemptId(frame: LiveFrame): string | null {
  const payload = frame.payload ?? {};
  if (typeof payload.attempt_id === "string") return payload.attempt_id;
  const attempt = asRecord(payload.attempt);
  if (attempt && typeof attempt.attempt_id === "string") return attempt.attempt_id;
  return null;
}

export function frameAttempt(frame: LiveFrame): LiveAttempt | null {
  const payload = frame.payload ?? {};
  const inline = asRecord(payload.attempt);
  return asLiveAttempt(inline ?? payload);
}

export function frameIncident(frame: LiveFrame): { attemptId: string | null; incident: LiveIncident | null } {
  const payload = frame.payload ?? {};
  const incident = asRecord(payload.incident) ?? (payload.kind ? payload : null);
  if (!incident || typeof incident.kind !== "string") {
    return { attemptId: frameAttemptId(frame), incident: null };
  }
  return {
    attemptId: frameAttemptId(frame),
    incident: {
      kind: incident.kind,
      severity: typeof incident.severity === "string" ? incident.severity : "info",
      occurrences: typeof incident.occurrences === "number" ? incident.occurrences : 1,
      last_occurred_at:
        typeof incident.last_occurred_at === "string"
          ? incident.last_occurred_at
          : (frame.occurred_at ?? new Date().toISOString()),
    },
  };
}

export function framePayloadRecord(frame: LiveFrame): Record<string, unknown> {
  return frame.payload ?? {};
}

/** One human sentence describing a frame, for the activity strip. */
export function describeFrame(frame: LiveFrame, attempts: LiveAttempt[]): string {
  const attemptId = frameAttemptId(frame);
  const student = attempts.find((row) => row.attempt_id === attemptId)?.student;
  const who = student ? `${student.first_name} ${student.last_name}` : "un intento";
  switch (frame.type) {
    case "attempt_updated":
      return `Actualización de intento · ${who}`;
    case "incident_open": {
      const { incident } = frameIncident(frame);
      return `Incidencia abierta: ${incident ? eventLabel(incident.kind) : "señal técnica"} · ${who}`;
    }
    case "incident_resolved":
      return `Incidencia resuelta · ${who}`;
    case "message":
      return `Mensaje enviado · ${who}`;
    case "command":
      return `Comando aplicado · ${who}`;
    default:
      return `Evento ${frame.type} · ${who}`;
  }
}

/**
 * One WebSocket per assignment. It never retries forever in silence: after
 * `MAX_RECONNECTS` it reports `stopped` and the panel offers a manual retry.
 */
export class LiveSocket {
  private socket: WebSocket | null = null;
  private reconnectTimer: number | null = null;
  private pingTimer: number | null = null;
  private lastSequence: number | null = null;
  private lastFrameAt = 0;
  private reconnects = 0;
  private stopped = false;
  private readonly assignmentId: string;
  private readonly handlers: LiveSocketHandlers;

  constructor(assignmentId: string, handlers: LiveSocketHandlers) {
    this.assignmentId = assignmentId;
    this.handlers = handlers;
  }

  start(): void {
    if (this.stopped) return;
    this.connect();
  }

  stop(): void {
    this.stopped = true;
    this.clearTimers();
    const socket = this.socket;
    this.socket = null;
    if (socket) {
      socket.onopen = null;
      socket.onmessage = null;
      socket.onclose = null;
      socket.onerror = null;
      if (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING) {
        socket.close(1000, "panel closed");
      }
    }
  }

  private clearTimers(): void {
    if (this.reconnectTimer !== null) window.clearTimeout(this.reconnectTimer);
    if (this.pingTimer !== null) window.clearInterval(this.pingTimer);
    this.reconnectTimer = null;
    this.pingTimer = null;
  }

  private connect(): void {
    if (this.stopped) return;
    this.handlers.onStatus(this.reconnects === 0 ? "connecting" : "reconnecting");
    let socket: WebSocket;
    try {
      socket = new WebSocket(socketUrl(this.assignmentId));
    } catch {
      this.scheduleReconnect();
      return;
    }
    this.socket = socket;
    this.lastSequence = null;

    socket.onopen = () => {
      if (this.socket !== socket) return;
      this.reconnects = 0;
      this.lastFrameAt = Date.now();
      this.handlers.onStatus("open");
      this.pingTimer = window.setInterval(() => this.tick(), PING_INTERVAL_MS);
    };
    socket.onmessage = (event) => {
      if (this.socket !== socket) return;
      this.receive(event.data);
    };
    socket.onclose = (event) => {
      if (this.socket !== socket) return;
      this.socket = null;
      this.handleClose(event.code);
    };
    socket.onerror = () => {
      // `onclose` always follows; nothing else to do here.
    };
  }

  private tick(): void {
    const socket = this.socket;
    if (!socket || socket.readyState !== WebSocket.OPEN) return;
    if (Date.now() - this.lastFrameAt > STALE_AFTER_MS) {
      // No pong for three intervals: rebuild and reconnect instead of trusting a
      // connection that may be half open.
      socket.close(STALE_CLOSE_CODE, "stale");
      return;
    }
    socket.send(JSON.stringify({ type: "ping" }));
  }

  private receive(raw: unknown): void {
    if (typeof raw !== "string") return;
    let parsed: unknown;
    try {
      parsed = JSON.parse(raw);
    } catch {
      return;
    }
    const frame = asFrame(parsed);
    if (!frame) return;
    this.lastFrameAt = Date.now();
    if (frame.type === "pong") return;
    if (!Number.isFinite(frame.sequence)) {
      // S9: a frame without a sequence cannot be ordered, so rebuild from REST.
      this.handlers.onGap();
      return;
    }
    if (this.lastSequence !== null && frame.sequence <= this.lastSequence) {
      // Duplicate or out-of-order delivery: harmless by design, apply nothing.
      return;
    }
    const gap = this.lastSequence !== null && frame.sequence > this.lastSequence + 1;
    this.lastSequence = frame.sequence;

    if (frame.type === "snapshot") {
      const snapshot = asLiveSnapshot(frame.payload);
      if (snapshot) this.handlers.onSnapshot(snapshot);
      if (gap) this.handlers.onGap();
      return;
    }
    if (!(LIVE_FRAME_TYPES as readonly string[]).includes(frame.type)) return;
    this.handlers.onFrame(frame);
    if (gap) this.handlers.onGap();
  }

  private handleClose(code: number): void {
    this.clearTimers();
    if (this.stopped) return;
    // Every close means the local view may be incomplete.
    this.handlers.onRefetch();
    if (REVOKED_CODES.has(code)) {
      this.stopped = true;
      this.handlers.onStatus("revoked");
      return;
    }
    this.handlers.onStatus("reconnecting");
    this.scheduleReconnect();
  }

  private scheduleReconnect(): void {
    if (this.stopped) return;
    if (this.reconnects >= MAX_RECONNECTS) {
      this.stopped = true;
      this.handlers.onStatus("stopped");
      return;
    }
    const delay = Math.min(BACKOFF_CAP_MS, BACKOFF_BASE_MS * 2 ** this.reconnects);
    this.reconnects += 1;
    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null;
      this.connect();
    }, delay);
  }
}
