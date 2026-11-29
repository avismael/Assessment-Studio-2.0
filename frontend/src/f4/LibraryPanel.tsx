/**
 * Curated content library (MED-01 / ADR-014).
 *
 * Mirrors the real backend in `backend/app/library/api.py`: a flat item view
 * (`status`, no nested payload, no title, no attribution), create/update bodies
 * with the question content, curator-only review, and an import that returns the
 * created question/version. Where the backend has no attribution string, the UI
 * derives one from `source` and the item id instead of inventing a field.
 */

import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import type { Session, Subject } from "../api";
import {
  BLOOM_OPTIONS,
  QUESTION_TYPE_OPTIONS,
  bloomLabel,
  formatDateTime,
  questionTypeLabel,
} from "../f2/teacher/client";
import {
  approveLibraryItem,
  createLibraryItem,
  describeAiError,
  importLibraryItem,
  listLibrary,
  pointsText,
  rejectLibraryItem,
  shortId,
  submitLibraryItem,
  updateLibraryItem,
} from "./client";
import type {
  LibraryCreateInput,
  LibraryContentInput,
  LibraryItem,
  LibraryUpdateInput,
} from "./client";
import {
  AiAlert,
  EmptyState,
  FormCard,
  LibraryStatusBadge,
  LoadingBlock,
  Note,
  SectionHeading,
  StatusLine,
} from "./shared";

const MAX_TAGS = 10;
const MAX_TAG = 32;

const LICENSE_OPTIONS = [
  "CC BY 4.0",
  "CC BY-SA 4.0",
  "Dominio público",
  "Uso institucional",
] as const;

/** The form owns the subject; the parent splits it for create vs update. */
type LibraryDraft = LibraryContentInput & { subject_id: string };

function normalizePoints(value: string): string | null {
  const text = value.trim().replace(",", ".");
  if (!/^\d+(?:\.\d{1,2})?$/.test(text)) return null;
  const amount = Number(text);
  if (!Number.isFinite(amount) || amount <= 0 || amount > 100) return null;
  const [whole, decimals = ""] = text.split(".");
  return `${whole}.${(decimals + "00").slice(0, 2)}`;
}

function parseTags(value: string): string[] {
  const tags: string[] = [];
  for (const raw of value.split(",")) {
    const tag = raw.trim();
    if (!tag) continue;
    if (tag.length > MAX_TAG) {
      throw new Error(`Cada etiqueta admite hasta ${MAX_TAG} caracteres.`);
    }
    if (!tags.includes(tag)) tags.push(tag);
  }
  if (tags.length > MAX_TAGS) {
    throw new Error(`Usá hasta ${MAX_TAGS} etiquetas por ítem.`);
  }
  return tags;
}

function parseObject(text: string, label: string): Record<string, unknown> {
  if (!text.trim()) return {};
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    throw new Error(`${label} debe ser JSON válido.`);
  }
  if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
    throw new Error(`${label} debe ser un objeto JSON.`);
  }
  return parsed as Record<string, unknown>;
}

function jsonText(value: unknown, fallback: string): string {
  if (value === undefined || value === null) return fallback;
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return fallback;
  }
}

function defaultAnswerKey(type: string): string {
  return type === "true_false" ? '{\n  "correct": true\n}' : "{}";
}

function defaultBody(): string {
  return "{}";
}

/** Short, human reference for controls; the stem is the only real title. */
function itemRef(item: LibraryItem): string {
  const stem = item.stem.trim();
  return stem.length > 60 ? `${stem.slice(0, 60)}…` : stem;
}

/** Derived attribution: the backend stores no `attribution` field. */
export function derivedAttribution(item: LibraryItem): string {
  const source = item.source?.trim() || "Sin fuente";
  return `${source} · ítem ${shortId(item.id)}`;
}

function toUpdateInput(draft: LibraryDraft): LibraryUpdateInput {
  return {
    type: draft.type,
    stem: draft.stem,
    body: draft.body,
    answer_key: draft.answer_key,
    points: draft.points,
    bloom: draft.bloom,
    difficulty: draft.difficulty,
    tags: draft.tags,
    license: draft.license,
    alt_text: draft.alt_text,
    source: draft.source,
  };
}

function LibraryForm({
  initial,
  mode,
  subjects,
  submitLabel,
  onSubmit,
  onCancel,
}: {
  initial: LibraryItem | null;
  mode: "create" | "edit";
  subjects: Subject[];
  submitLabel: string;
  onSubmit: (draft: LibraryDraft) => Promise<void>;
  onCancel: () => void;
}) {
  const [subjectId, setSubjectId] = useState(initial?.subject_id ?? subjects[0]?.id ?? "");
  const [type, setType] = useState(initial?.type ?? "true_false");
  const [stem, setStem] = useState(initial?.stem ?? "");
  const [points, setPoints] = useState(pointsText(initial?.points ?? "1.00"));
  const [bloom, setBloom] = useState(initial?.bloom ?? "understand");
  const [difficulty, setDifficulty] = useState(String(initial?.difficulty ?? 3));
  const [tags, setTags] = useState((initial?.tags ?? []).join(", "));
  const [bodyText, setBodyText] = useState(jsonText(initial?.body, defaultBody()));
  const [answerKeyText, setAnswerKeyText] = useState(
    jsonText(initial?.answer_key, defaultAnswerKey(type)),
  );
  const [license, setLicense] = useState(initial?.license ?? LICENSE_OPTIONS[0]);
  const [altText, setAltText] = useState(initial?.alt_text ?? "");
  const [source, setSource] = useState(initial?.source ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);

    const trimmedStem = stem.trim();
    if (!trimmedStem) {
      setError("El enunciado es obligatorio.");
      return;
    }
    if (!subjectId) {
      setError("Elegí una materia.");
      return;
    }
    const normalizedPoints = normalizePoints(points);
    if (normalizedPoints === null) {
      setError("Los puntos deben ser un decimal mayor que 0 y hasta 100.");
      return;
    }
    const parsedDifficulty = Number(difficulty);
    if (!Number.isInteger(parsedDifficulty) || parsedDifficulty < 1 || parsedDifficulty > 5) {
      setError("La dificultad debe ser un entero entre 1 y 5.");
      return;
    }
    if (!license.trim()) {
      setError("La licencia es obligatoria.");
      return;
    }

    let parsedTags: string[];
    let body: Record<string, unknown>;
    let answerKey: Record<string, unknown>;
    try {
      parsedTags = parseTags(tags);
      body = parseObject(bodyText, "El cuerpo de la pregunta");
      answerKey = parseObject(answerKeyText, "La clave de respuestas");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Revisá el contenido y el JSON.");
      return;
    }

    const draft: LibraryDraft = {
      subject_id: subjectId,
      type,
      stem: trimmedStem,
      body,
      answer_key: answerKey,
      points: normalizedPoints,
      bloom,
      difficulty: parsedDifficulty,
      tags: parsedTags,
      license: license.trim(),
      alt_text: altText.trim() || null,
      source: source.trim() || null,
    };

    setBusy(true);
    try {
      await onSubmit(draft);
    } catch (caught) {
      setError(describeAiError(caught).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label htmlFor="library-subject" className="label">
            Materia
          </label>
          {mode === "edit" ? (
            <>
              <input
                id="library-subject"
                className="input min-h-11 w-full"
                value={
                  subjects.find((subject) => subject.id === subjectId)?.name ?? subjectId
                }
                readOnly
                aria-describedby="library-subject-hint"
              />
              <p id="library-subject-hint" className="label">
                La materia no cambia al editar un borrador.
              </p>
            </>
          ) : (
            <select
              id="library-subject"
              className="select min-h-11 w-full"
              value={subjectId}
              onChange={(event) => setSubjectId(event.target.value)}
            >
              {subjects.length === 0 ? (
                <option value="">Sin materias disponibles</option>
              ) : null}
              {subjects.map((subject) => (
                <option key={subject.id} value={subject.id}>
                  {subject.name} ({subject.code})
                </option>
              ))}
            </select>
          )}
        </div>
        <div>
          <label htmlFor="library-type" className="label">
            Tipo de pregunta
          </label>
          <select
            id="library-type"
            className="select min-h-11 w-full"
            value={type}
            onChange={(event) => {
              const next = event.target.value;
              setType(next);
              if (mode === "create") {
                setBodyText(defaultBody());
                setAnswerKeyText(defaultAnswerKey(next));
              }
            }}
          >
            {QUESTION_TYPE_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div>
        <label htmlFor="library-stem" className="label">
          Enunciado
        </label>
        <textarea
          id="library-stem"
          className="textarea min-h-20 w-full"
          value={stem}
          maxLength={2000}
          onChange={(event) => setStem(event.target.value)}
        />
        <p className="label">Hasta 2000 caracteres. Se usa como título del ítem en la lista.</p>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <div>
          <label htmlFor="library-points" className="label">
            Puntos
          </label>
          <input
            id="library-points"
            className="input min-h-11 w-full"
            inputMode="decimal"
            value={points}
            onChange={(event) => setPoints(event.target.value)}
          />
        </div>
        <div>
          <label htmlFor="library-bloom" className="label">
            Nivel de Bloom
          </label>
          <select
            id="library-bloom"
            className="select min-h-11 w-full"
            value={bloom}
            onChange={(event) => setBloom(event.target.value)}
          >
            {BLOOM_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="library-difficulty" className="label">
            Dificultad
          </label>
          <select
            id="library-difficulty"
            className="select min-h-11 w-full"
            value={difficulty}
            onChange={(event) => setDifficulty(event.target.value)}
          >
            {[1, 2, 3, 4, 5].map((level) => (
              <option key={level} value={String(level)}>
                {level} de 5
              </option>
            ))}
          </select>
        </div>
      </div>

      <div>
        <label htmlFor="library-tags" className="label">
          Etiquetas
        </label>
        <input
          id="library-tags"
          className="input min-h-11 w-full"
          value={tags}
          maxLength={500}
          onChange={(event) => setTags(event.target.value)}
          placeholder="fracciones, repaso"
        />
        <p className="label">Separadas por coma; hasta 10 y 32 caracteres por etiqueta.</p>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div>
          <label htmlFor="library-body" className="label">
            Cuerpo de la pregunta (JSON)
          </label>
          <textarea
            id="library-body"
            className="textarea min-h-28 w-full font-mono text-sm"
            value={bodyText}
            spellCheck={false}
            onChange={(event) => setBodyText(event.target.value)}
            aria-describedby="library-body-hint"
          />
          <p id="library-body-hint" className="label">
            Obligatorio. Verdadero/falso usa {"{}"}; los demás tipos completan opciones o pares.
          </p>
        </div>
        <div>
          <label htmlFor="library-answer-key" className="label">
            Clave de respuestas (JSON)
          </label>
          <textarea
            id="library-answer-key"
            className="textarea min-h-28 w-full font-mono text-sm"
            value={answerKeyText}
            spellCheck={false}
            onChange={(event) => setAnswerKeyText(event.target.value)}
            aria-describedby="library-answer-key-hint"
          />
          <p id="library-answer-key-hint" className="label">
            Obligatoria. Solo la ven el autor y curaduría.
          </p>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label htmlFor="library-license" className="label">
            Licencia
          </label>
          <select
            id="library-license"
            className="select min-h-11 w-full"
            value={license}
            onChange={(event) => setLicense(event.target.value)}
          >
            {LICENSE_OPTIONS.map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="library-alt" className="label">
            Texto alternativo
          </label>
          <input
            id="library-alt"
            className="input min-h-11 w-full"
            value={altText}
            maxLength={500}
            onChange={(event) => setAltText(event.target.value)}
            aria-describedby="library-alt-hint"
          />
          <p id="library-alt-hint" className="label">
            Las imágenes y su carga llegarán con la fase de almacenamiento. Por ahora se guarda{" "}
            <code>alt_text</code> como metadato de accesibilidad; esta pantalla no sube archivos.
          </p>
        </div>
        <div>
          <label htmlFor="library-source" className="label">
            Fuente
          </label>
          <input
            id="library-source"
            className="input min-h-11 w-full"
            value={source}
            maxLength={300}
            onChange={(event) => setSource(event.target.value)}
            aria-describedby="library-source-hint"
          />
          <p id="library-source-hint" className="label">
            Opcional. Se usa como atribución derivada al importar.
          </p>
        </div>
      </div>

      {error ? (
        <div role="alert" className="alert alert-error alert-soft">
          <p>{error}</p>
        </div>
      ) : null}

      <div className="flex flex-wrap gap-3">
        <button
          type="submit"
          className="btn btn-primary min-h-11 motion-reduce:transition-none"
          disabled={busy}
        >
          {busy ? <span className="loading loading-spinner loading-sm" aria-hidden="true" /> : null}
          {submitLabel}
        </button>
        <button
          type="button"
          className="btn btn-ghost min-h-11 motion-reduce:transition-none"
          onClick={onCancel}
          disabled={busy}
        >
          Cancelar
        </button>
      </div>
    </form>
  );
}

export function LibraryPanel({
  session,
  subjects,
}: {
  session: Session;
  subjects: Subject[];
}) {
  const tenantId = session.tenant_id;
  const isCurator = session.roles.includes("curator");
  const canCreate = session.roles.includes("teacher");
  const canImport = session.roles.includes("teacher");

  const [items, setItems] = useState<LibraryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [creating, setCreating] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [confirmImportId, setConfirmImportId] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    listLibrary(tenantId).then(
      (next) => {
        if (!active) return;
        setItems(next);
        setLoadError(null);
        setLoading(false);
      },
      (caught: unknown) => {
        if (!active) return;
        setLoadError(caught);
        setLoading(false);
      },
    );
    return () => {
      active = false;
    };
  }, [tenantId, reloadKey]);

  function mergeItem(updated: LibraryItem) {
    setItems((current) =>
      current.map((entry) => (entry.id === updated.id ? { ...entry, ...updated } : entry)),
    );
  }

  async function create(draft: LibraryDraft) {
    const input: LibraryCreateInput = {
      ...toUpdateInput(draft),
      subject_id: draft.subject_id,
    };
    const created = await createLibraryItem(tenantId, input);
    setItems((current) => [created, ...current]);
    setCreating(false);
    setNotice(`Borrador creado: «${created.stem}»`);
  }

  async function update(item: LibraryItem, draft: LibraryDraft) {
    const updated = await updateLibraryItem(tenantId, item.id, toUpdateInput(draft));
    mergeItem(updated);
    setEditingId(null);
    setNotice("Borrador actualizado. La materia no cambia.");
  }

  async function submitForReview(item: LibraryItem) {
    setBusyId(item.id);
    setActionError(null);
    setNotice(null);
    try {
      const updated = await submitLibraryItem(tenantId, item.id);
      mergeItem(updated);
      setNotice(`«${item.stem}» enviado a revisión. Solo curaduría puede aprobarlo.`);
    } catch (caught) {
      setActionError(describeAiError(caught).message);
    } finally {
      setBusyId(null);
    }
  }

  async function review(item: LibraryItem, decision: "approve" | "reject") {
    const note = (notes[item.id] ?? "").trim();
    if (decision === "reject" && !note) {
      setActionError("El rechazo exige una nota de revisión.");
      return;
    }
    setBusyId(item.id);
    setActionError(null);
    setNotice(null);
    try {
      const updated =
        decision === "approve"
          ? await approveLibraryItem(tenantId, item.id, note || undefined)
          : await rejectLibraryItem(tenantId, item.id, note);
      mergeItem(updated);
      setNotice(
        decision === "approve"
          ? `«${item.stem}» aprobado. Ya puede importarse al banco.`
          : `«${item.stem}» rechazado. La nota quedó registrada.`,
      );
    } catch (caught) {
      setActionError(describeAiError(caught).message);
    } finally {
      setBusyId(null);
    }
  }

  async function confirmImport(item: LibraryItem) {
    setBusyId(item.id);
    setActionError(null);
    setNotice(null);
    try {
      const imported = await importLibraryItem(tenantId, item.id);
      setConfirmImportId(null);
      const attribution = derivedAttribution(item);
      const tagNote = imported.tags.includes("biblioteca")
        ? "Etiqueta de atribución «biblioteca» aplicada."
        : "No se agregó la etiqueta «biblioteca» por el límite de etiquetas.";
      setNotice(
        `Importado al banco como versión nueva: «${imported.stem}» (v${imported.version}). Atribución derivada: ${attribution}. ${tagNote}`,
      );
    } catch (caught) {
      setActionError(describeAiError(caught).message);
    } finally {
      setBusyId(null);
    }
  }

  function canEdit(item: LibraryItem): boolean {
    if (item.status !== "draft") return false;
    if (isCurator) return true;
    return item.created_by === session.user_id;
  }

  return (
    <section aria-labelledby="ai-library-title" className="space-y-6">
      <SectionHeading id="ai-library-title" title="Biblioteca curada">
        Catálogo interno de contenidos con metadatos, licencia y revisión. Aprobar no publica una
        evaluación; importar crea una versión nueva en el banco con atribución derivada y auditoría.
      </SectionHeading>

      <Note>
        {isCurator
          ? "Vista de curaduría: podés aprobar o rechazar ítems en revisión. El rechazo exige una nota."
          : "Podés leer los ítems aprobados y tus propios borradores. Solo curaduría aprueba o rechaza; las cuentas de docencia crean, envían e importan."}
      </Note>

      {canCreate ? (
        <div>
          <button
            type="button"
            className="btn btn-primary min-h-11 motion-reduce:transition-none"
            onClick={() => {
              setCreating(true);
              setEditingId(null);
            }}
            disabled={creating}
          >
            Nuevo borrador
          </button>
        </div>
      ) : null}

      {creating ? (
        <FormCard title="Nuevo borrador de biblioteca">
          <LibraryForm
            initial={null}
            mode="create"
            subjects={subjects}
            submitLabel="Guardar borrador"
            onSubmit={create}
            onCancel={() => setCreating(false)}
          />
        </FormCard>
      ) : null}

      {loadError ? (
        <AiAlert
          error={loadError}
          onRetry={() => {
            setLoading(true);
            setReloadKey((current) => current + 1);
          }}
        />
      ) : null}
      {loading ? <LoadingBlock label="Cargando la biblioteca curada" /> : null}

      {actionError ? (
        <div role="alert" className="alert alert-error alert-soft">
          <p>{actionError}</p>
        </div>
      ) : null}
      {notice ? <StatusLine>{notice}</StatusLine> : null}

      {!loading && !loadError && items.length === 0 ? (
        <EmptyState>
          No hay ítems en la biblioteca. Creá un borrador o esperá la revisión de curaduría.
        </EmptyState>
      ) : null}

      {items.length > 0 ? (
        <ul className="space-y-4">
          {items.map((item) => {
            const subject = subjects.find((entry) => entry.id === item.subject_id);
            const editing = editingId === item.id;
            const busy = busyId === item.id;
            const itemShortId = shortId(item.id);
            const itemRefText = itemRef(item);
            const noteId = `library-note-${item.id}`;
            const note = notes[item.id] ?? "";
            return (
              <li key={item.id} className="card border border-base-300 bg-base-100">
                <div className="card-body gap-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <h3 className="card-title text-base break-words">{item.stem}</h3>
                      <p className="text-sm text-base-content/70">
                        {subject?.name ?? item.subject_id} · {questionTypeLabel(item.type)} ·{" "}
                        {pointsText(item.points)} pts · Bloom {bloomLabel(item.bloom)} · dificultad{" "}
                        {item.difficulty}
                      </p>
                    </div>
                    <LibraryStatusBadge status={item.status} />
                  </div>

                  <dl className="grid gap-x-6 gap-y-1 text-sm sm:grid-cols-3">
                    <div>
                      <dt className="inline font-medium">Licencia: </dt>
                      <dd className="inline">{item.license}</dd>
                    </div>
                    <div>
                      <dt className="inline font-medium">Fuente: </dt>
                      <dd className="inline break-words">{item.source ?? "Sin fuente"}</dd>
                    </div>
                    <div>
                      <dt className="inline font-medium">Ítem: </dt>
                      <dd className="inline font-mono">{itemShortId}</dd>
                    </div>
                    <div>
                      <dt className="inline font-medium">Creado por: </dt>
                      <dd className="inline font-mono">{shortId(item.created_by)}</dd>
                    </div>
                    {item.alt_text ? (
                      <div className="sm:col-span-3">
                        <dt className="inline font-medium">Texto alternativo: </dt>
                        <dd className="inline break-words">{item.alt_text}</dd>
                      </div>
                    ) : null}
                  </dl>

                  {item.tags.length > 0 ? (
                    <ul aria-label="Etiquetas del ítem" className="flex flex-wrap gap-2">
                      {item.tags.map((tag) => (
                        <li key={tag}>
                          <span className="badge badge-ghost badge-sm">{tag}</span>
                        </li>
                      ))}
                    </ul>
                  ) : null}

                  {item.answer_key ? (
                    <details className="rounded-box border border-base-300 p-3">
                      <summary className="cursor-pointer font-medium">
                        Clave de respuestas (autor y curaduría)
                      </summary>
                      <pre className="mt-3 overflow-x-auto text-xs">
                        {JSON.stringify(item.answer_key, null, 2)}
                      </pre>
                    </details>
                  ) : (
                    <p className="text-sm text-base-content/60">
                      La clave de respuestas no se incluye en esta vista.
                    </p>
                  )}

                  {item.reviewed_at || item.review_note ? (
                    <p className="text-sm leading-relaxed text-base-content/70">
                      Revisado: {formatDateTime(item.reviewed_at)}
                      {item.reviewed_by ? ` · por ${shortId(item.reviewed_by)}` : ""}
                      {item.review_note ? ` · Nota: ${item.review_note}` : ""}
                    </p>
                  ) : null}

                  {canEdit(item) ? (
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        className="btn btn-outline min-h-11 motion-reduce:transition-none"
                        aria-label={`Editar «${itemRefText}»`}
                        onClick={() => {
                          setEditingId(editing ? null : item.id);
                          setCreating(false);
                        }}
                        disabled={busy}
                      >
                        Editar
                      </button>
                      <button
                        type="button"
                        className="btn btn-primary min-h-11 motion-reduce:transition-none"
                        aria-label={`Enviar «${itemRefText}» a revisión`}
                        onClick={() => void submitForReview(item)}
                        disabled={busy}
                      >
                        Enviar a revisión
                      </button>
                    </div>
                  ) : null}

                  {editing ? (
                    <div className="rounded-box border border-base-300 p-4">
                      <LibraryForm
                        initial={item}
                        mode="edit"
                        subjects={subjects}
                        submitLabel="Guardar cambios"
                        onSubmit={(draft) => update(item, draft)}
                        onCancel={() => setEditingId(null)}
                      />
                    </div>
                  ) : null}

                  {item.status === "in_review" ? (
                    isCurator ? (
                      <div className="space-y-3 rounded-box border border-base-300 p-4">
                        <div>
                          <label htmlFor={noteId} className="label">
                            Nota de revisión para «{itemRefText}»
                          </label>
                          <input
                            id={noteId}
                            className="input min-h-11 w-full"
                            value={note}
                            maxLength={500}
                            onChange={(event) =>
                              setNotes((current) => ({
                                ...current,
                                [item.id]: event.target.value,
                              }))
                            }
                            aria-describedby={`${noteId}-hint`}
                          />
                          <p id={`${noteId}-hint`} className="label">
                            Obligatoria para rechazar; opcional al aprobar.
                          </p>
                        </div>
                        <div className="flex flex-wrap gap-2">
                          <button
                            type="button"
                            className="btn btn-success min-h-11 motion-reduce:transition-none"
                            aria-label={`Aprobar «${itemRefText}»`}
                            onClick={() => void review(item, "approve")}
                            disabled={busy}
                          >
                            Aprobar
                          </button>
                          <button
                            type="button"
                            className="btn btn-outline btn-error min-h-11 motion-reduce:transition-none"
                            aria-label={`Rechazar «${itemRefText}»`}
                            onClick={() => void review(item, "reject")}
                            disabled={busy}
                          >
                            Rechazar
                          </button>
                        </div>
                      </div>
                    ) : (
                      <p className="text-sm leading-relaxed text-base-content/70">
                        En revisión. Solo curaduría puede aprobar o rechazar.
                      </p>
                    )
                  ) : null}

                  {item.status === "approved" && canImport ? (
                    <div className="space-y-3">
                      <button
                        type="button"
                        className="btn btn-primary min-h-11 motion-reduce:transition-none"
                        aria-label={`Importar «${itemRefText}» al banco`}
                        onClick={() => setConfirmImportId(item.id)}
                        disabled={busy}
                      >
                        Importar al banco
                      </button>
                      {confirmImportId === item.id ? (
                        <div
                          role="group"
                          aria-label={`Confirmar importación de «${itemRefText}»`}
                          className="rounded-box border border-base-300 p-4"
                        >
                          <p className="text-sm leading-relaxed">
                            Se importará como una versión nueva en el banco de preguntas.
                            Atribución derivada:{" "}
                            <span className="font-semibold">{derivedAttribution(item)}</span> ·
                            Licencia: {item.license}. La importación no publica ninguna evaluación.
                          </p>
                          <div className="mt-3 flex flex-wrap gap-2">
                            <button
                              type="button"
                              className="btn btn-primary min-h-11 motion-reduce:transition-none"
                              onClick={() => void confirmImport(item)}
                              disabled={busy}
                            >
                              Confirmar importación
                            </button>
                            <button
                              type="button"
                              className="btn btn-ghost min-h-11 motion-reduce:transition-none"
                              onClick={() => setConfirmImportId(null)}
                              disabled={busy}
                            >
                              Cancelar
                            </button>
                          </div>
                        </div>
                      ) : null}
                    </div>
                  ) : null}

                  {item.status === "approved" && !canImport ? (
                    <p className="text-sm leading-relaxed text-base-content/70">
                      Aprobado. Solo docencia puede importarlo al banco.
                    </p>
                  ) : null}

                  {item.status === "rejected" ? (
                    <p className="text-sm leading-relaxed">
                      Rechazado. {item.review_note ? `Nota: ${item.review_note}` : "Sin nota."}
                    </p>
                  ) : null}

                  <p className="text-xs text-base-content/60">
                    Actualizado: {formatDateTime(item.updated_at)}
                  </p>
                </div>
              </li>
            );
          })}
        </ul>
      ) : null}
    </section>
  );
}
