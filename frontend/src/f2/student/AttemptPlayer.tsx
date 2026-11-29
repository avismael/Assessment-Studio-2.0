/**
 * One-question-at-a-time player with progress, remaining navigation and a
 * server-derived countdown.
 */

import { useEffect, useId, useRef, useState } from "react";
import type { ReactNode } from "react";

import { AnswerEditor, QuestionStem, isAnswered } from "./answers";
import type { AnswerDraft, AnswerValue } from "./answers";
import type { AttemptView } from "./client";
import { PausePanel } from "./support";

const WARNING_WINDOW_MS = 5 * 60 * 1000;

function formatRemaining(milliseconds: number): string {
  const totalSeconds = Math.max(0, Math.floor(milliseconds / 1000));
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  const paddedMinutes = String(minutes).padStart(2, "0");
  const paddedSeconds = String(seconds).padStart(2, "0");
  return hours > 0 ? `${hours}:${paddedMinutes}:${paddedSeconds}` : `${paddedMinutes}:${paddedSeconds}`;
}

function Countdown({
  deadlineAt,
  serverNow,
}: {
  deadlineAt: string;
  serverNow: () => number;
}) {
  const [now, setNow] = useState(() => serverNow());

  useEffect(() => {
    const timer = window.setInterval(() => setNow(serverNow()), 1000);
    return () => window.clearInterval(timer);
  }, [serverNow]);

  const deadline = Date.parse(deadlineAt);
  const remaining = Number.isFinite(deadline) ? Math.max(0, deadline - now) : 0;
  const clock = formatRemaining(remaining);

  return (
    <div className="space-y-3">
      <p className="text-sm font-semibold">Tiempo restante</p>
      <p
        role="timer"
        aria-live="off"
        aria-label={`Tiempo restante: ${clock}`}
        className="font-mono text-3xl font-bold tabular-nums"
      >
        {clock}
      </p>
      <p className="text-sm leading-relaxed">
        El servidor decide el plazo; tu reloj no lo extiende.
      </p>
      {remaining <= WARNING_WINDOW_MS ? (
        <div role="status" className="alert alert-warning alert-soft text-sm">
          <p>
            {remaining === 0
              ? "El plazo del servidor ya venció. Todavía podés entregar; el servidor decide si la entrega entra."
              : "Quedan menos de 5 minutos. Guardá tus últimas respuestas y prepará la entrega."}
          </p>
        </div>
      ) : null}
    </div>
  );
}

function formatPoints(value: string): string {
  const numeric = Number(value);
  return Number.isFinite(numeric) ? numeric.toFixed(2) : value;
}

interface AttemptPlayerProps {
  attempt: AttemptView;
  drafts: Record<string, AnswerDraft>;
  onAnswer: (itemId: string, response: AnswerValue) => void;
  serverNow: () => number;
  /** Effective deadline from the support endpoint when it is available. */
  deadlineAt: string;
  sync: ReactNode;
  notice: string | null;
  banner: ReactNode;
  submitDisabled: boolean;
  submitBusy: boolean;
  onSubmitRequest: () => void;
  /** Server pause state; the player swaps the question for the pause panel. */
  paused: boolean;
  pausedAt: string | null;
  pendingCount: number;
  extraAttempts: number;
  supportBusy: boolean;
  onCheckState: () => void;
}

export function AttemptPlayer({
  attempt,
  drafts,
  onAnswer,
  serverNow,
  deadlineAt,
  sync,
  notice,
  banner,
  submitDisabled,
  submitBusy,
  onSubmitRequest,
  paused,
  pausedAt,
  pendingCount,
  extraAttempts,
  supportBusy,
  onCheckState,
}: AttemptPlayerProps) {
  const [index, setIndex] = useState(0);
  const headingId = useId();
  const questionRef = useRef<HTMLHeadingElement>(null);
  const total = attempt.items.length;
  const current = attempt.items[Math.min(index, Math.max(0, total - 1))];

  useEffect(() => {
    questionRef.current?.focus();
  }, [index]);

  if (!current) {
    return (
      <div role="alert" className="alert alert-error">
        <p>Esta evaluación no tiene preguntas disponibles. Avisá a tu docente.</p>
      </div>
    );
  }

  const answeredCount = attempt.items.filter((item) =>
    isAnswered(item, drafts[item.item_id]),
  ).length;
  const remainingCount = total - answeredCount;

  return (
    <div className="space-y-4">
      <div className="grid gap-4 rounded-box border border-base-300 bg-base-100 p-4 sm:grid-cols-[auto_minmax(0,1fr)] sm:items-start sm:gap-8">
        {paused ? (
          <div className="space-y-1">
            <p className="text-sm font-semibold">Tiempo restante</p>
            <p className="text-xl font-bold">Detenido por la pausa</p>
            <p className="text-sm leading-relaxed">
              El servidor corre el plazo cuando se reanude el intento.
            </p>
          </div>
        ) : (
          <Countdown deadlineAt={deadlineAt} serverNow={serverNow} />
        )}
        <div className="space-y-2">
          {extraAttempts > 0 ? (
            <p>
              <span className="badge badge-info">Intento adicional autorizado</span>
            </p>
          ) : null}
          {sync}
          {notice ? (
            <p role="status" aria-live="polite" className="text-sm leading-relaxed">
              {notice}
            </p>
          ) : null}
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_19rem] lg:items-start">
        <div className="space-y-4">
          {banner}
          {paused ? (
            <PausePanel
              pausedAt={pausedAt}
              deadlineAt={deadlineAt}
              pendingCount={pendingCount}
              extraAttempts={extraAttempts}
              busy={supportBusy}
              onCheckState={onCheckState}
            />
          ) : (
            <section aria-labelledby={headingId} className="card border border-base-300 bg-base-100">
              <div className="card-body gap-5">
                <div className="flex flex-wrap items-center gap-3 text-sm">
                  <span className="badge badge-outline">
                    Pregunta {index + 1} de {total}
                  </span>
                  <span>Puntos: {formatPoints(current.max_points)}</span>
                </div>
                <h2
                  id={headingId}
                  ref={questionRef}
                  tabIndex={-1}
                  className="text-xl font-semibold leading-snug whitespace-pre-line"
                >
                  <QuestionStem item={current} />
                </h2>
                <AnswerEditor
                  item={current}
                  value={drafts[current.item_id]?.response}
                  onChange={(response) => onAnswer(current.item_id, response)}
                />
              </div>
            </section>
          )}

          {/*
            Submit stays reachable while the attempt is paused: the server accepts
            a paused submission and the local drafts are never dropped.
          */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            {paused ? null : (
              <button
                type="button"
                className="btn min-h-11"
                disabled={index === 0}
                onClick={() => setIndex((previous) => Math.max(0, previous - 1))}
              >
                Anterior
              </button>
            )}
            <div className="flex flex-wrap gap-2">
              {paused ? null : (
                <button
                  type="button"
                  className="btn min-h-11"
                  disabled={index === total - 1}
                  onClick={() => setIndex((previous) => Math.min(total - 1, previous + 1))}
                >
                  Siguiente
                </button>
              )}
              <button
                type="button"
                className="btn btn-primary min-h-11"
                disabled={submitDisabled || submitBusy}
                onClick={onSubmitRequest}
              >
                {submitBusy ? "Entregando…" : "Entregar evaluación"}
              </button>
            </div>
          </div>
        </div>

        <nav
          aria-label="Preguntas de la evaluación"
          className="card border border-base-300 bg-base-100"
        >
          <div className="card-body gap-3">
            <h2 className="card-title text-base">Progreso</h2>
            <p className="text-sm">
              {answeredCount} de {total} respondidas. Te quedan {remainingCount} sin responder.
            </p>
            <ol className="menu w-full gap-1 bg-transparent p-0">
              {attempt.items.map((item, position) => {
                const answered = isAnswered(item, drafts[item.item_id]);
                const isCurrent = position === index;
                return (
                  <li key={item.item_id}>
                    <button
                      type="button"
                      aria-current={isCurrent ? "true" : undefined}
                      onClick={() => setIndex(position)}
                      className={`min-h-11 flex-wrap gap-2${isCurrent ? " font-semibold" : ""}`}
                    >
                      <span className="me-auto">Pregunta {position + 1}</span>
                      {isCurrent ? <span className="badge badge-sm">Actual</span> : null}
                      <span
                        className={`badge badge-sm ${answered ? "badge-success" : "badge-ghost"}`}
                      >
                        {answered ? "Respondida" : "Sin responder"}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ol>
          </div>
        </nav>
      </div>
    </div>
  );
}
