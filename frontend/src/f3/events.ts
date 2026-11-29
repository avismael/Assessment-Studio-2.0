/**
 * F3 technical signal buffer for the student portal.
 *
 * The browser reports a small set of technical transitions (tab visibility,
 * fullscreen, network) and the portal buffers them so one request carries a
 * batch of at most 20 events. Every event has a client-generated UUID: the
 * server deduplicates by that identifier, so a retried batch is harmless.
 *
 * These signals are informative only. Nothing here blocks, pauses or sanctions
 * an attempt, and nothing here reads the camera, the screen or any biometric
 * signal. The buffer lives in memory: no event, token or answer is written to
 * localStorage, sessionStorage or IndexedDB.
 */

export type AttemptEventType =
  | "visibility_hidden"
  | "visibility_visible"
  | "fullscreen_exit"
  | "fullscreen_enter"
  | "heartbeat_missed"
  | "network_lost"
  | "network_restored"
  | "camera_unavailable"
  | "permission_denied"
  | "preflight_failed";

export interface AttemptEvent {
  event_id: string;
  type: AttemptEventType;
  occurred_at: string;
  payload?: Record<string, unknown>;
}

export interface EventBatchResult {
  accepted: number;
  duplicates: number;
}

export type EventBatchSender = (events: AttemptEvent[]) => Promise<EventBatchResult | void>;

export interface EventBufferState {
  queued: number;
  sent: number;
  accepted: number;
  duplicates: number;
  failed: number;
}

export const EVENT_BATCH_LIMIT = 20;
export const EVENT_FLUSH_INTERVAL_MS = 5000;
const EVENT_DEDUPE_WINDOW_MS = 5000;
const EVENT_QUEUE_LIMIT = 200;

export function createEventId(): string {
  const cryptoApi = globalThis.crypto;
  if (typeof cryptoApi?.randomUUID === "function") return cryptoApi.randomUUID();
  if (typeof cryptoApi?.getRandomValues === "function") {
    const bytes = new Uint8Array(16);
    cryptoApi.getRandomValues(bytes);
    return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  }
  return `event-${Date.now().toString(36)}-${Math.floor(Math.random() * 1e9).toString(36)}`;
}

interface BufferOptions {
  flushIntervalMs?: number;
  batchLimit?: number;
  now?: () => number;
  onState?: (state: EventBufferState) => void;
}

/**
 * Buffers technical events and flushes them in bounded batches. A failed flush
 * keeps the events queued: the server deduplicates by `event_id`, so sending the
 * same batch twice is safe.
 */
export class AttemptEventBuffer {
  private queue: AttemptEvent[] = [];
  private timer: number | null = null;
  private flushing = false;
  private stopped = false;
  private lastType: AttemptEventType | null = null;
  private lastRecordedAt = 0;
  private sent = 0;
  private accepted = 0;
  private duplicates = 0;
  private failed = 0;
  private readonly send: EventBatchSender;
  private readonly flushIntervalMs: number;
  private readonly batchLimit: number;
  private readonly now: () => number;
  private readonly onState: ((state: EventBufferState) => void) | null;

  constructor(send: EventBatchSender, options: BufferOptions = {}) {
    this.send = send;
    this.flushIntervalMs = options.flushIntervalMs ?? EVENT_FLUSH_INTERVAL_MS;
    this.batchLimit = Math.min(options.batchLimit ?? EVENT_BATCH_LIMIT, EVENT_BATCH_LIMIT);
    this.now = options.now ?? (() => Date.now());
    this.onState = options.onState ?? null;
    this.timer = window.setInterval(() => {
      if (this.queue.length > 0) void this.flush();
    }, this.flushIntervalMs);
  }

  get state(): EventBufferState {
    return {
      queued: this.queue.length,
      sent: this.sent,
      accepted: this.accepted,
      duplicates: this.duplicates,
      failed: this.failed,
    };
  }

  /**
   * Records one transition. Repeating the same type within five seconds is the
   * same browser transition reported twice, so it is dropped instead of being
   * sent as a second incident occurrence.
   */
  record(type: AttemptEventType, payload?: Record<string, unknown>): boolean {
    if (this.stopped) return false;
    const at = this.now();
    if (type === this.lastType && at - this.lastRecordedAt < EVENT_DEDUPE_WINDOW_MS) return false;
    this.lastType = type;
    this.lastRecordedAt = at;
    this.queue.push({
      event_id: createEventId(),
      type,
      occurred_at: new Date(at).toISOString(),
      ...(payload ? { payload } : {}),
    });
    if (this.queue.length > EVENT_QUEUE_LIMIT) {
      this.queue.splice(0, this.queue.length - EVENT_QUEUE_LIMIT);
    }
    this.emit();
    return true;
  }

  /** Flushes at most one batch; safe to call from many event handlers. */
  async flush(): Promise<void> {
    if (this.stopped || this.flushing || this.queue.length === 0) return;
    this.flushing = true;
    const batch = this.queue.slice(0, this.batchLimit);
    try {
      const result = await this.send(batch);
      const sentIds = new Set(batch.map((event) => event.event_id));
      this.queue = this.queue.filter((event) => !sentIds.has(event.event_id));
      this.sent += batch.length;
      this.accepted += result?.accepted ?? batch.length;
      this.duplicates += result?.duplicates ?? 0;
    } catch {
      // Keep the batch queued; the next tick or the next reconnect retries it.
      this.failed += 1;
    } finally {
      this.flushing = false;
      this.emit();
    }
  }

  stop(): void {
    this.stopped = true;
    if (this.timer !== null) window.clearInterval(this.timer);
    this.timer = null;
    this.queue = [];
    this.emit();
  }

  private emit(): void {
    this.onState?.(this.state);
  }
}

/**
 * Subscribes the buffer to the browser transitions F3 reports. The listener set
 * is deliberately small: it never requests a permission and never captures
 * media.
 */
export function attachAttemptSignals(buffer: AttemptEventBuffer): () => void {
  const onVisibility = () => {
    // Record the transition first and flush immediately: the batch must contain
    // the event that triggered it.
    buffer.record(document.visibilityState === "hidden" ? "visibility_hidden" : "visibility_visible");
    void buffer.flush();
  };
  const onFullscreen = () => {
    buffer.record(document.fullscreenElement ? "fullscreen_enter" : "fullscreen_exit");
  };
  const onOnline = () => {
    buffer.record("network_restored");
    void buffer.flush();
  };
  const onOffline = () => {
    buffer.record("network_lost");
  };

  document.addEventListener("visibilitychange", onVisibility);
  document.addEventListener("fullscreenchange", onFullscreen);
  window.addEventListener("online", onOnline);
  window.addEventListener("offline", onOffline);

  return () => {
    document.removeEventListener("visibilitychange", onVisibility);
    document.removeEventListener("fullscreenchange", onFullscreen);
    window.removeEventListener("online", onOnline);
    window.removeEventListener("offline", onOffline);
  };
}
