/**
 * One answer editor per objective question type.
 *
 * Every editor is controlled, keyboard operable and labelled. Matching and
 * ordering use selects and explicit move buttons so no drag gesture is needed.
 */

import { useId, useState } from "react";
import type { ReactNode } from "react";

import type { AttemptItem } from "./client";

export type AnswerValue = Record<string, unknown>;

export interface AnswerDraft {
  response: AnswerValue;
  serverRevision: number;
  localSeq: number;
  state: "saved" | "queued";
}

interface OptionEntry {
  id: string;
  text: string;
}

interface BlankEntry {
  id: string;
  prompt: string | null;
}

function asRecord(value: unknown): Record<string, unknown> | null {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return null;
  return value as Record<string, unknown>;
}

function asList(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

export function asAnswerValue(value: unknown): AnswerValue {
  return asRecord(value) ?? {};
}

function optionEntries(value: unknown): OptionEntry[] {
  return asList(value).flatMap((entry) => {
    const record = asRecord(entry);
    const id = typeof record?.id === "string" ? record.id : null;
    const text = typeof record?.text === "string" ? record.text : null;
    return id !== null && text !== null ? [{ id, text }] : [];
  });
}

function blankEntries(value: unknown): BlankEntry[] {
  return asList(value).flatMap((entry) => {
    const record = asRecord(entry);
    const id = typeof record?.id === "string" ? record.id : null;
    if (id === null) return [];
    const prompt = typeof record?.prompt === "string" ? record.prompt : null;
    return [{ id, prompt }];
  });
}

function stringField(value: AnswerValue | undefined, key: string): string {
  const found = value?.[key];
  return typeof found === "string" ? found : "";
}

function booleanField(value: AnswerValue | undefined, key: string): boolean | null {
  const found = value?.[key];
  return typeof found === "boolean" ? found : null;
}

function stringList(value: AnswerValue | undefined, key: string): string[] {
  return asList(value?.[key]).filter((entry): entry is string => typeof entry === "string");
}

function stringRecord(value: AnswerValue | undefined, key: string): Record<string, string> {
  const record = asRecord(value?.[key]);
  if (!record) return {};
  return Object.fromEntries(
    Object.entries(record).filter((entry): entry is [string, string] => typeof entry[1] === "string"),
  );
}

export function isAnswered(item: AttemptItem, draft: AnswerDraft | undefined): boolean {
  const response = draft?.response;
  if (!response) return false;
  switch (item.type) {
    case "single_choice":
      return stringField(response, "option_id") !== "";
    case "multiple_choice":
      return stringList(response, "option_ids").length > 0;
    case "true_false":
      return booleanField(response, "value") !== null;
    case "short_answer":
      return stringField(response, "text").trim() !== "";
    case "numeric":
      return stringField(response, "value").trim() !== "";
    case "fill_blank":
      return Object.values(stringRecord(response, "blanks")).some((text) => text.trim() !== "");
    case "matching":
      return Object.keys(stringRecord(response, "pairs")).length > 0;
    case "ordering":
      return stringList(response, "order").length > 0;
    default:
      return false;
  }
}

function stemWithBlanks(stem: string, blanks: BlankEntry[]): ReactNode {
  const pattern = /\{\{([^{}]*)\}\}/g;
  const parts: ReactNode[] = [];
  let cursor = 0;
  let match = pattern.exec(stem);
  let key = 0;
  while (match !== null) {
    parts.push(stem.slice(cursor, match.index));
    const position = blanks.findIndex((blank) => blank.id === match?.[1]);
    parts.push(
      <span
        key={`blank-${key}`}
        className="mx-1 inline-flex min-w-6 justify-center rounded-field bg-base-300 px-1 text-sm font-semibold"
      >
        {position >= 0 ? position + 1 : "?"}
      </span>,
    );
    cursor = match.index + match[0].length;
    key += 1;
    match = pattern.exec(stem);
  }
  parts.push(stem.slice(cursor));
  return <>{parts}</>;
}

export function QuestionStem({ item }: { item: AttemptItem }) {
  if (item.type === "fill_blank") {
    return stemWithBlanks(item.stem, blankEntries(item.body.blanks));
  }
  return <>{item.stem}</>;
}

interface EditorProps {
  item: AttemptItem;
  value: AnswerValue | undefined;
  onChange: (next: AnswerValue) => void;
}

function SingleChoice({ item, value, onChange, groupName }: EditorProps & { groupName: string }) {
  const options = optionEntries(item.body.options);
  const selected = stringField(value, "option_id");
  return (
    <fieldset className="space-y-2">
      <legend className="mb-2 font-semibold">Elegí una opción</legend>
      {options.map((option) => (
        <label
          key={option.id}
          className="flex min-h-11 cursor-pointer items-start gap-3 rounded-field px-2 py-2 hover:bg-base-200"
        >
          <input
            type="radio"
            name={groupName}
            className="radio radio-sm mt-1"
            value={option.id}
            checked={selected === option.id}
            onChange={() => onChange({ option_id: option.id })}
          />
          <span>{option.text}</span>
        </label>
      ))}
    </fieldset>
  );
}

function MultipleChoice({ item, value, onChange, groupName }: EditorProps & { groupName: string }) {
  const options = optionEntries(item.body.options);
  const selected = stringList(value, "option_ids");
  function toggle(optionId: string) {
    const next = options
      .filter((option) =>
        option.id === optionId ? !selected.includes(optionId) : selected.includes(option.id),
      )
      .map((option) => option.id);
    onChange({ option_ids: next });
  }
  return (
    <fieldset className="space-y-2">
      <legend className="mb-2 font-semibold">Marcá todas las opciones correctas</legend>
      {options.map((option) => (
        <label
          key={option.id}
          className="flex min-h-11 cursor-pointer items-start gap-3 rounded-field px-2 py-2 hover:bg-base-200"
        >
          <input
            type="checkbox"
            name={`${groupName}-${option.id}`}
            className="checkbox checkbox-sm mt-1"
            checked={selected.includes(option.id)}
            onChange={() => toggle(option.id)}
          />
          <span>{option.text}</span>
        </label>
      ))}
    </fieldset>
  );
}

function TrueFalse({ value, onChange, groupName }: EditorProps & { groupName: string }) {
  const selected = booleanField(value, "value");
  const choices = [
    { answer: true, label: "Verdadero" },
    { answer: false, label: "Falso" },
  ];
  return (
    <fieldset className="space-y-2">
      <legend className="mb-2 font-semibold">Elegí una opción</legend>
      {choices.map((choice) => (
        <label
          key={choice.label}
          className="flex min-h-11 cursor-pointer items-center gap-3 rounded-field px-2 py-2 hover:bg-base-200"
        >
          <input
            type="radio"
            name={groupName}
            className="radio radio-sm"
            checked={selected === choice.answer}
            onChange={() => onChange({ value: choice.answer })}
          />
          <span>{choice.label}</span>
        </label>
      ))}
    </fieldset>
  );
}

function ShortAnswer({ value, onChange }: EditorProps) {
  const inputId = useId();
  return (
    <div className="space-y-2">
      <label htmlFor={inputId} className="label">
        Tu respuesta
      </label>
      <input
        id={inputId}
        type="text"
        className="input w-full"
        value={stringField(value, "text")}
        autoComplete="off"
        onChange={(event) => onChange({ text: event.target.value })}
      />
    </div>
  );
}

function NumericAnswer({ value, onChange }: EditorProps) {
  const inputId = useId();
  const hintId = useId();
  return (
    <div className="space-y-2">
      <label htmlFor={inputId} className="label">
        Tu respuesta numérica
      </label>
      <input
        id={inputId}
        type="text"
        inputMode="decimal"
        className="input w-full"
        value={stringField(value, "value")}
        aria-describedby={hintId}
        autoComplete="off"
        onChange={(event) => onChange({ value: event.target.value })}
      />
      <p id={hintId} className="text-sm leading-relaxed">
        Podés escribir con coma o punto decimal, o una fracción como 3/4.
      </p>
    </div>
  );
}

function FillBlank({ item, value, onChange }: EditorProps) {
  const fieldsetId = useId();
  const blanks = blankEntries(item.body.blanks);
  const current = stringRecord(value, "blanks");
  return (
    <fieldset className="space-y-3">
      <legend className="mb-2 font-semibold">Completá cada espacio</legend>
      {blanks.map((blank, index) => {
        const inputId = `${fieldsetId}-${blank.id}`;
        return (
          <div key={blank.id} className="space-y-1">
            <label htmlFor={inputId} className="label">
              Espacio {index + 1}
              {blank.prompt ? `: ${blank.prompt}` : ""}
            </label>
            <input
              id={inputId}
              type="text"
              className="input w-full"
              value={current[blank.id] ?? ""}
              autoComplete="off"
              onChange={(event) =>
                onChange({ blanks: { ...current, [blank.id]: event.target.value } })
              }
            />
          </div>
        );
      })}
    </fieldset>
  );
}

function Matching({ item, value, onChange }: EditorProps) {
  const fieldsetId = useId();
  const left = optionEntries(item.body.left);
  const right = optionEntries(item.body.right);
  const pairs = stringRecord(value, "pairs");
  function select(leftId: string, rightId: string) {
    const next: Record<string, string> = { ...pairs, [leftId]: rightId };
    const cleaned = Object.fromEntries(Object.entries(next).filter((entry) => entry[1] !== ""));
    onChange({ pairs: cleaned });
  }
  return (
    <fieldset className="space-y-3">
      <legend className="mb-2 font-semibold">Relacioná cada elemento con su pareja</legend>
      {left.map((entry) => {
        const selectId = `${fieldsetId}-${entry.id}`;
        return (
          <div
            key={entry.id}
            className="grid gap-1 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] sm:items-center sm:gap-4"
          >
            <label htmlFor={selectId} className="label">
              «{entry.text}» corresponde a
            </label>
            <select
              id={selectId}
              className="select w-full"
              value={pairs[entry.id] ?? ""}
              onChange={(event) => select(entry.id, event.target.value)}
            >
              <option value="">Sin elegir</option>
              {right.map((option) => (
                <option key={option.id} value={option.id}>
                  {option.text}
                </option>
              ))}
            </select>
          </div>
        );
      })}
    </fieldset>
  );
}

function Ordering({ item, value, onChange }: EditorProps) {
  const [announcement, setAnnouncement] = useState("");
  const entries = optionEntries(item.body.items);
  const stored = stringList(value, "order").filter((id) =>
    entries.some((entry) => entry.id === id),
  );
  const order =
    stored.length === entries.length ? stored : entries.map((entry) => entry.id);
  const texts = new Map(entries.map((entry) => [entry.id, entry.text]));

  function move(index: number, delta: number) {
    const target = index + delta;
    if (target < 0 || target >= order.length) return;
    const next = [...order];
    const moving = next[index];
    next[index] = next[target];
    next[target] = moving;
    onChange({ order: next });
    setAnnouncement(
      `«${texts.get(moving) ?? ""}» quedó en la posición ${target + 1} de ${next.length}.`,
    );
  }

  return (
    <div className="space-y-3">
      <p className="font-semibold">Ordená los elementos de primero a último</p>
      <p className="text-sm leading-relaxed">
        Usá los botones Subir y Bajar de cada elemento. No hace falta arrastrar.
      </p>
      <ol className="space-y-2">
        {order.map((id, index) => (
          <li
            key={id}
            className="flex flex-wrap items-center gap-2 rounded-field border border-base-300 px-3 py-2"
          >
            <span aria-hidden="true" className="font-mono text-sm text-base-content/70">
              {index + 1}
            </span>
            <span className="me-auto min-w-0">{texts.get(id) ?? ""}</span>
            <button
              type="button"
              className="btn btn-sm min-h-11"
              aria-label={`Subir «${texts.get(id) ?? ""}»`}
              disabled={index === 0}
              onClick={() => move(index, -1)}
            >
              Subir
            </button>
            <button
              type="button"
              className="btn btn-sm min-h-11"
              aria-label={`Bajar «${texts.get(id) ?? ""}»`}
              disabled={index === order.length - 1}
              onClick={() => move(index, 1)}
            >
              Bajar
            </button>
          </li>
        ))}
      </ol>
      <p role="status" aria-live="polite" className="text-sm">
        {announcement}
      </p>
    </div>
  );
}

export function AnswerEditor({ item, value, onChange }: EditorProps) {
  const groupName = useId();
  switch (item.type) {
    case "single_choice":
      return (
        <SingleChoice item={item} value={value} onChange={onChange} groupName={groupName} />
      );
    case "multiple_choice":
      return (
        <MultipleChoice item={item} value={value} onChange={onChange} groupName={groupName} />
      );
    case "true_false":
      return <TrueFalse item={item} value={value} onChange={onChange} groupName={groupName} />;
    case "short_answer":
      return <ShortAnswer item={item} value={value} onChange={onChange} />;
    case "numeric":
      return <NumericAnswer item={item} value={value} onChange={onChange} />;
    case "fill_blank":
      return <FillBlank item={item} value={value} onChange={onChange} />;
    case "matching":
      return <Matching item={item} value={value} onChange={onChange} />;
    case "ordering":
      return <Ordering item={item} value={value} onChange={onChange} />;
    default:
      return (
        <div role="alert" className="alert alert-warning alert-soft">
          <p>No pudimos mostrar esta pregunta. Avisá a tu docente.</p>
        </div>
      );
  }
}
