/**
 * Digitization panel: reads one answer sheet by code, renders one editor per
 * item of the frozen variant mapping, and submits with a stable
 * Idempotency-Key.
 *
 * The paper sheet JSON does not include stems or option texts, so the screen
 * shows one input per item and the staff reads the wording from the printed
 * sheet. Choice options keep the frozen order and are labelled with the same
 * A/B/C letters the print document uses. Five types reuse the student answer
 * editors; fill_blank, matching and ordering use a typed JSON editor whose
 * response the server validates.
 *
 * A retry of the same body reuses the key; a correction after a success uses a
 * new key. The server grades with the same objective grader as the digital flow
 * and appends one audit event per entry.
 */

import { useId, useRef, useState } from "react";

import { AnswerEditor } from "../f2/student/answers";
import type { AnswerValue } from "../f2/student/answers";
import type { AttemptItem } from "../f2/student/client";
import { questionTypeLabel } from "../f2/teacher/client";
import {
  describeF5Error,
  newIdempotencyKey,
  readPaperSheet,
  submitPaperEntry,
} from "./client";
import type {
  PaperAnswerInput,
  PaperResult,
  PaperSheetDetail,
  VariantItem,
} from "./client";
import {
  AttemptStatusBadge,
  EmptyState,
  F5Alert,
  F5AlertParts,
  FormCard,
  LoadingBlock,
  Note,
  SectionHeading,
  StatusLine,
  optionLetters,
} from "./shared";
import { formatDateTime } from "./client";

const EDITOR_TYPES = new Set([
  "single_choice",
  "multiple_choice",
  "true_false",
  "short_answer",
  "numeric",
]);

const JSON_HINTS: Record<string, string> = {
  fill_blank: 'Completar espacios: {"blanks":{"id_espacio":"texto"}}',
  matching: 'Relacionar: {"pairs":{"id_izquierda":"id_derecha"}}',
  ordering: 'Ordenar: {"order":["id_1","id_2"]}',
};

function letterAt(index: number): string {
  const letters = optionLetters(index + 1);
  return letters[letters.length - 1];
}

function toAttemptItem(item: VariantItem): AttemptItem {
  const options =
    item.type === "single_choice" || item.type === "multiple_choice"
      ? item.options.map((option, index) => ({ id: option.id, text: letterAt(index) }))
      : [];
  return {
    item_id: item.item_id,
    position: item.position,
    type: item.type,
    stem: "",
    body: options.length > 0 ? { options } : {},
    points: item.max_points,
    max_points: item.max_points,
  };
}

function resultOutcomeLabel(outcome: string): string {
  if (outcome === "corrected") return "Corrección registrada";
  if (outcome === "created") return "Primera digitación registrada";
  return "Digitación registrada";
}

function ResultCard({
  detail,
  result,
}: {
  detail: PaperSheetDetail;
  result: PaperResult | null;
}) {
  const earned = result?.earned_points ?? detail.earned_points;
  const max = result?.max_points ?? detail.max_points;
  const score = result?.score ?? detail.score;
  const status = result?.status ?? detail.attempt_status;
  const auditNote =
    result?.audit_note ??
    (result
      ? `El servidor registró el evento de auditoría paper.entry (resultado «${result.outcome}», ${result.item_count} ${
          result.item_count === 1 ? "ítem" : "ítems"
        }).`
      : null);
  return (
    <Note tone="success">
      <div className="space-y-2">
        <p className="font-semibold">
          {result ? resultOutcomeLabel(result.outcome) : "Digitación registrada."}
        </p>
        <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[auto_minmax(0,1fr)]">
          <dt className="font-semibold">Estado del intento</dt>
          <dd>
            <AttemptStatusBadge status={status} />
          </dd>
          <dt className="font-semibold">Puntaje</dt>
          <dd className="font-mono">
            {earned === null || max === null ? "—" : `${earned} de ${max}`}
          </dd>
          <dt className="font-semibold">Nota</dt>
          <dd className="font-mono">{score ?? "—"}</dd>
          <dt className="font-semibold">Calificado</dt>
          <dd>{formatDateTime(result?.graded_at ?? null)}</dd>
        </dl>
        {auditNote ? (
          <p className="text-sm leading-relaxed">
            <strong>Nota de auditoría:</strong> {auditNote}
          </p>
        ) : null}
      </div>
    </Note>
  );
}

export function DigitizePanel({
  tenantId,
  canWrite,
}: {
  tenantId: string;
  canWrite: boolean;
}) {
  const codeId = useId();
  const codeHintId = useId();
  const [codeInput, setCodeInput] = useState("");
  const [detail, setDetail] = useState<PaperSheetDetail | null>(null);
  const [drafts, setDrafts] = useState<Record<string, AnswerValue>>({});
  const [typedResponses, setTypedResponses] = useState<Record<string, string>>({});
  const [lookupState, setLookupState] = useState<"idle" | "loading" | "error">("idle");
  const [lookupError, setLookupError] = useState<unknown>(null);
  const [result, setResult] = useState<PaperResult | null>(null);
  const [correction, setCorrection] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<unknown>(null);
  const [localError, setLocalError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const idempotencyKeyRef = useRef<string | null>(null);

  const items = detail?.variant
    ? [...detail.variant.items].sort((left, right) => left.position - right.position)
    : [];
  const attempted = detail !== null && detail.attempt_id !== null;
  const unassigned = detail !== null && detail.student_id === null;
  const editingDisabled =
    !canWrite || submitting || unassigned || (result !== null && !correction);
  const orderedLetters = optionLetters(Math.max(0, ...items.map((item) => item.options.length)));

  async function lookup(code: string) {
    const trimmed = code.trim();
    if (!trimmed) return;
    setLookupState("loading");
    setLookupError(null);
    setDetail(null);
    setResult(null);
    setDrafts({});
    setTypedResponses({});
    setCorrection(false);
    setSubmitError(null);
    setLocalError(null);
    setStatus(null);
    idempotencyKeyRef.current = null;
    try {
      const next = await readPaperSheet(tenantId, trimmed);
      setDetail(next);
      setLookupState("idle");
    } catch (caught) {
      setLookupError(caught);
      setLookupState("error");
    }
  }

  function buildAnswers(): PaperAnswerInput[] | null {
    const answers: PaperAnswerInput[] = [];
    for (const item of items) {
      if (EDITOR_TYPES.has(item.type)) {
        answers.push({ item_id: item.item_id, response: drafts[item.item_id] ?? {} });
        continue;
      }
      const raw = typedResponses[item.item_id]?.trim() ?? "";
      if (raw === "") {
        answers.push({ item_id: item.item_id, response: {} });
        continue;
      }
      try {
        answers.push({ item_id: item.item_id, response: JSON.parse(raw) });
      } catch {
        setLocalError(
          `La respuesta del ítem ${item.position + 1} no es JSON válido. Revisá el formato indicado.`,
        );
        return null;
      }
    }
    return answers;
  }

  async function handleSubmit() {
    if (!detail || !canWrite || detail.student_id === null) return;
    setLocalError(null);
    const answers = buildAnswers();
    if (!answers) return;
    const key = idempotencyKeyRef.current ?? newIdempotencyKey();
    idempotencyKeyRef.current = key;
    setSubmitting(true);
    setSubmitError(null);
    setStatus(null);
    try {
      const outcome = await submitPaperEntry(tenantId, detail.code, answers, key);
      setDetail(outcome.sheet);
      setResult(outcome.result);
      setCorrection(false);
      setStatus(
        outcome.result?.outcome === "corrected"
          ? "Se registró la corrección. La calificación anterior y el registro de la digitación previa se conservan en la auditoría."
          : "Se registró la primera digitación de la hoja.",
      );
      idempotencyKeyRef.current = null;
    } catch (caught) {
      // Keep the key: a retry of the same body must reuse it.
      setSubmitError(caught);
    } finally {
      setSubmitting(false);
    }
  }

  function startCorrection() {
    setCorrection(true);
    setSubmitError(null);
    setLocalError(null);
    setStatus(
      "Modo corrección: al enviar se incrementa la revisión de la respuesta y la calificación anterior queda en la auditoría.",
    );
  }

  return (
    <div className="space-y-6">
      <SectionHeading id="f5-digitize-heading" title="Digitación de respuestas en papel">
        Buscá la hoja por su código, cargá una respuesta por ítem y enviá. El servidor califica con
        la misma regla que el flujo digital, registra una revisión y deja un evento de auditoría. La
        digitación es una acción del personal: se hace después de la aplicación y no depende de la
        ventana en línea del estudiante. La pantalla nunca muestra claves de respuesta.
      </SectionHeading>

      <FormCard title="Buscar hoja por código">
        <div className="space-y-2">
          <label className="label" htmlFor={codeId}>
            Código de la hoja
          </label>
          <div className="flex flex-wrap gap-3">
            <input
              id={codeId}
              className="input w-full font-mono sm:max-w-xs"
              type="text"
              value={codeInput}
              autoComplete="off"
              spellCheck={false}
              aria-describedby={codeHintId}
              onChange={(event) => setCodeInput(event.target.value)}
            />
            <button
              type="button"
              className="btn min-h-11 motion-reduce:transition-none"
              disabled={lookupState === "loading" || codeInput.trim() === ""}
              onClick={() => void lookup(codeInput)}
            >
              {lookupState === "loading" ? "Buscando…" : "Buscar hoja"}
            </button>
          </div>
          <p id={codeHintId} className="label">
            El código está impreso en la hoja y no contiene datos personales. El estudiante se
            asocia en el sistema.
          </p>
        </div>
        {lookupState === "error" ? (
          <F5Alert error={lookupError} onRetry={() => void lookup(codeInput)} />
        ) : null}
      </FormCard>

      {lookupState === "loading" ? <LoadingBlock label="Cargando la hoja" /> : null}

      {detail ? (
        <>
          <section
            aria-labelledby="f5-sheet-detail-heading"
            className="card border border-base-300 bg-base-100"
          >
            <div className="card-body gap-3">
              <h3 id="f5-sheet-detail-heading" className="card-title text-lg">
                Hoja <code className="font-mono">{detail.code}</code>
              </h3>
              <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[auto_minmax(0,1fr)]">
                <dt className="font-semibold">Asignación</dt>
                <dd className="font-mono">{detail.assignment_code || detail.assignment_id}</dd>
                <dt className="font-semibold">Versión</dt>
                <dd>{detail.variant_label}</dd>
                <dt className="font-semibold">Estudiante</dt>
                <dd>
                  {detail.student_name ??
                    (detail.student_id ? detail.student_id : "Sin estudiante asociado")}
                </dd>
                <dt className="font-semibold">Estado del intento</dt>
                <dd>
                  <AttemptStatusBadge status={detail.attempt_status} />
                </dd>
              </dl>
              {detail.student_id === null ? (
                <Note tone="warning">
                  Esta hoja no tiene un estudiante asociado. Asignalo desde la pestaña Impresión
                  antes de digitar: sin estudiante no se puede registrar la nota.
                </Note>
              ) : null}
              {detail.variant === null ? (
                <Note tone="warning">
                  No se pudo cargar el mapeo congelado de la versión. Actualizá la hoja o pedí
                  soporte antes de digitar.
                </Note>
              ) : null}
            </div>
          </section>

          {attempted ? (
            <Note tone="warning">
              <strong>Corregir agrega una revisión nueva.</strong> La calificación anterior y el
              registro de la digitación previa se conservan en la auditoría; no se borra el
              historial. Mientras la corrección parcial no esté habilitada en el servidor, la hoja
              se vuelve a digitar completa; cuando llegue, solo las respuestas modificadas generarán
              una revisión nueva.
            </Note>
          ) : null}

          {result ? <ResultCard detail={detail} result={result} /> : null}

          <FormCard title="Respuestas de la hoja">
            {detail.variant === null ? (
              <EmptyState>
                No hay ítems para mostrar porque el mapeo de la versión no está disponible.
              </EmptyState>
            ) : items.length === 0 ? (
              <EmptyState>El servidor no informó ítems para esta versión.</EmptyState>
            ) : (
              <fieldset className="space-y-6" disabled={editingDisabled}>
                <legend className="mb-2 text-base font-semibold">
                  Una respuesta por ítem, en el orden congelado de la versión
                </legend>
                <p className="text-sm leading-relaxed text-base-content/70">
                  Leé el enunciado en la hoja impresa. Las opciones se identifican con la letra que
                  aparece impresa: {orderedLetters.join(", ")}.
                </p>
                {items.map((item) => {
                  const textInputId = `f5-digitize-typed-${item.item_id}`;
                  return (
                    <section
                      key={item.item_id}
                      aria-labelledby={`f5-digitize-item-${item.item_id}`}
                      className="space-y-3 rounded-box border border-base-300 p-4"
                    >
                      <header className="space-y-1">
                        <h4
                          id={`f5-digitize-item-${item.item_id}`}
                          className="font-semibold leading-relaxed"
                        >
                          Ítem {item.position + 1} · {questionTypeLabel(item.type)} ·{" "}
                          {item.max_points} pts
                        </h4>
                        <p className="text-sm leading-relaxed text-base-content/70">
                          {item.type === "single_choice" || item.type === "multiple_choice"
                            ? "Elegí las letras que correspondan a las opciones impresas."
                            : "Leé el enunciado en la hoja impresa y escribí la respuesta."}
                        </p>
                      </header>
                      {EDITOR_TYPES.has(item.type) ? (
                        <AnswerEditor
                          item={toAttemptItem(item)}
                          value={drafts[item.item_id]}
                          onChange={(next) =>
                            setDrafts((current) => ({ ...current, [item.item_id]: next }))
                          }
                        />
                      ) : (
                        <div className="space-y-2">
                          <label className="label" htmlFor={textInputId}>
                            Respuesta en JSON
                          </label>
                          <textarea
                            id={textInputId}
                            className="textarea w-full font-mono text-sm"
                            rows={3}
                            value={typedResponses[item.item_id] ?? ""}
                            placeholder={JSON_HINTS[item.type] ?? "{}"}
                            spellCheck={false}
                            onChange={(event) =>
                              setTypedResponses((current) => ({
                                ...current,
                                [item.item_id]: event.target.value,
                              }))
                            }
                          />
                          <p className="label">
                            {JSON_HINTS[item.type] ??
                              "El servidor valida la forma; si no estás seguro, consultá con soporte."}
                          </p>
                        </div>
                      )}
                    </section>
                  );
                })}
              </fieldset>
            )}

            {!canWrite ? (
              <Note>
                Tu rol es de solo lectura: solo docencia puede registrar o corregir la digitación.
              </Note>
            ) : null}

            {localError ? (
              <div role="alert" className="alert alert-error alert-soft">
                <p>{localError}</p>
              </div>
            ) : null}

            <div className="flex flex-wrap gap-3">
              {result !== null && !correction ? (
                <button
                  type="button"
                  className="btn btn-outline min-h-11 motion-reduce:transition-none"
                  disabled={!canWrite}
                  onClick={startCorrection}
                >
                  Corregir digitación
                </button>
              ) : (
                <button
                  type="button"
                  className="btn btn-primary min-h-11 motion-reduce:transition-none"
                  disabled={!canWrite || submitting || unassigned || items.length === 0}
                  onClick={() => void handleSubmit()}
                >
                  {submitting
                    ? "Enviando…"
                    : correction
                      ? "Guardar corrección"
                      : "Registrar digitación"}
                </button>
              )}
              {correction ? (
                <button
                  type="button"
                  className="btn btn-ghost min-h-11 motion-reduce:transition-none"
                  disabled={submitting}
                  onClick={() => {
                    setCorrection(false);
                    setSubmitError(null);
                    setLocalError(null);
                    setStatus("Corrección cancelada. No se envió ningún cambio.");
                  }}
                >
                  Cancelar corrección
                </button>
              ) : null}
            </div>

            {submitError ? (
              <F5AlertParts
                parts={describeF5Error(submitError)}
                onRetry={() => void handleSubmit()}
              />
            ) : null}
            {status ? <StatusLine>{status}</StatusLine> : null}
          </FormCard>
        </>
      ) : null}
    </div>
  );
}
