/**
 * F6 review material: a new draft assessment from the hard items of the current
 * analytics view.
 *
 * The request names item ids only. The server references the question versions,
 * copies no answer key, and never publishes the draft: the teacher decides what
 * to reuse afterwards.
 */

import { useState } from "react";

import type { Assignment } from "../f2/teacher/client";
import { createReviewDraft, formatRate, questionTypeLabel } from "./client";
import type { AnalyticsItem, AnalyticsView, ReviewDraft } from "./client";
import { EmptyState, F6Alert, Note, Panel, StatusLine } from "./shared";

const HARD_DIFFICULTY = 0.65;
const HARD_CORRECT_RATE = 0.35;

/** A hard item is flagged by the backend or falls under the reference threshold. */
export function isHardItem(item: AnalyticsItem): boolean {
  if (item.flags.includes("hard") || item.flags.includes("difficult")) return true;
  if (item.correct_rate !== null && item.correct_rate <= HARD_CORRECT_RATE) return true;
  return item.difficulty !== null && item.difficulty >= HARD_DIFFICULTY;
}

interface ReviewPanelProps {
  tenantId: string;
  assignment: Assignment;
  analytics: AnalyticsView | null;
  /** The review-draft endpoint requires the owning `teacher` role. */
  canCreate: boolean;
}

export function ReviewPanel({ tenantId, assignment, analytics, canCreate }: ReviewPanelProps) {
  const [selected, setSelected] = useState<string[]>([]);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [failure, setFailure] = useState<unknown>(null);
  const [draft, setDraft] = useState<ReviewDraft | null>(null);
  const [draftItems, setDraftItems] = useState<AnalyticsItem[]>([]);

  const hardItems = (analytics?.items ?? []).filter(isHardItem);
  const ready = canCreate && selected.length > 0 && confirmed && !busy;

  function toggle(itemId: string) {
    setSelected((current) =>
      current.includes(itemId)
        ? current.filter((entry) => entry !== itemId)
        : [...current, itemId],
    );
    setStatus(null);
  }

  async function create() {
    if (!ready) return;
    setBusy(true);
    setStatus(null);
    setFailure(null);
    setDraft(null);
    setDraftItems([]);
    const chosenItems = hardItems.filter((item) => selected.includes(item.item_id));
    const itemIds = chosenItems.map((item) => item.item_id);
    try {
      const created = await createReviewDraft(tenantId, assignment.id, itemIds);
      setDraft(created);
      setDraftItems(chosenItems);
      setStatus("Borrador de repaso creado.");
      setSelected([]);
      setConfirmed(false);
    } catch (caught) {
      setFailure(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 id="f6-review-title" className="text-2xl font-bold tracking-tight">
          Repaso de ítems difíciles
        </h2>
        <p className="mt-2 max-w-prose text-sm leading-relaxed text-base-content/70">
          Elegí los ítems difíciles de la analítica y creá una evaluación borrador nueva. El borrador
          referencia las versiones de los ítems; no se copian claves de respuesta y nada se publica
          automáticamente.
        </p>
      </div>

      {failure ? <F6Alert error={failure} /> : null}
      {status ? <StatusLine>{status}</StatusLine> : null}

      <Panel
        id="f6-review-items"
        title="Ítems difíciles de esta vista"
        description="Se marcan los ítems con bandera del servidor o con acierto de 35 % o menos. La decisión de reutilizarlos es del docente."
      >
        {analytics === null ? (
          <EmptyState>
            Calculá primero la analítica de una asignación para ver sus ítems difíciles.
          </EmptyState>
        ) : hardItems.length === 0 ? (
          <EmptyState>
            No hay ítems difíciles en esta vista. Revisá la política del intento oficial o el período.
          </EmptyState>
        ) : (
          <fieldset className="space-y-2">
            <legend className="sr-only">Ítems difíciles para el borrador de repaso</legend>
            {hardItems.map((item) => {
              const rate = formatRate(item.correct_rate);
              return (
                <label
                  key={item.item_id}
                  className="flex flex-wrap items-center gap-3 rounded-box border border-base-300 p-3"
                >
                  <input
                    type="checkbox"
                    className="checkbox"
                    checked={selected.includes(item.item_id)}
                    onChange={() => toggle(item.item_id)}
                  />
                  <span className="font-semibold">
                    Ítem {item.position + 1} · {questionTypeLabel(item.type)}
                  </span>
                  <span className="text-sm text-base-content/70">
                    {rate === null ? "Acierto no calculable" : `Acierto ${rate}`} · respondidas{" "}
                    {item.answered}
                  </span>
                  {item.flags.length > 0 ? (
                    <span className="badge badge-outline whitespace-nowrap">
                      {item.flags.join(" · ")}
                    </span>
                  ) : null}
                </label>
              );
            })}
          </fieldset>
        )}

        {hardItems.length > 0 && canCreate ? (
          <>
            <label className="label cursor-pointer justify-start gap-2">
              <input
                type="checkbox"
                className="checkbox"
                checked={confirmed}
                onChange={(event) => setConfirmed(event.target.checked)}
              />
              <span className="label-text">
                Entiendo que se crea un borrador nuevo y no se publica nada
              </span>
            </label>

            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                className="btn btn-primary min-h-11 motion-reduce:transition-none"
                disabled={!ready}
                onClick={() => void create()}
              >
                Crear borrador de repaso
              </button>
              <span className="text-sm text-base-content/70">
                {selected.length === 0
                  ? "Elegí al menos un ítem."
                  : `${selected.length} ítem(s) elegido(s).`}
              </span>
            </div>
          </>
        ) : null}

        {!canCreate ? (
          <Note>
            <strong>Sólo lectura.</strong> Crear material de repaso requiere el rol docente autor de
            la asignación; tu cuenta puede revisar la analítica y el borrador resultante.
          </Note>
        ) : null}
      </Panel>

      {draft ? (
        <section
          role="region"
          aria-label="Borrador de repaso"
          className="card border border-base-300 bg-base-100"
        >
          <div className="card-body gap-3">
            <h3 className="card-title text-lg">Borrador creado</h3>
            <p>
              Borrador <strong>{draft.id}</strong> · estado <strong>Borrador (no publicado)</strong>{" "}
              · {draft.item_count} ítem(s) de la versión actual.
            </p>
            {draftItems.length > 0 ? (
              <div className="space-y-1">
                <p className="text-sm font-semibold">Ítems referenciados por su versión:</p>
                <ul className="list-disc space-y-1 ps-6 text-sm">
                  {draftItems.map((item) => (
                    <li key={item.item_id}>
                      Ítem {item.position + 1} · {questionTypeLabel(item.type)}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
            <Note tone="warning">
              El borrador referencia las versiones de los ítems elegidos y no incluye claves de
              respuesta. No se publicó nada: queda como borrador para que el docente decida qué
              reutilizar.
            </Note>
          </div>
        </section>
      ) : null}
    </div>
  );
}
