"""Print-ready HTML for paper variants and answer sheets with inline QR."""

import re
from hashlib import sha256
from html import escape
from typing import Any
from uuid import UUID

import qrcode
from qrcode.image.svg import SvgPathImage

from app.hybrid import domain, store

_PLACEHOLDER = re.compile(r"\{\{[^{}]*\}\}")

_STYLE = """
@page { size: A4; margin: 15mm; }
* { box-sizing: border-box; }
body {
  font-family: "DejaVu Sans", Arial, sans-serif;
  color: #111827;
  margin: 0;
  line-height: 1.45;
}
.print-header { border-bottom: 2px solid #111827; padding-bottom: 10px; }
.institution { font-size: 14px; font-weight: 700; margin: 0; }
h1 { font-size: 22px; margin: 6px 0; }
.instructions { font-size: 12px; margin: 8px 0 0; }
.questions { margin-top: 18px; }
.question { margin-bottom: 18px; page-break-inside: avoid; }
.question h2 { font-size: 14px; margin: 0 0 6px; }
.stem { font-size: 13px; margin: 0 0 8px; }
.options { margin: 0; padding-left: 22px; }
.options li { margin: 3px 0; }
.match-columns { display: flex; gap: 24px; margin: 6px 0; }
.match-columns > div { flex: 1; }
.match-columns h3 { font-size: 12px; margin: 0 0 4px; }
.match-list, .order-items { margin: 0; padding-left: 20px; }
.match-list li, .order-items li { margin: 3px 0; }
.blank-lines { margin: 6px 0; }
.blank-line { display: flex; align-items: center; gap: 10px; margin: 6px 0; }
.blank-number { width: 22px; font-weight: 700; }
.blank-prompt { min-width: 120px; font-size: 12px; }
.answer-lines { border-bottom: 1px solid #9ca3af; height: 20px; }
.answer-sheet {
  page-break-before: always;
  break-before: page;
  border-top: 1px solid #9ca3af;
  padding-top: 14px;
}
.answer-sheet h2 { font-size: 18px; margin: 0 0 6px; }
.sheet-meta { font-size: 12px; margin: 2px 0; }
.qr { margin: 10px 0; }
.qr svg { width: 38mm; height: 38mm; }
.answer-boxes { list-style: none; padding: 0; margin: 12px 0 0; }
.answer-boxes li { display: flex; align-items: center; gap: 10px; margin: 9px 0; }
.answer-number { width: 26px; font-weight: 700; }
.answer-box { border: 1px solid #111827; width: 26px; height: 20px; }
@media print {
  .answer-sheet { page-break-before: always; break-before: page; }
  .no-print { display: none; }
}
"""


def _qr_svg(payload: str) -> str:
    image = qrcode.make(payload, image_factory=SvgPathImage)
    return image.to_string(encoding="unicode")


def _letters(count: int) -> list[str]:
    return [
        chr(ord("A") + index) if index < 26 else str(index + 1)
        for index in range(count)
    ]


def _option_entries(item: store.VariantItem) -> list[dict[str, Any]]:
    body = item.body if isinstance(item.body, dict) else {}
    entries = body.get("options")
    if not isinstance(entries, list):
        return []
    ordered: list[dict[str, Any]] = []
    if item.option_order:
        by_id = {entry.get("id"): entry for entry in entries if isinstance(entry, dict)}
        for identifier in item.option_order:
            entry = by_id.get(identifier)
            if entry is not None:
                ordered.append(entry)
    if len(ordered) != len(entries):
        ordered = [entry for entry in entries if isinstance(entry, dict)]
    return ordered


def _stem(item: store.VariantItem) -> str:
    stem = escape(item.stem.strip())
    if item.type == "fill_blank":
        stem = _PLACEHOLDER.sub("________", stem)
    return stem


def _entries(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [entry for entry in value if isinstance(entry, dict)]


def _list_items(entries: list[dict[str, Any]], css: str) -> str:
    rendered = "".join(
        f"<li>{escape(str(entry.get('text', '')))}</li>" for entry in entries
    )
    return f'<ol class="{css}">{rendered}</ol>'


def _shuffled(entries: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    return sorted(
        entries,
        key=lambda entry: sha256(f"{key}:{entry.get('id')}".encode()).hexdigest(),
    )


def _matching_body(item: store.VariantItem) -> str:
    body = item.body if isinstance(item.body, dict) else {}
    left = _entries(body.get("left"))
    right = _entries(body.get("right"))
    if not left or not right:
        return '<div class="answer-lines"></div>'
    return (
        '<div class="match-columns">'
        f"<div><h3>Columna A</h3>{_list_items(left, 'match-list')}</div>"
        f"<div><h3>Columna B</h3>{_list_items(right, 'match-list')}</div>"
        "</div>"
    )


def _ordering_body(item: store.VariantItem) -> str:
    body = item.body if isinstance(item.body, dict) else {}
    entries = _shuffled(_entries(body.get("items")), str(item.item_id))
    if not entries:
        return '<div class="answer-lines"></div>'
    return _list_items(entries, "order-items")


def _fill_blank_body(item: store.VariantItem) -> str:
    body = item.body if isinstance(item.body, dict) else {}
    blanks = _entries(body.get("blanks"))
    if not blanks:
        return '<div class="answer-lines"></div>'
    lines = "".join(
        '<div class="blank-line">'
        f'<span class="blank-number">{index}.</span>'
        '<span class="blank-prompt">'
        f"{escape(str(blank.get('prompt', f'Respuesta {index}')))}</span>"
        '<span class="answer-box"></span></div>'
        for index, blank in enumerate(blanks, start=1)
    )
    return f'<div class="blank-lines">{lines}</div>'


def _question(index: int, item: store.VariantItem) -> str:
    if item.type in domain.CHOICE_TYPES:
        options = _option_entries(item)
        if options:
            letters = _letters(len(options))
            rendered = "".join(
                f"<li>{letter}. {escape(str(option.get('text', '')))}</li>"
                for letter, option in zip(letters, options, strict=True)
            )
            body = f'<ol class="options">{rendered}</ol>'
        else:
            body = '<div class="answer-lines"></div>'
    elif item.type == "matching":
        body = _matching_body(item)
    elif item.type == "ordering":
        body = _ordering_body(item)
    elif item.type == "fill_blank":
        body = _fill_blank_body(item)
    elif item.type == "true_false":
        body = '<ol class="options"><li>Verdadero</li><li>Falso</li></ol>'
    else:
        body = '<div class="answer-lines"></div>'
    return (
        f'<article class="question" data-position="{item.position}">'
        f"<h2>{index}. {escape(item.type.replace('_', ' '))} "
        f"({escape(str(item.max_points))} puntos)</h2>"
        f'<p class="stem">{_stem(item)}</p>'
        f"{body}</article>"
    )


def _answer_sheet(
    sheet: store.PaperSheet,
    items: list[store.VariantItem],
    *,
    tenant_id: UUID,
    assignment_id: UUID,
    exam_version_id: UUID,
    variant_id: UUID,
    variant_label: str,
) -> str:
    payload = domain.qr_payload(
        tenant_id, assignment_id, exam_version_id, variant_id, sheet.code
    )
    qr = _qr_svg(payload)
    boxes = "".join(
        f'<li><span class="answer-number">{index}</span>'
        '<span class="answer-box"></span></li>'
        for index in range(1, len(items) + 1)
    )
    return (
        '<section class="answer-sheet">'
        "<h2>Hoja de respuestas</h2>"
        f'<p class="sheet-meta">Asignación: {escape(sheet.assignment_code)}</p>'
        f'<p class="sheet-meta">Versión {escape(variant_label)}</p>'
        f'<p class="sheet-meta">Código de hoja: '
        f"<strong>{escape(sheet.code)}</strong></p>"
        f"<div class=\"qr\" data-payload='{escape(payload, quote=False)}'>{qr}</div>"
        f'<ol class="answer-boxes">{boxes}</ol>'
        "</section>"
    )


def render(
    *,
    tenant_name: str,
    assignment_code: str,
    variant_label: str,
    items: list[store.VariantItem],
    sheets: list[store.PaperSheet],
    tenant_id: UUID,
    assignment_id: UUID,
    exam_version_id: UUID,
    variant_id: UUID,
) -> str:
    questions = "".join(
        _question(index, item) for index, item in enumerate(items, start=1)
    )
    answer_sheets = "".join(
        _answer_sheet(
            sheet,
            items,
            tenant_id=tenant_id,
            assignment_id=assignment_id,
            exam_version_id=exam_version_id,
            variant_id=variant_id,
            variant_label=variant_label,
        )
        for sheet in sheets
    )
    return (
        "<!doctype html>"
        '<html lang="es">'
        "<head>"
        '<meta charset="utf-8">'
        f"<title>Evaluación {escape(assignment_code)} · Versión "
        f"{escape(variant_label)}</title>"
        f"<style>{_STYLE}</style>"
        "</head>"
        "<body>"
        '<header class="print-header">'
        f'<p class="institution">{escape(tenant_name)}</p>'
        "<h1>Evaluación</h1>"
        f'<p class="sheet-meta">Código de asignación: '
        f"<strong>{escape(assignment_code)}</strong></p>"
        f'<p class="sheet-meta">Versión {escape(variant_label)}</p>'
        '<p class="instructions">Instrucciones: responda cada pregunta en la '
        "hoja de respuestas. Escriba solo el código de la hoja y sus "
        "respuestas; no agregue datos personales.</p>"
        "</header>"
        f'<main class="questions">{questions}</main>'
        f"{answer_sheets}"
        "</body></html>"
    )
