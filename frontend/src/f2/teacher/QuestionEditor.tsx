/**
 * Authoring form for one objective question (create or new version).
 * The answer-key fieldset is only rendered for the owning teacher; the panel
 * decides whether the editor is available at all.
 */

import { useId, useState } from "react";
import type { FormEvent } from "react";

import { BLOOM_OPTIONS, QUESTION_TYPE_OPTIONS, describeError } from "./client";
import type {
  BloomLevel,
  ErrorParts,
  QuestionContentInput,
  QuestionType,
  Subject,
} from "./client";
import { buildQuestionInput, nextRowId } from "./questionAuthoring";
import type { AuthoringDraft, AuthoringRow } from "./questionAuthoring";

interface EditorError {
  code: string | null;
  message: string;
}

function RowEditor({
  legend,
  hint,
  prefix,
  rows,
  min,
  max,
  reorder = false,
  onChange,
}: {
  legend: string;
  hint?: string;
  prefix: string;
  rows: AuthoringRow[];
  min: number;
  max: number;
  reorder?: boolean;
  onChange: (rows: AuthoringRow[]) => void;
}) {
  const id = useId();

  function update(index: number, part: Partial<AuthoringRow>) {
    onChange(rows.map((row, position) => (position === index ? { ...row, ...part } : row)));
  }

  function move(index: number, direction: -1 | 1) {
    const target = index + direction;
    if (target < 0 || target >= rows.length) return;
    const next = [...rows];
    const [entry] = next.splice(index, 1);
    next.splice(target, 0, entry);
    onChange(next);
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <p className="font-medium">{legend}</p>
          {hint ? <p className="text-sm text-base-content/70">{hint}</p> : null}
        </div>
        <button
          type="button"
          className="btn btn-sm min-h-11 motion-reduce:transition-none"
          disabled={rows.length >= max}
          onClick={() => onChange([...rows, { id: nextRowId(rows, prefix), text: "" }])}
        >
          Agregar elemento
        </button>
      </div>

      <ol className="space-y-3">
        {rows.map((row, index) => {
          const idField = `${id}-${index}-id`;
          const textField = `${id}-${index}-text`;
          return (
            <li key={`${prefix}-${index}`} className="rounded-field border border-base-300 p-3">
              <div className="space-y-3">
                <div className="grid gap-3 sm:grid-cols-[8rem_minmax(0,1fr)]">
                  <div>
                    <label htmlFor={idField} className="sr-only">
                      {legend}: identificador del elemento {index + 1}
                    </label>
                    <input
                      id={idField}
                      className="input min-h-11 w-full font-mono text-sm"
                      value={row.id}
                      maxLength={32}
                      spellCheck={false}
                      autoComplete="off"
                      placeholder="ID"
                      onChange={(event) => update(index, { id: event.target.value })}
                    />
                  </div>
                  <div className="min-w-0">
                    <label htmlFor={textField} className="sr-only">
                      {legend}: texto del elemento {index + 1}
                    </label>
                    <input
                      id={textField}
                      className="input min-h-11 w-full"
                      value={row.text}
                      maxLength={500}
                      placeholder="Texto de la opción"
                      onChange={(event) => update(index, { text: event.target.value })}
                    />
                  </div>
                </div>
                <div className="flex flex-wrap justify-end gap-2">
                  {reorder ? (
                    <>
                      <button
                        type="button"
                        className="btn btn-outline min-h-11 motion-reduce:transition-none"
                        aria-label={`Subir ${legend.toLowerCase()} ${index + 1}`}
                        disabled={index === 0}
                        onClick={() => move(index, -1)}
                      >
                        Subir
                      </button>
                      <button
                        type="button"
                        className="btn btn-outline min-h-11 motion-reduce:transition-none"
                        aria-label={`Bajar ${legend.toLowerCase()} ${index + 1}`}
                        disabled={index === rows.length - 1}
                        onClick={() => move(index, 1)}
                      >
                        Bajar
                      </button>
                    </>
                  ) : null}
                  <button
                    type="button"
                    className="btn btn-outline min-h-11 motion-reduce:transition-none"
                    aria-label={`Quitar ${legend.toLowerCase()} ${index + 1}`}
                    disabled={rows.length <= min}
                    onClick={() => onChange(rows.filter((_, position) => position !== index))}
                  >
                    Quitar
                  </button>
                </div>
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

export function QuestionEditor({
  initial,
  subjects,
  lockedSubjectId,
  submitLabel,
  cancelLabel = "Cancelar",
  onCancel,
  onSubmit,
}: {
  initial: AuthoringDraft;
  subjects: Subject[];
  lockedSubjectId?: string;
  submitLabel: string;
  cancelLabel?: string;
  onCancel?: () => void;
  onSubmit: (input: QuestionContentInput) => Promise<void>;
}) {
  const [draft, setDraft] = useState<AuthoringDraft>(initial);
  const [error, setError] = useState<EditorError | null>(null);
  const [busy, setBusy] = useState(false);
  const id = useId();

  const typeOption = QUESTION_TYPE_OPTIONS.find((option) => option.value === draft.type);
  const lockedSubject = subjects.find((subject) => subject.id === (lockedSubjectId ?? draft.subjectId));

  function patch(part: Partial<AuthoringDraft>) {
    setDraft((current) => ({ ...current, ...part }));
  }

  function changeType(next: QuestionType) {
    setDraft((current) => {
      const updated: AuthoringDraft = { ...current, type: next };
      if (!current.options.some((option) => option.id === current.singleCorrect)) {
        updated.singleCorrect = current.options[0]?.id ?? "";
      }
      if (current.multipleCorrect.length < 2) {
        updated.multipleCorrect = current.options.slice(0, 2).map((option) => option.id);
      }
      return updated;
    });
  }

  function changeOptions(rows: AuthoringRow[]) {
    setDraft((current) => ({
      ...current,
      options: rows,
      singleCorrect: rows.some((row) => row.id === current.singleCorrect)
        ? current.singleCorrect
        : (rows[0]?.id ?? ""),
      multipleCorrect: current.multipleCorrect.filter((entry) => rows.some((row) => row.id === entry)),
    }));
  }

  function toggleMultiple(optionId: string) {
    setDraft((current) => {
      const selected = new Set(current.multipleCorrect);
      if (selected.has(optionId)) selected.delete(optionId);
      else selected.add(optionId);
      return { ...current, multipleCorrect: Array.from(selected) };
    });
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    let input: QuestionContentInput;
    try {
      input = buildQuestionInput(draft);
    } catch (caught) {
      setError({ code: null, message: caught instanceof Error ? caught.message : "Revisá los datos." });
      return;
    }
    setError(null);
    setBusy(true);
    try {
      await onSubmit(input);
    } catch (caught) {
      const parts: ErrorParts = describeError(caught);
      setError({ code: parts.code, message: parts.message });
    } finally {
      setBusy(false);
    }
  }

  const stemHintId = `${id}-stem-hint`;
  const typeHintId = `${id}-type-hint`;

  return (
    <form onSubmit={submit} noValidate className="space-y-6">
      <fieldset className="fieldset gap-4">
        <legend className="fieldset-legend">Contenido de la pregunta</legend>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor={`${id}-subject`} className="label">
              Materia
            </label>
            {lockedSubjectId ? (
              <>
                <input
                  id={`${id}-subject`}
                  className="input min-h-11 w-full"
                  value={lockedSubject ? `${lockedSubject.name} (${lockedSubject.code})` : draft.subjectId}
                  readOnly
                  aria-describedby={`${id}-subject-hint`}
                />
                <p id={`${id}-subject-hint`} className="label">
                  La materia no cambia entre versiones de la misma pregunta.
                </p>
              </>
            ) : (
              <select
                id={`${id}-subject`}
                className="select min-h-11 w-full"
                value={draft.subjectId}
                onChange={(event) => patch({ subjectId: event.target.value })}
              >
                {subjects.length === 0 ? <option value="">Sin materias disponibles</option> : null}
                {subjects.map((subject) => (
                  <option key={subject.id} value={subject.id}>
                    {subject.name} ({subject.code})
                  </option>
                ))}
              </select>
            )}
          </div>

          <div>
            <label htmlFor={`${id}-type`} className="label">
              Tipo de pregunta
            </label>
            <select
              id={`${id}-type`}
              className="select min-h-11 w-full"
              value={draft.type}
              aria-describedby={typeHintId}
              onChange={(event) => changeType(event.target.value as QuestionType)}
            >
              {QUESTION_TYPE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <p id={typeHintId} className="label">
              {typeOption?.hint}
            </p>
          </div>
        </div>

        <div>
          <label htmlFor={`${id}-stem`} className="label">
            Enunciado
          </label>
          <textarea
            id={`${id}-stem`}
            className="textarea min-h-28 w-full"
            value={draft.stem}
            maxLength={2000}
            aria-describedby={stemHintId}
            onChange={(event) => patch({ stem: event.target.value })}
          />
          <p id={stemHintId} className="label">
            {draft.type === "fill_blank"
              ? "Escribí un marcador {{id}} por cada espacio, por ejemplo: La capital de El Salvador es {{b1}}."
              : "Hasta 2000 caracteres. El estudiante ve este texto sin la clave."}
          </p>
        </div>

        <div className="grid gap-4 sm:grid-cols-3">
          <div>
            <label htmlFor={`${id}-points`} className="label">
              Puntos
            </label>
            <input
              id={`${id}-points`}
              className="input min-h-11 w-full"
              inputMode="decimal"
              value={draft.points}
              onChange={(event) => patch({ points: event.target.value })}
            />
            <p className="label">Máximo dos decimales; mayor que 0.</p>
          </div>
          <div>
            <label htmlFor={`${id}-bloom`} className="label">
              Nivel de Bloom
            </label>
            <select
              id={`${id}-bloom`}
              className="select min-h-11 w-full"
              value={draft.bloom}
              onChange={(event) => patch({ bloom: event.target.value as BloomLevel })}
            >
              {BLOOM_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor={`${id}-difficulty`} className="label">
              Dificultad
            </label>
            <select
              id={`${id}-difficulty`}
              className="select min-h-11 w-full"
              value={draft.difficulty}
              onChange={(event) => patch({ difficulty: event.target.value })}
            >
              {[1, 2, 3, 4, 5].map((level) => (
                <option key={level} value={String(level)}>
                  {level} de 5
                </option>
              ))}
            </select>
          </div>
          <div className="sm:col-span-3">
            <label htmlFor={`${id}-tags`} className="label">
              Etiquetas
            </label>
            <input
              id={`${id}-tags`}
              className="input min-h-11 w-full"
              value={draft.tags}
              placeholder="fracciones, repaso"
              onChange={(event) => patch({ tags: event.target.value })}
            />
            <p className="label">Separadas por coma; hasta 10.</p>
          </div>
        </div>
      </fieldset>

      <fieldset className="fieldset gap-4 rounded-box border border-base-300 p-4">
        <legend className="fieldset-legend">Clave de respuestas</legend>
        <p className="text-sm leading-relaxed text-base-content/70">
          Esta clave solo la ve el docente autor. No se guarda en el navegador y no se incluye en
          vistas previas ni en el panel del estudiante.
        </p>

        {draft.type === "single_choice" ? (
          <div className="space-y-4">
            <RowEditor
              legend="Opciones"
              hint="Entre 2 y 20 alternativas."
              prefix="o"
              rows={draft.options}
              min={2}
              max={20}
              onChange={changeOptions}
            />
            <fieldset className="space-y-3">
              <legend className="font-medium">Opción correcta</legend>
              {draft.options.map((option, index) => {
                const optionId = `${id}-correct-${index}`;
                return (
                  <label key={`correct-${index}`} htmlFor={optionId} className="flex min-h-11 items-center gap-3">
                    <input
                      id={optionId}
                      type="radio"
                      name={`${id}-single`}
                      className="radio radio-primary"
                      checked={draft.singleCorrect === option.id}
                      onChange={() => patch({ singleCorrect: option.id })}
                    />
                    <span>
                      {option.id || "(sin ID)"}
                      {option.text ? ` — ${option.text}` : ""}
                    </span>
                  </label>
                );
              })}
            </fieldset>
          </div>
        ) : null}

        {draft.type === "multiple_choice" ? (
          <div className="space-y-4">
            <RowEditor
              legend="Opciones"
              hint="Entre 2 y 20 alternativas."
              prefix="o"
              rows={draft.options}
              min={2}
              max={20}
              onChange={changeOptions}
            />
            <fieldset className="space-y-3">
              <legend className="font-medium">Opciones correctas</legend>
              <p className="text-sm text-base-content/70">
                Se exige el conjunto exacto: marcá al menos dos.
              </p>
              {draft.options.map((option, index) => {
                const optionId = `${id}-multi-${index}`;
                return (
                  <label key={`multi-${index}`} htmlFor={optionId} className="flex min-h-11 items-center gap-3">
                    <input
                      id={optionId}
                      type="checkbox"
                      className="checkbox checkbox-primary"
                      checked={draft.multipleCorrect.includes(option.id)}
                      onChange={() => toggleMultiple(option.id)}
                    />
                    <span>
                      {option.id || "(sin ID)"}
                      {option.text ? ` — ${option.text}` : ""}
                    </span>
                  </label>
                );
              })}
            </fieldset>
          </div>
        ) : null}

        {draft.type === "true_false" ? (
          <fieldset className="space-y-3">
            <legend className="font-medium">Respuesta correcta</legend>
            {(["true", "false"] as const).map((value) => (
              <label key={value} htmlFor={`${id}-tf-${value}`} className="flex min-h-11 items-center gap-3">
                <input
                  id={`${id}-tf-${value}`}
                  type="radio"
                  name={`${id}-tf`}
                  className="radio radio-primary"
                  checked={draft.trueFalse === value}
                  onChange={() => patch({ trueFalse: value })}
                />
                <span>{value === "true" ? "Verdadero" : "Falso"}</span>
              </label>
            ))}
          </fieldset>
        ) : null}

        {draft.type === "short_answer" ? (
          <div className="space-y-4">
            <div>
              <label htmlFor={`${id}-accepted`} className="label">
                Respuestas aceptadas
              </label>
              <textarea
                id={`${id}-accepted`}
                className="textarea min-h-24 w-full font-mono text-sm"
                value={draft.accepted}
                aria-describedby={`${id}-accepted-hint`}
                onChange={(event) => patch({ accepted: event.target.value })}
              />
              <p id={`${id}-accepted-hint`} className="label">
                Una respuesta por línea, hasta 200 caracteres. Se comparan con espacios recortados y
                normalización Unicode NFC.
              </p>
            </div>
            <label htmlFor={`${id}-case`} className="flex min-h-11 items-center gap-3">
              <input
                id={`${id}-case`}
                type="checkbox"
                className="checkbox"
                checked={draft.caseSensitive}
                onChange={(event) => patch({ caseSensitive: event.target.checked })}
              />
              <span>Distinguir mayúsculas y minúsculas</span>
            </label>
          </div>
        ) : null}

        {draft.type === "numeric" ? (
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor={`${id}-value`} className="label">
                Valor esperado
              </label>
              <input
                id={`${id}-value`}
                className="input min-h-11 w-full font-mono"
                inputMode="decimal"
                value={draft.numericValue}
                onChange={(event) => patch({ numericValue: event.target.value })}
              />
            </div>
            <div>
              <label htmlFor={`${id}-tolerance`} className="label">
                Tolerancia absoluta
              </label>
              <input
                id={`${id}-tolerance`}
                className="input min-h-11 w-full font-mono"
                inputMode="decimal"
                value={draft.numericTolerance}
                onChange={(event) => patch({ numericTolerance: event.target.value })}
              />
            </div>
            <p className="text-sm text-base-content/70 sm:col-span-2">
              Se aceptan coma o punto decimal; la tolerancia no puede ser negativa.
            </p>
          </div>
        ) : null}

        {draft.type === "fill_blank" ? (
          <div className="space-y-4">
            <div className="flex flex-wrap items-end justify-between gap-2">
              <div>
                <p className="font-medium">Espacios</p>
                <p className="text-sm text-base-content/70">
                  Hasta 10 espacios. El marcador del enunciado debe coincidir con el ID.
                </p>
              </div>
              <button
                type="button"
                className="btn btn-sm min-h-11 motion-reduce:transition-none"
                disabled={draft.blanks.length >= 10}
                onClick={() =>
                  patch({
                    blanks: [
                      ...draft.blanks,
                      { id: nextRowId(draft.blanks, "b"), prompt: "", accepted: "" },
                    ],
                  })
                }
              >
                Agregar espacio
              </button>
            </div>
            <ol className="space-y-3">
              {draft.blanks.map((blank, index) => {
                const blankId = `${id}-blank-${index}`;
                return (
                  <li key={`blank-${index}`} className="rounded-field border border-base-300 p-3">
                    <div className="grid gap-3 sm:grid-cols-[9rem_1fr]">
                      <div>
                        <label htmlFor={`${blankId}-id`} className="label">
                          ID
                        </label>
                        <input
                          id={`${blankId}-id`}
                          className="input min-h-11 w-full font-mono text-sm"
                          value={blank.id}
                          maxLength={32}
                          spellCheck={false}
                          onChange={(event) =>
                            patch({
                              blanks: draft.blanks.map((entry, position) =>
                                position === index ? { ...entry, id: event.target.value } : entry,
                              ),
                            })
                          }
                        />
                      </div>
                      <div>
                        <label htmlFor={`${blankId}-prompt`} className="label">
                          Ayuda del espacio (opcional)
                        </label>
                        <input
                          id={`${blankId}-prompt`}
                          className="input min-h-11 w-full"
                          value={blank.prompt}
                          maxLength={500}
                          onChange={(event) =>
                            patch({
                              blanks: draft.blanks.map((entry, position) =>
                                position === index ? { ...entry, prompt: event.target.value } : entry,
                              ),
                            })
                          }
                        />
                      </div>
                    </div>
                    <div className="mt-3">
                      <label htmlFor={`${blankId}-accepted`} className="label">
                        Respuestas aceptadas para {blank.id || "este espacio"}
                      </label>
                      <textarea
                        id={`${blankId}-accepted`}
                        className="textarea min-h-20 w-full font-mono text-sm"
                        value={blank.accepted}
                        onChange={(event) =>
                          patch({
                            blanks: draft.blanks.map((entry, position) =>
                              position === index ? { ...entry, accepted: event.target.value } : entry,
                            ),
                          })
                        }
                      />
                      <p className="label">Una respuesta por línea; cada espacio cuenta una vez.</p>
                    </div>
                    <button
                      type="button"
                      className="btn btn-outline mt-2 min-h-11 motion-reduce:transition-none"
                      aria-label={`Quitar espacio ${index + 1}`}
                      disabled={draft.blanks.length <= 1}
                      onClick={() => patch({ blanks: draft.blanks.filter((_, position) => position !== index) })}
                    >
                      Quitar espacio
                    </button>
                  </li>
                );
              })}
            </ol>
            <label htmlFor={`${id}-blank-case`} className="flex min-h-11 items-center gap-3">
              <input
                id={`${id}-blank-case`}
                type="checkbox"
                className="checkbox"
                checked={draft.caseSensitive}
                onChange={(event) => patch({ caseSensitive: event.target.checked })}
              />
              <span>Distinguir mayúsculas y minúsculas</span>
            </label>
          </div>
        ) : null}

        {draft.type === "matching" ? (
          <div className="space-y-6">
            <RowEditor
              legend="Columna izquierda"
              prefix="i"
              rows={draft.left}
              min={2}
              max={20}
              onChange={(rows) => patch({ left: rows })}
            />
            <RowEditor
              legend="Columna derecha"
              prefix="d"
              rows={draft.right}
              min={2}
              max={20}
              onChange={(rows) => patch({ right: rows })}
            />
            <fieldset className="space-y-3">
              <legend className="font-medium">Pares correctos</legend>
              <p className="text-sm text-base-content/70">
                Cada elemento de la derecha se usa una sola vez.
              </p>
              {draft.left.map((entry, index) => {
                const selectId = `${id}-pair-${index}`;
                const fallback = draft.right[index % draft.right.length]?.id ?? "";
                return (
                  <div key={`pair-${index}`} className="flex flex-col gap-2 sm:flex-row sm:items-center">
                    <label htmlFor={selectId} className="sm:w-48">
                      {entry.id || "(sin ID)"}
                      {entry.text ? ` — ${entry.text}` : ""}
                    </label>
                    <select
                      id={selectId}
                      className="select min-h-11 w-full sm:max-w-sm"
                      value={draft.pairs[entry.id] ?? fallback}
                      onChange={(event) =>
                        patch({ pairs: { ...draft.pairs, [entry.id]: event.target.value } })
                      }
                    >
                      {draft.right.map((option) => (
                        <option key={option.id} value={option.id}>
                          {option.id}
                          {option.text ? ` — ${option.text}` : ""}
                        </option>
                      ))}
                    </select>
                  </div>
                );
              })}
            </fieldset>
          </div>
        ) : null}

        {draft.type === "ordering" ? (
          <RowEditor
            legend="Elementos en el orden correcto"
            hint="El orden de esta lista es la respuesta correcta; el estudiante la recibe mezclada."
            prefix="e"
            rows={draft.order}
            min={2}
            max={20}
            reorder
            onChange={(rows) => patch({ order: rows })}
          />
        ) : null}
      </fieldset>

      {error ? (
        <div role="alert" className="alert alert-error alert-soft">
          <div className="min-w-0">
            {error.code ? <p className="font-mono text-xs font-semibold">{error.code}</p> : null}
            <p className="break-words">{error.message}</p>
          </div>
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
        {onCancel ? (
          <button
            type="button"
            className="btn btn-ghost min-h-11 motion-reduce:transition-none"
            onClick={onCancel}
            disabled={busy}
          >
            {cancelLabel}
          </button>
        ) : null}
      </div>
    </form>
  );
}
