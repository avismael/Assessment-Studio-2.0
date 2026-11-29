/**
 * Student portal: access, attempt player, autosave, offline queue, deadline,
 * submit and receipt.
 *
 * This screen has no staff session and no tenant switcher. It keeps the access
 * CSRF token in memory, persists pending answers in IndexedDB and never stores
 * PINs, NIE, tokens or answer keys in browser storage.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { AttemptEventBuffer, attachAttemptSignals } from "../../f3/events";
import type { EventBufferState } from "../../f3/events";
import { SYNTHETIC_WARNING } from "../../demo";
import { AccessForm } from "./AccessForm";
import type { AccessValues } from "./AccessForm";
import { AttemptPlayer } from "./AttemptPlayer";
import { FrameNotice } from "./FrameNotice";
import { asAnswerValue, isAnswered } from "./answers";
import type { AnswerDraft, AnswerValue } from "./answers";
import {
  ACCESS_SESSION_SECONDS,
  StudentClient,
  isStudentApiError,
  studentErrorMessage,
} from "./client";
import type { AccessGrant, AttemptSupport, AttemptView, Receipt } from "./client";
import { ReceiptPanel, SyncIndicator } from "./panels";
import type { SyncState } from "./panels";
import { OfflineNotice } from "./OfflineNotice";
import { CapabilityPreflight } from "./preflight";
import { MessageInbox, SignalsNote } from "./support";
import {
  clearAttempt,
  deletePendingIfLatest,
  listPending,
  putPending,
  readLocalSeq,
} from "./queue";

const SAVE_DELAY_MS = 400;
const CONFLICT_RETRY_MS = 3000;
const RETRY_BASE_MS = 2000;
const RETRY_MAX_MS = 30000;
const CLOCK_SKEW_LIMIT_MS = 24 * 60 * 60 * 1000;
/** The support state is polled while the attempt is open and the tab is visible. */
const SUPPORT_POLL_MS = 15000;

const emptyEventState: EventBufferState = {
  queued: 0,
  sent: 0,
  accepted: 0,
  duplicates: 0,
  failed: 0,
};

function createIdempotencyKey(): string {
  const cryptoApi = globalThis.crypto;
  if (typeof cryptoApi?.randomUUID === "function") return cryptoApi.randomUUID();
  if (typeof cryptoApi?.getRandomValues === "function") {
    const bytes = new Uint8Array(16);
    cryptoApi.getRandomValues(bytes);
    return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  }
  return `attempt-${Date.now().toString(36)}-${Math.floor(Math.random() * 1e9).toString(36)}`;
}

function answerRevision(view: AttemptView, itemId: string): number {
  const answer = view.answers.find((entry) => entry.item_id === itemId);
  return answer ? answer.revision : 0;
}

function StudentPortalBody() {
  const clientRef = useRef<StudentClient | null>(null);
  clientRef.current ??= new StudentClient();
  const client = clientRef.current;

  const [grant, setGrant] = useState<AccessGrant | null>(null);
  const [identity, setIdentity] = useState<AccessValues | null>(null);
  const [accessError, setAccessError] = useState<string | null>(null);
  const [accessBusy, setAccessBusy] = useState(false);
  const [starting, setStarting] = useState(false);

  const [attempt, setAttempt] = useState<AttemptView | null>(null);
  const [drafts, setDrafts] = useState<Record<string, AnswerDraft>>({});
  const [pendingCount, setPendingCount] = useState(0);
  const [inFlight, setInFlight] = useState(0);
  const [connectionLost, setConnectionLost] = useState(() => !navigator.onLine);
  const [retryTick, setRetryTick] = useState(0);
  const [sessionExpired, setSessionExpired] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [support, setSupport] = useState<AttemptSupport | null>(null);
  const [supportBusy, setSupportBusy] = useState(false);
  const [supportError, setSupportError] = useState<string | null>(null);
  const [ackBusyId, setAckBusyId] = useState<string | null>(null);
  const [eventState, setEventState] = useState<EventBufferState>(emptyEventState);

  const [expiredReason, setExpiredReason] = useState<"save" | "submit" | null>(null);
  const [expiredMessage, setExpiredMessage] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitState, setSubmitState] = useState<"idle" | "working">("idle");
  const [receipt, setReceipt] = useState<Receipt | null>(null);

  const draftsRef = useRef<Record<string, AnswerDraft>>({});
  const attemptRef = useRef<AttemptView | null>(null);
  const pendingRef = useRef<Map<string, number>>(new Map());
  const seqRef = useRef(0);
  const saveTimers = useRef<Map<string, number>>(new Map());
  const savingRef = useRef<Set<string>>(new Set());
  const conflictItemsRef = useRef<Set<string>>(new Set());
  const sessionExpiredRef = useRef(false);
  const refreshingRef = useRef(false);
  const skewRef = useRef(0);
  const submitKeyRef = useRef<string | null>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const supportRef = useRef<AttemptSupport | null>(null);
  const supportSeqRef = useRef(0);
  const eventsRef = useRef<AttemptEventBuffer | null>(null);
  const eventAttemptRef = useRef<string | null>(null);
  const detachSignalsRef = useRef<(() => void) | null>(null);

  const serverNow = useCallback(() => Date.now() + skewRef.current, []);

  const flushQueueRef = useRef<() => Promise<void>>(async () => undefined);
  const resyncRef = useRef<() => Promise<void>>(async () => undefined);
  const refreshSupportRef = useRef<() => Promise<void>>(async () => undefined);

  function setDraftsState(next: Record<string, AnswerDraft>) {
    draftsRef.current = next;
    setDrafts(next);
  }

  function updateDraft(itemId: string, patch: Partial<AnswerDraft>) {
    const previous = draftsRef.current[itemId];
    if (!previous) return;
    setDraftsState({ ...draftsRef.current, [itemId]: { ...previous, ...patch } });
  }

  function setAttemptState(next: AttemptView | null) {
    attemptRef.current = next;
    setAttempt(next);
    if (next === null) submitKeyRef.current = null;
  }

  function setSupportState(next: AttemptSupport | null) {
    supportRef.current = next;
    setSupport(next);
  }

  function isPaused(): boolean {
    return supportRef.current?.paused === true;
  }

  /**
   * Reads the additive support state (pause, extra attempts, deadline, inbox).
   * Only the newest read may apply: a slow poll must never overwrite a newer
   * pause/resume answer. Failures stay silent except for an expired session: a
   * missing support read must never interrupt answering.
   */
  async function refreshSupport(): Promise<void> {
    const view = attemptRef.current;
    if (!view || sessionExpiredRef.current) return;
    const seq = supportSeqRef.current + 1;
    supportSeqRef.current = seq;
    try {
      const next = await client.readSupport(view.attempt_id);
      if (seq !== supportSeqRef.current) return;
      setSupportState(next);
      if (!next.paused && pendingRef.current.size > 0) void flushQueueRef.current();
    } catch (caught) {
      if (
        isStudentApiError(caught) &&
        (caught.code === "invalid_session" || caught.code === "missing_csrf")
      ) {
        expireSession();
      }
    }
  }

  async function checkState() {
    setSupportBusy(true);
    try {
      // `syncFromServer` also refreshes the support state and flushes the queue
      // when the attempt is no longer paused.
      await syncFromServer();
      if (pendingRef.current.size > 0 && !isPaused()) await flushQueueRef.current();
    } finally {
      setSupportBusy(false);
    }
  }

  async function acknowledgeMessage(messageId: string) {
    const view = attemptRef.current;
    if (!view || ackBusyId !== null) return;
    setAckBusyId(messageId);
    setSupportError(null);
    try {
      await client.ackMessage(view.attempt_id, messageId);
      await refreshSupport();
    } catch (caught) {
      if (
        isStudentApiError(caught) &&
        (caught.code === "invalid_session" || caught.code === "missing_csrf")
      ) {
        expireSession();
      } else {
        setSupportError(studentErrorMessage(caught));
      }
    } finally {
      setAckBusyId(null);
    }
  }

  function observeServerTime(value: string) {
    const server = Date.parse(value);
    if (!Number.isFinite(server)) return;
    const skew = server - Date.now();
    if (Math.abs(skew) <= CLOCK_SKEW_LIMIT_MS) skewRef.current = skew;
  }

  function observeAccessClock(expiresAt: string) {
    const serverExpiry = Date.parse(expiresAt);
    if (!Number.isFinite(serverExpiry)) return;
    const skew = serverExpiry - ACCESS_SESSION_SECONDS * 1000 - Date.now();
    if (Math.abs(skew) <= CLOCK_SKEW_LIMIT_MS) skewRef.current = skew;
  }

  function resetRetry() {
    setRetryTick(0);
  }

  function scheduleRetry() {
    if (sessionExpiredRef.current) return;
    if (attemptRef.current?.status !== "active") return;
    setRetryTick((previous) => previous + 1);
  }

  function expireSession() {
    sessionExpiredRef.current = true;
    setSessionExpired(true);
    resetRetry();
    setNotice("Tu sesión de acceso venció. Las respuestas guardadas se conservan.");
  }

  function markExpired(reason: "save" | "submit", message: string) {
    setExpiredReason(reason);
    setExpiredMessage(message);
    resetRetry();
    const previous = attemptRef.current;
    if (previous !== null) {
      const next: AttemptView = { ...previous, status: "expired" };
      attemptRef.current = next;
      setAttempt(next);
    }
  }

  function applyAttemptView(view: AttemptView, pending: Awaited<ReturnType<typeof listPending>> | null) {
    if (pending !== null) {
      for (const entry of pending) {
        pendingRef.current.set(entry.itemId, entry.localSeq);
        seqRef.current = Math.max(seqRef.current, entry.localSeq);
      }
    }
    const previousAttemptId = attemptRef.current?.attempt_id ?? null;
    if (previousAttemptId !== null && previousAttemptId !== view.attempt_id) {
      submitKeyRef.current = null;
      // Answers queued for a different attempt stay in IndexedDB untouched, but
      // they no longer belong to the active attempt's queue.
      const activeItems = new Set(view.items.map((item) => item.item_id));
      for (const itemId of Array.from(pendingRef.current.keys())) {
        if (!activeItems.has(itemId)) pendingRef.current.delete(itemId);
      }
    }
    const next: Record<string, AnswerDraft> = {};
    for (const item of view.items) {
      const revision = answerRevision(view, item.item_id);
      const localSeq = pendingRef.current.get(item.item_id);
      const queuedEntry = pending?.find((entry) => entry.itemId === item.item_id);
      const existing = draftsRef.current[item.item_id];
      if (localSeq !== undefined && existing) {
        next[item.item_id] = { ...existing, serverRevision: revision, state: "queued" };
      } else if (localSeq !== undefined && queuedEntry) {
        next[item.item_id] = {
          response: asAnswerValue(queuedEntry.response),
          serverRevision: revision,
          localSeq,
          state: "queued",
        };
      } else {
        const answer = view.answers.find((entry) => entry.item_id === item.item_id);
        next[item.item_id] = {
          response: answer ? asAnswerValue(answer.response) : {},
          serverRevision: answer ? answer.revision : 0,
          localSeq: 0,
          state: "saved",
        };
      }
    }
    setDraftsState(next);
    setAttemptState(view);
    setPendingCount(pendingRef.current.size);
  }

  async function loadAttempt(view: AttemptView) {
    let pending: Awaited<ReturnType<typeof listPending>> | null = null;
    try {
      pending = await listPending(view.attempt_id);
    } catch {
      pending = null;
    }
    try {
      seqRef.current = Math.max(seqRef.current, await readLocalSeq());
    } catch {
      // The in-memory counter still increases monotonically for this tab.
    }
    applyAttemptView(view, pending);
    void refreshSupport();
    void flushQueue();
  }

  function handleAnswer(itemId: string, response: AnswerValue) {
    const view = attemptRef.current;
    if (!view || view.status !== "active") return;
    seqRef.current += 1;
    const localSeq = seqRef.current;
    const previous = draftsRef.current[itemId];
    const serverRevision = previous?.serverRevision ?? 0;
    const next: Record<string, AnswerDraft> = {
      ...draftsRef.current,
      [itemId]: { response, serverRevision, localSeq, state: "queued" },
    };
    setDraftsState(next);
    pendingRef.current.set(itemId, localSeq);
    setPendingCount(pendingRef.current.size);
    setSubmitError(null);
    void putPending({
      attemptId: view.attempt_id,
      itemId,
      response,
      expectedRevision: serverRevision,
      localSeq,
      updatedAt: Date.now(),
    }).catch(() => undefined);
    // A paused attempt rejects saves with 409 `attempt_paused`; the answer stays
    // queued in IndexedDB and is sent when the attempt is resumed.
    if (!isPaused()) scheduleSave(itemId, SAVE_DELAY_MS);
  }

  function scheduleSave(itemId: string, delay: number) {
    const existing = saveTimers.current.get(itemId);
    if (existing !== undefined) window.clearTimeout(existing);
    const timer = window.setTimeout(() => {
      saveTimers.current.delete(itemId);
      void saveItem(itemId);
    }, delay);
    saveTimers.current.set(itemId, timer);
  }

  function handleSaveFailure(itemId: string, caught: unknown) {
    if (!isStudentApiError(caught)) {
      setError("No pudimos guardar esa respuesta. Reintentá.");
      scheduleRetry();
      return;
    }
    switch (caught.code) {
      case "revision_conflict":
        conflictItemsRef.current.add(itemId);
        setNotice("Tu respuesta quedó guardada localmente y está pendiente de sincronizar.");
        void recoverConflict(itemId);
        break;
      case "invalid_session":
      case "missing_csrf":
        expireSession();
        break;
      case "attempt_expired":
        markExpired(
          "save",
          "El plazo del servidor venció y el intento quedó cerrado. Tus respuestas guardadas se conservan.",
        );
        break;
      case "attempt_closed":
        markExpired(
          "save",
          "Este intento ya no está activo. Tus respuestas guardadas se conservan.",
        );
        break;
      case "attempt_paused":
        setNotice(
          "La evaluación está en pausa. Tu respuesta queda guardada en este dispositivo y se envía al reanudar.",
        );
        void refreshSupport();
        break;
      case "network_error":
        setConnectionLost(true);
        eventsRef.current?.record("heartbeat_missed");
        scheduleRetry();
        break;
      default:
        if (caught.status >= 500) {
          scheduleRetry();
        } else {
          setError(studentErrorMessage(caught));
        }
    }
  }

  async function saveItem(itemId: string): Promise<void> {
    const view = attemptRef.current;
    const draft = draftsRef.current[itemId];
    if (!view || !draft || view.status !== "active") return;
    if (sessionExpiredRef.current) return;
    if (isPaused()) return;
    if (!pendingRef.current.has(itemId)) return;
    if (!navigator.onLine) {
      setConnectionLost(true);
      scheduleRetry();
      return;
    }
    if (savingRef.current.has(itemId)) {
      scheduleSave(itemId, 150);
      return;
    }
    const sentSeq = draft.localSeq;
    savingRef.current.add(itemId);
    setInFlight((count) => count + 1);
    setConnectionLost(false);
    try {
      const saved = await client.saveAnswer(
        view.attempt_id,
        itemId,
        draft.response,
        draft.serverRevision,
      );
      observeServerTime(saved.server_received_at);
      const latest = draftsRef.current[itemId];
      if (latest && latest.localSeq === sentSeq) {
        updateDraft(itemId, { serverRevision: saved.revision, state: "saved" });
        try {
          await deletePendingIfLatest(view.attempt_id, itemId, sentSeq);
        } catch {
          // The queued record stays; the next flush sends it again.
        }
        pendingRef.current.delete(itemId);
        setPendingCount(pendingRef.current.size);
        if (conflictItemsRef.current.delete(itemId)) {
          setNotice("Tu respuesta pendiente se sincronizó con el servidor.");
        }
        if (pendingRef.current.size === 0) resetRetry();
      } else {
        // A newer local edit arrived while this request was in flight: keep it
        // queued, carry the confirmed revision forward and send it again.
        const newer = draftsRef.current[itemId];
        if (newer) updateDraft(itemId, { serverRevision: saved.revision });
        scheduleSave(itemId, 0);
      }
    } catch (caught) {
      handleSaveFailure(itemId, caught);
    } finally {
      savingRef.current.delete(itemId);
      setInFlight((count) => Math.max(0, count - 1));
    }
  }

  function noteClosedAttempt(status: string) {
    setExpiredReason((previous) => previous ?? "save");
    setExpiredMessage(
      (previous) =>
        previous ??
        (status === "expired"
          ? "El plazo del servidor venció y el intento quedó cerrado. Tus respuestas guardadas se conservan."
          : "Este intento ya está cerrado en el servidor. Tus respuestas guardadas en este dispositivo se conservan."),
    );
    resetRetry();
  }

  async function recoverConflict(itemId: string) {
    const view = attemptRef.current;
    if (!view) return;
    try {
      const fresh = await client.readAttempt(view.attempt_id);
      applyServerState(fresh);
      if (fresh.status !== "active") {
        noteClosedAttempt(fresh.status);
        return;
      }
      if (pendingRef.current.has(itemId)) scheduleSave(itemId, CONFLICT_RETRY_MS);
    } catch (caught) {
      if (isStudentApiError(caught) && caught.code === "invalid_session") {
        expireSession();
      } else if (isStudentApiError(caught) && caught.code === "network_error") {
        setConnectionLost(true);
        scheduleRetry();
      } else {
        scheduleRetry();
      }
    }
  }

  function applyServerState(fresh: AttemptView) {
    const next: Record<string, AnswerDraft> = { ...draftsRef.current };
    for (const item of fresh.items) {
      const revision = answerRevision(fresh, item.item_id);
      const draft = next[item.item_id];
      if (pendingRef.current.has(item.item_id)) {
        // Never overwrite the newest local answer with the server copy.
        if (draft) next[item.item_id] = { ...draft, serverRevision: revision, state: "queued" };
      } else {
        const answer = fresh.answers.find((entry) => entry.item_id === item.item_id);
        next[item.item_id] = {
          response: answer ? asAnswerValue(answer.response) : {},
          serverRevision: answer ? answer.revision : 0,
          localSeq: draft?.localSeq ?? 0,
          state: "saved",
        };
      }
    }
    setDraftsState(next);
    setAttemptState(fresh);
  }

  async function syncFromServer(): Promise<void> {
    const view = attemptRef.current;
    if (!view || sessionExpiredRef.current || refreshingRef.current) return;
    refreshingRef.current = true;
    try {
      const fresh = await client.readAttempt(view.attempt_id);
      applyServerState(fresh);
      await refreshSupport();
      if (fresh.status !== "active") noteClosedAttempt(fresh.status);
    } catch (caught) {
      if (
        isStudentApiError(caught) &&
        (caught.code === "invalid_session" || caught.code === "missing_csrf")
      ) {
        expireSession();
      } else if (isStudentApiError(caught) && caught.code === "network_error") {
        setConnectionLost(true);
      }
    } finally {
      refreshingRef.current = false;
    }
  }

  async function resyncAndFlush(): Promise<void> {
    await syncFromServer();
    await flushQueue();
  }

  async function flushQueue(): Promise<void> {
    const view = attemptRef.current;
    if (!view || view.status !== "active" || sessionExpiredRef.current) return;
    if (isPaused()) return;
    if (!navigator.onLine) {
      setConnectionLost(true);
      return;
    }
    for (const itemId of Array.from(pendingRef.current.keys())) {
      if (sessionExpiredRef.current) return;
      await saveItem(itemId);
    }
    if (pendingRef.current.size > 0 && !sessionExpiredRef.current) scheduleRetry();
  }

  async function handleAccess(values: AccessValues) {
    setAccessBusy(true);
    setAccessError(null);
    const normalized: AccessValues = {
      tenantSlug: values.tenantSlug.trim(),
      assignmentCode: values.assignmentCode.trim(),
      nie: values.nie.trim(),
      pin: values.pin,
    };
    try {
      const nextGrant = await client.access({
        tenant_slug: normalized.tenantSlug,
        assignment_code: normalized.assignmentCode,
        nie: normalized.nie,
        pin: normalized.pin,
      });
      observeAccessClock(nextGrant.expires_at);
      sessionExpiredRef.current = false;
      setSessionExpired(false);
      conflictItemsRef.current.clear();
      setIdentity(normalized);
      setGrant(nextGrant);
      setDraftsState({});
      pendingRef.current.clear();
      setPendingCount(0);
      setExpiredReason(null);
      setExpiredMessage(null);
      setSubmitError(null);
      setError(null);
      setNotice(null);
      setAttemptState(null);
      supportSeqRef.current += 1;
      setSupportState(null);
      setEventState(emptyEventState);
    } catch (caught) {
      setAccessError(studentErrorMessage(caught));
    } finally {
      setAccessBusy(false);
    }
  }

  async function beginAttempt(recovery: boolean) {
    setStarting(true);
    setError(null);
    try {
      const view = await client.startAttempt();
      setExpiredReason(null);
      setExpiredMessage(null);
      setSubmitError(null);
      await loadAttempt(view);
    } catch (caught) {
      if (isStudentApiError(caught) && caught.code === "invalid_session") {
        expireSession();
        if (recovery) setAccessError(studentErrorMessage(caught));
      } else if (recovery) {
        setAccessError(studentErrorMessage(caught));
      } else {
        setError(studentErrorMessage(caught));
      }
    } finally {
      setStarting(false);
    }
  }

  async function handleReentry(pin: string) {
    if (!identity) return;
    setAccessBusy(true);
    setAccessError(null);
    try {
      const nextGrant = await client.access({
        tenant_slug: identity.tenantSlug,
        assignment_code: identity.assignmentCode,
        nie: identity.nie,
        pin,
      });
      observeAccessClock(nextGrant.expires_at);
      sessionExpiredRef.current = false;
      setSessionExpired(false);
      setGrant(nextGrant);
      setNotice(null);
      await beginAttempt(true);
    } catch (caught) {
      setAccessError(studentErrorMessage(caught));
    } finally {
      setAccessBusy(false);
    }
  }

  async function handleSubmit() {
    const view = attemptRef.current;
    if (!view) return;
    dialogRef.current?.close();
    setSubmitState("working");
    setSubmitError(null);
    try {
      await flushQueue();
      if (pendingRef.current.size > 0) {
        await new Promise((resolve) => window.setTimeout(resolve, 300));
        await flushQueue();
      }
      if (pendingRef.current.size > 0) {
        setSubmitError(
          "Todavía hay respuestas sin sincronizar. Conectate a internet y reintentá la entrega.",
        );
        return;
      }
      submitKeyRef.current ??= createIdempotencyKey();
      const key = submitKeyRef.current;
      const nextReceipt = await client.submit(view.attempt_id, key);
      try {
        await clearAttempt(view.attempt_id);
      } catch {
        // The receipt already arrived; stale local records are harmless.
      }
      pendingRef.current.clear();
      setPendingCount(0);
      setAttemptState(null);
      setExpiredReason(null);
      setExpiredMessage(null);
      setReceipt(nextReceipt);
    } catch (caught) {
      if (isStudentApiError(caught)) {
        if (caught.code === "attempt_expired") {
          setSubmitError(
            "El plazo ya había pasado y la entrega no se registró. Tus respuestas quedaron guardadas y tu docente puede revisar una contingencia.",
          );
          markExpired(
            "submit",
            "El intento quedó cerrado porque el plazo del servidor venció. Tus respuestas guardadas se conservan.",
          );
        } else if (caught.code === "invalid_session" || caught.code === "missing_csrf") {
          expireSession();
          setSubmitError(
            "Tu sesión de acceso venció. Ingresá tu PIN de nuevo para entregar; tus respuestas se conservan.",
          );
        } else {
          setSubmitError(
            "No pudimos registrar la entrega. Tus respuestas siguen guardadas; reintentá.",
          );
          if (caught.code === "network_error") setConnectionLost(true);
        }
      } else {
        setSubmitError(
          "No pudimos registrar la entrega. Tus respuestas siguen guardadas; reintentá.",
        );
      }
    } finally {
      setSubmitState("idle");
    }
  }

  useEffect(() => {
    flushQueueRef.current = flushQueue;
    resyncRef.current = resyncAndFlush;
    refreshSupportRef.current = refreshSupport;
  });

  useEffect(() => {
    let active = true;
    void readLocalSeq()
      .then((seq) => {
        if (!active) return;
        seqRef.current = Math.max(seqRef.current, seq);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    function handleOnline() {
      setConnectionLost(false);
      void resyncRef.current();
    }
    function handleOffline() {
      setConnectionLost(true);
    }
    function handleVisibility() {
      if (document.visibilityState === "visible") void resyncRef.current();
    }
    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    document.addEventListener("visibilitychange", handleVisibility);
    return () => {
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, []);

  // One technical-signal buffer per attempt. It is replaced when the attempt
  // changes and stopped when the attempt leaves the active state.
  useEffect(() => {
    const attemptId = attempt?.attempt_id;
    const active = attempt?.status === "active";
    if (!attemptId || !active) {
      detachSignalsRef.current?.();
      detachSignalsRef.current = null;
      eventsRef.current?.stop();
      eventsRef.current = null;
      eventAttemptRef.current = null;
      return;
    }
    if (eventAttemptRef.current === attemptId) return;
    detachSignalsRef.current?.();
    eventsRef.current?.stop();
    const buffer = new AttemptEventBuffer(
      async (batch) => {
        try {
          return await client.postEvents(attemptId, batch);
        } catch (caught) {
          // A closed or expired attempt will never accept more signals: stop the
          // buffer instead of retrying a request that cannot succeed.
          if (
            isStudentApiError(caught) &&
            (caught.code === "attempt_closed" || caught.code === "attempt_expired")
          ) {
            buffer.stop();
          }
          throw caught;
        }
      },
      { onState: setEventState },
    );
    eventsRef.current = buffer;
    eventAttemptRef.current = attemptId;
    detachSignalsRef.current = attachAttemptSignals(buffer);
    return () => {
      detachSignalsRef.current?.();
      detachSignalsRef.current = null;
    };
  }, [attempt?.attempt_id, attempt?.status, client]);

  // Polls the additive support state while the attempt is open and the tab is
  // visible, so a resume is noticed without the student reloading the page.
  useEffect(() => {
    if (attempt?.status !== "active") return;
    const timer = window.setInterval(() => {
      if (document.visibilityState !== "visible") return;
      void refreshSupportRef.current();
    }, SUPPORT_POLL_MS);
    return () => window.clearInterval(timer);
  }, [attempt?.attempt_id, attempt?.status]);

  useEffect(() => {
    if (retryTick === 0 || pendingCount === 0 || sessionExpired) return;
    if (attempt?.status !== "active") return;
    if (support?.paused) return;
    const delay = Math.min(RETRY_MAX_MS, RETRY_BASE_MS * 2 ** Math.min(retryTick - 1, 5));
    const timer = window.setTimeout(() => {
      void flushQueueRef.current();
      setRetryTick((previous) => previous + 1);
    }, delay);
    return () => window.clearTimeout(timer);
  }, [retryTick, pendingCount, sessionExpired, attempt?.status, support?.paused]);

  useEffect(() => {
    const timers = saveTimers.current;
    return () => {
      for (const timer of timers.values()) window.clearTimeout(timer);
      timers.clear();
    };
  }, []);

  const syncState: SyncState = sessionExpired
    ? "needs_access"
    : attempt !== null && attempt.status !== "active"
      ? "closed"
      : support?.paused === true
        ? "paused"
        : connectionLost
          ? "offline"
          : inFlight > 0
            ? "saving"
            : pendingCount > 0
              ? "retrying"
              : "saved";

  if (receipt) {
    return <ReceiptPanel receipt={receipt} />;
  }

  if (!grant || !identity) {
    return (
      <AccessForm
        mode="access"
        retained={null}
        busy={accessBusy}
        error={accessError}
        onSubmit={(values) => void handleAccess(values)}
      />
    );
  }

  if (!attempt) {
    return (
      <div className="space-y-4">
        {sessionExpired ? (
          <AccessForm
            mode="pin"
            retained={{
              tenantSlug: identity.tenantSlug,
              assignmentCode: identity.assignmentCode,
              nie: identity.nie,
            }}
            busy={accessBusy}
            error={accessError}
            onSubmit={(values) => void handleReentry(values.pin)}
          />
        ) : null}
        <section aria-labelledby="ready-heading" className="mx-auto max-w-2xl">
          <div className="card border border-base-300 bg-base-100">
            <div className="card-body gap-5">
              <div className="alert alert-warning alert-soft text-sm">
                <p>{SYNTHETIC_WARNING}</p>
              </div>
              <h1 id="ready-heading" className="text-3xl font-bold tracking-tight">
                Hola, {grant.first_name} {grant.last_name}
              </h1>
              <p className="max-w-prose leading-relaxed">
                Tu docente te asignó esta evaluación. Revisá que la ventana coincida con lo que te
                indicaron.
              </p>
              <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 text-sm">
                <dt className="font-semibold">Código</dt>
                <dd className="break-words font-mono">{identity.assignmentCode}</dd>
                <dt className="font-semibold">Ventana</dt>
                <dd className="break-words">
                  Desde {new Date(grant.starts_at).toLocaleString("es-SV")} hasta{" "}
                  {new Date(grant.ends_at).toLocaleString("es-SV")}
                </dd>
              </dl>
              {error ? (
                <div role="alert" className="alert alert-error alert-soft">
                  <p>{error}</p>
                </div>
              ) : null}
              <button
                type="button"
                className="btn btn-primary min-h-11"
                disabled={starting || sessionExpired}
                onClick={() => void beginAttempt(false)}
              >
                {starting ? "Preparando…" : "Comenzar o reanudar la evaluación"}
              </button>
              <div className="space-y-2 border-t border-base-300 pt-4 text-sm leading-relaxed">
                <p>
                  El servidor controla el tiempo y cierra la entrega. Tu docente puede pausar el
                  intento; mientras dure la pausa, el plazo no corre y tus respuestas se conservan.
                </p>
                <p>
                  La sesión de acceso dura 30 minutos. Si vence, ingresás tu PIN otra vez y
                  continuás el mismo intento sin perder tus respuestas.
                </p>
              </div>
            </div>
          </div>
        </section>
        <div className="mx-auto max-w-2xl">
          <CapabilityPreflight />
        </div>
      </div>
    );
  }

  const answeredCount = attempt.items.filter((item) =>
    isAnswered(item, drafts[item.item_id]),
  ).length;
  const unansweredCount = attempt.items.length - answeredCount;
  // The support endpoint owns the effective deadline: a resume shifts it, so the
  // countdown must follow the polled value rather than the stale attempt payload.
  const effectiveDeadline = support?.deadline_at ?? attempt.deadline_at;

  return (
    <div className="space-y-4">
      {sessionExpired ? (
        <AccessForm
          mode="pin"
          retained={{
            tenantSlug: identity.tenantSlug,
            assignmentCode: identity.assignmentCode,
            nie: identity.nie,
          }}
          busy={accessBusy}
          error={accessError}
          onSubmit={(values) => void handleReentry(values.pin)}
        />
      ) : null}

      <AttemptPlayer
        attempt={attempt}
        drafts={drafts}
        onAnswer={handleAnswer}
        serverNow={serverNow}
        deadlineAt={effectiveDeadline}
        sync={<SyncIndicator state={syncState} queued={pendingCount} />}
        notice={notice}
        banner={
          expiredMessage ? (
            <div role="alert" className="alert alert-warning">
              <p>{expiredMessage}</p>
            </div>
          ) : null
        }
        submitDisabled={attempt.status !== "active" || sessionExpired}
        submitBusy={submitState === "working"}
        onSubmitRequest={() => {
          setSubmitError(null);
          if (dialogRef.current && !dialogRef.current.open) dialogRef.current.showModal();
        }}
        paused={support?.paused === true}
        pausedAt={support?.paused_at ?? null}
        pendingCount={pendingCount}
        extraAttempts={support?.extra_attempts ?? 0}
        supportBusy={supportBusy}
        onCheckState={() => void checkState()}
      />

      {support && support.messages.length > 0 ? (
        <MessageInbox
          messages={support.messages}
          busyId={ackBusyId}
          error={supportError}
          onAcknowledge={(messageId) => void acknowledgeMessage(messageId)}
        />
      ) : null}

      <SignalsNote state={eventState} />

      {submitError ? (
        <div role="alert" className="alert alert-error alert-soft">
          <p className="break-words">{submitError}</p>
          {expiredReason !== "submit" ? (
            <button
              type="button"
              className="btn btn-sm min-h-11"
              disabled={submitState === "working"}
              onClick={() => void handleSubmit()}
            >
              Reintentar entrega
            </button>
          ) : null}
        </div>
      ) : null}

      <dialog
        ref={dialogRef}
        className="modal"
        aria-labelledby="confirm-submit-title"
        aria-describedby="confirm-submit-note"
      >
        <div className="modal-box space-y-4">
          <h2 id="confirm-submit-title" className="text-lg font-bold">
            ¿Entregar la evaluación?
          </h2>
          <p id="confirm-submit-note">
            Después de entregar no vas a poder editar tus respuestas.
          </p>
          <p className="text-sm">
            Respondidas: {answeredCount} de {attempt.items.length}. Sin responder: {unansweredCount}.
          </p>
          <div className="modal-action">
            <button
              type="button"
              className="btn min-h-11"
              onClick={() => dialogRef.current?.close()}
            >
              Volver a revisar
            </button>
            <button
              type="button"
              className="btn btn-primary min-h-11"
              onClick={() => void handleSubmit()}
            >
              Sí, entregar
            </button>
          </div>
        </div>
        <form method="dialog" className="modal-backdrop">
          <button>Cerrar</button>
        </form>
      </dialog>
    </div>
  );
}

/**
 * The frame notice wraps every portal state (access form, attempt and receipt)
 * so an embedded tab always sees the T14 guidance. It never blocks the portal.
 */
export function StudentPortal() {
  return (
    <>
      <FrameNotice />
      <OfflineNotice />
      <StudentPortalBody />
    </>
  );
}
