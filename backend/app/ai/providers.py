"""Provider adapters. F4 ships only the disabled and synthetic providers."""

from decimal import Decimal
from os import environ
from typing import Any, Protocol, runtime_checkable

from app.ai import domain

SYNTHETIC_CRITERION_RATIO = Decimal("0.6")


class ProviderDisabled(RuntimeError):
    """Raised when the deployment has no AI provider configured."""


@runtime_checkable
class AIProvider(Protocol):
    def generate_items(self, request: dict[str, Any]) -> list[dict[str, Any]]:
        """Return candidate question payloads for the sanitized request."""
        ...

    def suggest_grade(self, request: dict[str, Any]) -> dict[str, Any]:
        """Return a rubric suggestion for the sanitized request."""
        ...


class DisabledProvider:
    """Default provider: never simulates success."""

    def generate_items(self, request: dict[str, Any]) -> list[dict[str, Any]]:
        raise ProviderDisabled("AI provider is disabled")

    def suggest_grade(self, request: dict[str, Any]) -> dict[str, Any]:
        raise ProviderDisabled("AI provider is disabled")


def _stem(
    topic: str,
    position: int,
    objective: str | None,
    indicator: str | None,
) -> str:
    # Topic, objective and indicator are data. They are embedded as plain text
    # and never interpreted, so the output shape cannot change with their
    # content.
    stem = f"{topic} — ítem {position + 1}"
    if objective:
        stem += f" · Objetivo: {objective}"
    if indicator:
        stem += f" · Indicador: {indicator}"
    return stem


def _candidate(
    question_type: str,
    topic: str,
    position: int,
    points: str,
    bloom: str,
    difficulty: int,
    objective: str | None = None,
    indicator: str | None = None,
) -> dict[str, Any]:
    stem = _stem(topic, position, objective, indicator)
    body: dict[str, Any]
    answer_key: dict[str, Any]
    if question_type == "single_choice":
        body = {
            "options": [
                {"id": "a", "text": "Opción correcta"},
                {"id": "b", "text": "Opción alterna"},
            ]
        }
        answer_key = {"correct": "a"}
    elif question_type == "multiple_choice":
        body = {
            "options": [
                {"id": "a", "text": "Primera correcta"},
                {"id": "b", "text": "Alterna"},
                {"id": "c", "text": "Segunda correcta"},
            ]
        }
        answer_key = {"correct": ["a", "c"]}
    elif question_type == "true_false":
        body = {}
        answer_key = {"correct": True}
    elif question_type == "short_answer":
        body = {}
        answer_key = {"accepted": ["respuesta sintética"], "case_sensitive": False}
    elif question_type == "numeric":
        body = {}
        answer_key = {"value": "4", "tolerance": "0"}
    elif question_type == "fill_blank":
        stem = stem + " {{b1}}"
        body = {"blanks": [{"id": "b1"}]}
        answer_key = {"blanks": {"b1": ["respuesta"]}, "case_sensitive": False}
    elif question_type == "matching":
        body = {
            "left": [{"id": "l1", "text": "Uno"}, {"id": "l2", "text": "Dos"}],
            "right": [{"id": "r1", "text": "One"}, {"id": "r2", "text": "Two"}],
        }
        answer_key = {"pairs": {"l1": "r1", "l2": "r2"}}
    else:
        body = {
            "items": [
                {"id": "a", "text": "Primero"},
                {"id": "b", "text": "Segundo"},
                {"id": "c", "text": "Tercero"},
            ]
        }
        answer_key = {"order": ["b", "a", "c"]}
    return {
        "type": question_type,
        "stem": stem,
        "body": body,
        "answer_key": answer_key,
        "points": points,
        "bloom": bloom,
        "difficulty": difficulty,
        "tags": ["sintético"],
    }


class SyntheticProvider:
    """Deterministic, local provider used for demos and tests. No network."""

    def generate_items(self, request: dict[str, Any]) -> list[dict[str, Any]]:
        types = request["types"]
        count = int(request["count"])
        points = request["points"]
        bloom = request.get("bloom", "understand")
        difficulty = int(request.get("difficulty", 3))
        topic = request["topic"]
        objective = request.get("objective")
        indicator = request.get("indicator")
        return [
            _candidate(
                types[position % len(types)],
                topic,
                position,
                points,
                bloom,
                difficulty,
                objective,
                indicator,
            )
            for position in range(count)
        ]

    def suggest_grade(self, request: dict[str, Any]) -> dict[str, Any]:
        suggestions: list[dict[str, Any]] = []
        total = Decimal(0)
        total_max = Decimal(0)
        for criterion in request["criteria"]:
            maximum = Decimal(criterion["max_points"])
            total_max += maximum
            awarded = (maximum * SYNTHETIC_CRITERION_RATIO).quantize(
                domain.POINT_QUANTUM
            )
            awarded = min(awarded, maximum)
            total += awarded
            suggestions.append(
                {
                    "criterion_id": criterion["criterion_id"],
                    "points": format(awarded, ".2f"),
                    "justification": (
                        "La respuesta evidencia el criterio "
                        f"{criterion['criterion_id']} de forma parcial."
                    ),
                    "uncertainty": "medium",
                }
            )
        return {
            "criteria": suggestions,
            "total_points": format(total.quantize(domain.POINT_QUANTUM), ".2f"),
            "total_max": format(total_max.quantize(domain.POINT_QUANTUM), ".2f"),
        }


ADAPTERS: dict[str, type] = {
    "disabled": DisabledProvider,
    "synthetic": SyntheticProvider,
}


def build(name: str) -> AIProvider:
    """Build a known adapter by name. Unknown names fail closed as disabled."""
    return ADAPTERS.get(name, DisabledProvider)()


def adapter_name(adapter: Any) -> str | None:
    """Return the registry name of a deployed adapter, if it is a known one."""
    for name, adapter_type in ADAPTERS.items():
        if isinstance(adapter, adapter_type):
            return name
    return None


def provider_from_env() -> AIProvider:
    """Select the adapter by name. Unknown names fail closed as disabled."""
    name = (environ.get("AI_PROVIDER") or "disabled").strip().lower()
    return build(name)
