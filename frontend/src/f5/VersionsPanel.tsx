/**
 * Versions panel: creates A/B variants and shows each frozen mapping.
 *
 * The mapping is read-only: a variant stores item order and option order
 * derived from a server seed. Creating variants never changes the published
 * exam version, so the panel says so explicitly.
 */

import { useId, useState } from "react";

import type { Assignment } from "../f2/teacher/client";
import { questionTypeLabel } from "../f2/teacher/client";
import { createVariants } from "./client";
import type { Variant, VariantItem } from "./client";
import { EmptyState, F5Alert, FormCard, Note, SectionHeading, optionLetters } from "./shared";

function optionOrderText(item: VariantItem): string {
  if (item.options.length === 0) return "—";
  const letters = optionLetters(item.options.length);
  return item.options
    .map((option, index) => `${letters[index]}. ${option.text}`)
    .join(" · ");
}

function VariantMapping({ variant }: { variant: Variant }) {
  const headingId = `f5-variant-${variant.id}`;
  const items = [...variant.items].sort((left, right) => left.position - right.position);
  return (
    <section
      aria-labelledby={headingId}
      className="card border border-base-300 bg-base-100"
    >
      <div className="card-body gap-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 id={headingId} className="card-title text-lg">
            Versión {variant.label}
          </h3>
          <span className="badge badge-soft badge-primary">
            {items.length} {items.length === 1 ? "ítem" : "ítems"}
          </span>
        </div>
        <p className="text-sm leading-relaxed text-base-content/70">
          Mapeo congelado: imprimir dos veces esta versión produce el mismo orden de ítems y de
          opciones, y la corrección usa ese mismo orden.
        </p>
        {items.length === 0 ? (
          <EmptyState>El servidor no informó ítems para esta versión.</EmptyState>
        ) : (
          <div className="overflow-x-auto">
            <table className="table table-zebra">
              <caption className="sr-only">
                Mapeo congelado de la versión {variant.label}
              </caption>
              <thead>
                <tr>
                  <th scope="col">Posición</th>
                  <th scope="col">Tipo</th>
                  <th scope="col">Puntos</th>
                  <th scope="col">Orden de opciones</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr key={`${variant.id}-${item.item_id}`}>
                    <td className="font-mono">{item.position + 1}</td>
                    <td>{questionTypeLabel(item.type)}</td>
                    <td className="font-mono">{item.max_points}</td>
                    <td className="min-w-48 break-words">{optionOrderText(item)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}

export function VersionsPanel({
  tenantId,
  assignment,
  canWrite,
  variants,
  onCreated,
}: {
  tenantId: string;
  assignment: Assignment | null;
  canWrite: boolean;
  variants: Variant[];
  onCreated: (variants: Variant[]) => void;
}) {
  const labelsId = useId();
  const hintId = useId();
  const errorId = useId();
  const [labels, setLabels] = useState("A, B");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [localError, setLocalError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);

  function parseLabels(): string[] | null {
    const parts = labels
      .split(",")
      .map((label) => label.trim())
      .filter((label) => label !== "");
    if (parts.length === 0) {
      setLocalError("Escribí al menos una etiqueta de versión, por ejemplo A, B.");
      return null;
    }
    if (parts.length > 4) {
      setLocalError("Podés crear hasta cuatro versiones por envío.");
      return null;
    }
    if (new Set(parts).size !== parts.length) {
      setLocalError("Las etiquetas de las versiones deben ser distintas.");
      return null;
    }
    if (parts.some((label) => !/^[A-Z]{1,8}$/.test(label))) {
      setLocalError("Cada etiqueta usa de una a ocho letras mayúsculas, sin espacios.");
      return null;
    }
    setLocalError(null);
    return parts;
  }

  async function handleCreate() {
    if (!assignment) return;
    const parsed = parseLabels();
    if (!parsed) return;
    setBusy(true);
    setError(null);
    setStatus(null);
    try {
      const created = await createVariants(tenantId, assignment.id, parsed);
      onCreated(created);
      setStatus(
        `Se ${created.length === 1 ? "creó 1 versión" : `crearon ${created.length} versiones`} para la asignación. La versión publicada no cambió.`,
      );
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  if (!assignment) {
    return (
      <EmptyState>
        Elegí una asignación publicada en la barra superior para crear y revisar sus versiones.
      </EmptyState>
    );
  }

  return (
    <div className="space-y-6">
      <SectionHeading id="f5-versions-heading" title="Versiones A/B">
        Cada versión es un mapeo congelado de ítems y de opciones. Crear versiones no modifica la
        versión publicada del examen ni los intentos existentes.
      </SectionHeading>

      <FormCard title="Crear versiones">
        <div className="space-y-2">
          <label className="label" htmlFor={labelsId}>
            Etiquetas separadas por coma
          </label>
          <input
            id={labelsId}
            className="input w-full"
            type="text"
            value={labels}
            autoComplete="off"
            aria-describedby={`${hintId} ${localError ? errorId : ""}`.trim()}
            aria-invalid={localError ? true : undefined}
            disabled={!canWrite || busy}
            onChange={(event) => setLabels(event.target.value)}
          />
          <p id={hintId} className="label">
            Hasta cuatro etiquetas distintas, cada una de una a ocho letras mayúsculas. El servidor
            deriva el orden congelado de cada versión.
          </p>
          {localError ? (
            <p id={errorId} className="text-sm font-semibold text-error">
              {localError}
            </p>
          ) : null}
        </div>

        {!canWrite ? (
          <Note>
            Tu rol es de solo lectura: podés revisar el mapeo, pero solo docencia crea versiones.
          </Note>
        ) : null}

        <div className="card-actions">
          <button
            type="button"
            className="btn btn-primary min-h-11 motion-reduce:transition-none"
            disabled={!canWrite || busy}
            onClick={() => void handleCreate()}
          >
            {busy ? "Creando versiones…" : "Crear versiones"}
          </button>
        </div>

        {error ? <F5Alert error={error} /> : null}
        {status ? <Note tone="success">{status}</Note> : null}
      </FormCard>

      {variants.length === 0 ? (
        <EmptyState>
          Esta asignación todavía no tiene versiones. Creá A y B para imprimir hojas distintas con
          el mismo contenido.
        </EmptyState>
      ) : (
        <div className="space-y-4">
          {variants.map((variant) => (
            <VariantMapping key={variant.id} variant={variant} />
          ))}
        </div>
      )}
    </div>
  );
}
