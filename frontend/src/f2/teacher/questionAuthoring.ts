/**
 * Authoring model for the eight objective question types.
 *
 * The draft is a flat form model; `buildQuestionInput` turns it into the exact
 * `body` / `answer_key` shapes enforced by `backend/app/questions/domain.py`.
 * Checks here mirror the server contract to explain problems in Spanish before
 * sending; the server remains authoritative.
 */

import type {
  BloomLevel,
  QuestionContentInput,
  QuestionDetail,
  QuestionType,
} from "./client";

export interface AuthoringRow {
  id: string;
  text: string;
}

export interface BlankRow {
  id: string;
  prompt: string;
  accepted: string;
}

export interface AuthoringDraft {
  type: QuestionType;
  subjectId: string;
  stem: string;
  points: string;
  bloom: BloomLevel;
  difficulty: string;
  tags: string;
  options: AuthoringRow[];
  trueFalse: "true" | "false";
  accepted: string;
  caseSensitive: boolean;
  numericValue: string;
  numericTolerance: string;
  blanks: BlankRow[];
  left: AuthoringRow[];
  right: AuthoringRow[];
  pairs: Record<string, string>;
  order: AuthoringRow[];
  singleCorrect: string;
  multipleCorrect: string[];
}

export class AuthoringError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "AuthoringError";
  }
}

const MAX_TEXT = 500;
const MAX_STEM = 2000;
const MAX_ID = 32;
const MAX_TAGS = 10;
const MAX_TAG = 32;
const MAX_ACCEPTED = 200;
const DECIMAL = /^-?\d+(?:\.\d+)?$/;
const POINTS = /^\d+(?:\.\d{1,2})?$/;
const PLACEHOLDER = /\{\{([^{}]*)\}\}/g;

function letters(index: number): string {
  return String.fromCharCode(97 + (index % 26)) + (index >= 26 ? String(index) : "");
}

function defaultRows(prefix: string, count = 2): AuthoringRow[] {
  return Array.from({ length: count }, (_, index) => ({
    id: `${prefix}${index + 1}`,
    text: "",
  }));
}

export function emptyDraft(subjectId: string, type: QuestionType = "single_choice"): AuthoringDraft {
  return {
    type,
    subjectId,
    stem: "",
    points: "1.00",
    bloom: "remember",
    difficulty: "3",
    tags: "",
    options: defaultRows("o"),
    trueFalse: "true",
    accepted: "",
    caseSensitive: false,
    numericValue: "",
    numericTolerance: "0",
    blanks: [{ id: "b1", prompt: "", accepted: "" }],
    left: defaultRows("i"),
    right: defaultRows("d"),
    pairs: {},
    order: defaultRows("e"),
    singleCorrect: "o1",
    multipleCorrect: [],
  };
}

export function nextRowId(rows: Array<{ id: string }>, prefix: string): string {
  const used = new Set(rows.map((row) => row.id));
  for (let index = 0; index < 200; index += 1) {
    const candidate = `${prefix}${letters(index)}`;
    if (!used.has(candidate) && candidate.length <= MAX_ID) return candidate;
  }
  throw new AuthoringError("No se pudo generar un identificador único para la fila.");
}

export function normalizeDecimal(value: string): string {
  return value.trim().replace(",", ".");
}

function requireText(value: string, label: string, max: number): string {
  const text = value.trim();
  if (text.length === 0) throw new AuthoringError(`${label} es obligatorio.`);
  if (text.length > max) {
    throw new AuthoringError(`${label} admite hasta ${max} caracteres.`);
  }
  return text;
}

function validateRows(
  rows: AuthoringRow[],
  label: string,
  minimum = 2,
  maximum = 20,
): Array<{ id: string; text: string }> {
  if (rows.length < minimum || rows.length > maximum) {
    throw new AuthoringError(`${label}: usá entre ${minimum} y ${maximum} elementos.`);
  }
  const seen = new Set<string>();
  return rows.map((row, index) => {
    const id = requireText(row.id, `${label}: identificador del elemento ${index + 1}`, MAX_ID);
    if (seen.has(id)) {
      throw new AuthoringError(`${label}: el identificador "${id}" está repetido.`);
    }
    seen.add(id);
    return {
      id,
      text: requireText(row.text, `${label}: texto del elemento ${index + 1}`, MAX_TEXT),
    };
  });
}

function splitLines(value: string): string[] {
  return value
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line.length > 0);
}

function acceptedList(value: string, label: string): string[] {
  const answers = splitLines(value);
  if (answers.length === 0) throw new AuthoringError(`${label}: agregá al menos una respuesta.`);
  if (answers.length > 20) throw new AuthoringError(`${label}: admití hasta 20 respuestas.`);
  const seen = new Set<string>();
  for (const answer of answers) {
    if (answer.length > MAX_ACCEPTED) {
      throw new AuthoringError(`${label}: cada respuesta admite hasta ${MAX_ACCEPTED} caracteres.`);
    }
    if (seen.has(answer)) throw new AuthoringError(`${label}: la respuesta "${answer}" está repetida.`);
    seen.add(answer);
  }
  return answers;
}

function canonicalPoints(value: string): string {
  const text = normalizeDecimal(value);
  if (!POINTS.test(text)) {
    throw new AuthoringError("Los puntos deben ser un decimal positivo de hasta dos decimales.");
  }
  const [whole, decimals = ""] = text.split(".");
  const amount = Number(text);
  if (!Number.isFinite(amount) || amount <= 0 || amount > 100) {
    throw new AuthoringError("Los puntos deben ser mayores que 0 y hasta 100.");
  }
  return `${whole}.${(decimals + "00").slice(0, 2)}`;
}

function parseTags(value: string): string[] {
  const tags: string[] = [];
  for (const raw of value.split(",")) {
    const tag = raw.trim();
    if (!tag) continue;
    if (tag.length > MAX_TAG) {
      throw new AuthoringError(`Cada etiqueta admite hasta ${MAX_TAG} caracteres.`);
    }
    if (!tags.includes(tag)) tags.push(tag);
  }
  if (tags.length > MAX_TAGS) {
    throw new AuthoringError(`Usá hasta ${MAX_TAGS} etiquetas por pregunta.`);
  }
  return tags;
}

function decimalText(value: string, label: string): string {
  const text = normalizeDecimal(value);
  if (text.length === 0) throw new AuthoringError(`${label} es obligatorio.`);
  if (!DECIMAL.test(text)) {
    throw new AuthoringError(`${label}: usá un decimal simple, por ejemplo -2.5 o 0.75.`);
  }
  return text;
}

function placeholders(stem: string): string[] {
  return Array.from(stem.matchAll(PLACEHOLDER), (match) => match[1]);
}

export function buildQuestionInput(draft: AuthoringDraft): QuestionContentInput {
  if (!draft.subjectId) throw new AuthoringError("Elegí una materia.");
  const stem = requireText(draft.stem, "El enunciado", MAX_STEM);
  const points = canonicalPoints(draft.points);
  const difficulty = Number(draft.difficulty);
  if (!Number.isInteger(difficulty) || difficulty < 1 || difficulty > 5) {
    throw new AuthoringError("La dificultad debe ser un entero entre 1 y 5.");
  }
  const tags = parseTags(draft.tags);
  const base = {
    subject_id: draft.subjectId,
    type: draft.type,
    stem,
    points,
    bloom: draft.bloom,
    difficulty,
    tags,
  };

  switch (draft.type) {
    case "single_choice": {
      const options = validateRows(draft.options, "Opciones");
      if (!options.some((option) => option.id === draft.singleCorrect)) {
        throw new AuthoringError("Elegí cuál es la opción correcta.");
      }
      return { ...base, body: { options }, answer_key: { correct: draft.singleCorrect } };
    }
    case "multiple_choice": {
      const options = validateRows(draft.options, "Opciones");
      const correct = draft.multipleCorrect.filter((id) => options.some((option) => option.id === id));
      if (correct.length < 2) {
        throw new AuthoringError("Marcá al menos dos opciones correctas.");
      }
      return { ...base, body: { options }, answer_key: { correct } };
    }
    case "true_false":
      return { ...base, body: {}, answer_key: { correct: draft.trueFalse === "true" } };
    case "short_answer":
      return {
        ...base,
        body: {},
        answer_key: {
          accepted: acceptedList(draft.accepted, "Respuestas aceptadas"),
          case_sensitive: draft.caseSensitive,
        },
      };
    case "numeric": {
      const value = decimalText(draft.numericValue, "El valor esperado");
      const tolerance = decimalText(draft.numericTolerance, "La tolerancia");
      if (Number(tolerance) < 0) throw new AuthoringError("La tolerancia no puede ser negativa.");
      return { ...base, body: {}, answer_key: { value, tolerance } };
    }
    case "fill_blank": {
      if (draft.blanks.length < 1 || draft.blanks.length > 10) {
        throw new AuthoringError("Completar: usá entre 1 y 10 espacios.");
      }
      const seen = new Set<string>();
      const bodyBlanks: Array<{ id: string; prompt?: string }> = [];
      const keyBlanks: Record<string, string[]> = {};
      for (const [index, blank] of draft.blanks.entries()) {
        const id = requireText(blank.id, `Espacio ${index + 1}: identificador`, MAX_ID);
        if (seen.has(id)) throw new AuthoringError(`El espacio "${id}" está repetido.`);
        seen.add(id);
        const prompt = blank.prompt.trim();
        bodyBlanks.push(prompt ? { id, prompt: requireText(prompt, `Espacio ${id}: ayuda`, MAX_TEXT) } : { id });
        keyBlanks[id] = acceptedList(blank.accepted, `Espacio ${id}: respuestas aceptadas`);
      }
      const found = placeholders(stem);
      const leftover = stem.replace(PLACEHOLDER, "");
      if (found.length !== bodyBlanks.length) {
        throw new AuthoringError(
          "El enunciado debe incluir un marcador {{id}} por cada espacio, ni más ni menos.",
        );
      }
      if (found.some((id) => !keyBlanks[id])) {
        throw new AuthoringError("Cada marcador {{id}} del enunciado debe coincidir con un espacio.");
      }
      if (found.some((id) => found.filter((candidate) => candidate === id).length !== 1)) {
        throw new AuthoringError("Cada marcador {{id}} del enunciado debe aparecer una sola vez.");
      }
      if (leftover.includes("{{") || leftover.includes("}}")) {
        throw new AuthoringError("El enunciado tiene marcadores {{ }} mal formados.");
      }
      return {
        ...base,
        body: { blanks: bodyBlanks },
        answer_key: { blanks: keyBlanks, case_sensitive: draft.caseSensitive },
      };
    }
    case "matching": {
      const left = validateRows(draft.left, "Columna izquierda");
      const right = validateRows(draft.right, "Columna derecha");
      const rightIds = new Set(right.map((entry) => entry.id));
      const pairs: Record<string, string> = {};
      for (const [index, entry] of left.entries()) {
        const chosen = draft.pairs[entry.id] || right[index % right.length].id;
        if (!rightIds.has(chosen)) {
          throw new AuthoringError(`Relacioná "${entry.id}" con un elemento de la derecha.`);
        }
        pairs[entry.id] = chosen;
      }
      const used = Object.values(pairs);
      if (new Set(used).size !== used.length || used.length !== right.length) {
        throw new AuthoringError("Cada elemento de la derecha debe usarse una sola vez.");
      }
      return { ...base, body: { left, right }, answer_key: { pairs } };
    }
    case "ordering": {
      const items = validateRows(draft.order, "Elementos a ordenar");
      return { ...base, body: { items }, answer_key: { order: items.map((item) => item.id) } };
    }
    default:
      throw new AuthoringError("Elegí uno de los ocho tipos objetivos.");
  }
}

function record(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null ? (value as Record<string, unknown>) : {};
}

function asRows(value: unknown): AuthoringRow[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((entry) => {
    const row = record(entry);
    if (typeof row.id !== "string" || typeof row.text !== "string") return [];
    return [{ id: row.id, text: row.text }];
  });
}

function asStrings(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string");
}

function asBlooms(value: string): BloomLevel {
  const allowed: BloomLevel[] = ["remember", "understand", "apply", "analyze", "evaluate", "create"];
  return allowed.find((level) => level === value) ?? "remember";
}

function asType(value: string): QuestionType {
  const allowed: QuestionType[] = [
    "single_choice",
    "multiple_choice",
    "true_false",
    "short_answer",
    "numeric",
    "fill_blank",
    "matching",
    "ordering",
  ];
  return allowed.find((type) => type === value) ?? "single_choice";
}

/** Builds an editable draft from a version the teacher is allowed to read. */
export function draftFromQuestion(detail: QuestionDetail): AuthoringDraft {
  const type = asType(detail.type);
  const draft = emptyDraft(detail.subject_id, type);
  const body = record(detail.body);
  const key = record(detail.answer_key);

  draft.stem = detail.stem;
  draft.points = detail.points;
  draft.bloom = asBlooms(detail.bloom);
  draft.difficulty = String(detail.difficulty);
  draft.tags = detail.tags.join(", ");

  const options = asRows(body.options);
  if (options.length > 0) draft.options = options;
  draft.singleCorrect = typeof key.correct === "string" ? key.correct : (options[0]?.id ?? "o1");
  draft.multipleCorrect = asStrings(key.correct);

  draft.trueFalse = key.correct === false ? "false" : "true";
  draft.accepted = asStrings(key.accepted).join("\n");
  draft.caseSensitive = key.case_sensitive === true;
  draft.numericValue = typeof key.value === "string" ? key.value : "";
  draft.numericTolerance = typeof key.tolerance === "string" ? key.tolerance : "0";

  const blanks = Array.isArray(body.blanks) ? body.blanks : [];
  const blankKey = record(key.blanks);
  if (blanks.length > 0) {
    draft.blanks = blanks.flatMap((entry) => {
      const row = record(entry);
      if (typeof row.id !== "string") return [];
      return [
        {
          id: row.id,
          prompt: typeof row.prompt === "string" ? row.prompt : "",
          accepted: asStrings(blankKey[row.id]).join("\n"),
        },
      ];
    });
    if (draft.blanks.length === 0) draft.blanks = [{ id: "b1", prompt: "", accepted: "" }];
  }

  const left = asRows(body.left);
  const right = asRows(body.right);
  if (left.length > 0) draft.left = left;
  if (right.length > 0) draft.right = right;
  const pairs = record(key.pairs);
  draft.pairs = {};
  for (const entry of draft.left) {
    const target = pairs[entry.id];
    if (typeof target === "string") draft.pairs[entry.id] = target;
  }

  const items = asRows(body.items);
  const order = asStrings(key.order);
  if (order.length > 0) {
    const byId = new Map(items.map((item) => [item.id, item]));
    draft.order = order.map((id) => byId.get(id) ?? { id, text: "" });
  } else if (items.length > 0) {
    draft.order = items;
  }

  return draft;
}
