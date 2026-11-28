from decimal import Decimal

import pytest

from app.questions import domain

OPTIONS = [
    {"id": "a", "text": "Uno"},
    {"id": "b", "text": "Dos"},
    {"id": "c", "text": "Tres"},
]
LEFT = [{"id": "l1", "text": "Uno"}, {"id": "l2", "text": "Dos"}]
RIGHT = [{"id": "r1", "text": "One"}, {"id": "r2", "text": "Two"}]

CONTENT = {
    "single_choice": {
        "body": {"options": OPTIONS},
        "answer_key": {"correct": "b"},
    },
    "multiple_choice": {
        "body": {"options": OPTIONS},
        "answer_key": {"correct": ["a", "c"]},
    },
    "true_false": {"body": {}, "answer_key": {"correct": True}},
    "short_answer": {
        "body": {},
        "answer_key": {"accepted": ["uno", "1"], "case_sensitive": False},
    },
    "numeric": {
        "body": {},
        "answer_key": {"value": "-3.5", "tolerance": "0.01"},
    },
    "fill_blank": {
        "body": {"blanks": [{"id": "b1"}, {"id": "b2", "prompt": "Segundo"}]},
        "answer_key": {
            "blanks": {"b1": ["uno"], "b2": ["dos", "2"]},
            "case_sensitive": True,
        },
        "stem": "Primero {{b1}} y luego {{b2}}.",
    },
    "matching": {
        "body": {"left": LEFT, "right": RIGHT},
        "answer_key": {"pairs": {"l1": "r1", "l2": "r2"}},
    },
    "ordering": {
        "body": {"items": OPTIONS},
        "answer_key": {"order": ["c", "a", "b"]},
    },
}


def check(kind: str, **changes) -> None:
    content = {
        "type": kind,
        "stem": "Enunciado sintético",
        "points": Decimal("2.50"),
        "bloom": "apply",
        "difficulty": 3,
        "tags": ["algebra", "unidad-1"],
        **CONTENT.get(kind, CONTENT["true_false"]),
        **changes,
    }
    domain.validate(**content)


def rejected(kind: str, **changes) -> None:
    with pytest.raises(domain.InvalidQuestion):
        check(kind, **changes)


@pytest.mark.parametrize("kind", sorted(CONTENT))
def test_every_supported_type_accepts_a_valid_fixture(kind: str) -> None:
    check(kind)


def test_points_bloom_difficulty_and_tags_are_validated() -> None:
    for points in (Decimal("0"), Decimal("-1.00"), Decimal("100.01")):
        rejected("true_false", points=points)
    rejected("true_false", points=Decimal("1.234"))
    for bloom in ("", "Remember", "applyy", "create "):
        rejected("true_false", bloom=bloom)
    for difficulty in (0, 6, True, "3", 2.0):
        rejected("true_false", difficulty=difficulty)
    rejected("true_false", tags=["a"] * 11)
    rejected("true_false", tags=["repetida", "repetida"])
    rejected("true_false", tags=["x" * 33])
    rejected("true_false", tags=[""])
    rejected("true_false", tags="algebra")
    check("true_false", points=Decimal("100.00"))
    check("true_false", points=Decimal("0.01"))


def test_type_and_stem_are_validated() -> None:
    rejected("open_question")
    rejected("true_false", type="open_question")
    rejected("true_false", stem="")
    rejected("true_false", stem="   ")
    rejected("true_false", stem="x" * 2001)
    rejected("true_false", body=[])
    rejected("true_false", answer_key=[])


@pytest.mark.parametrize(
    "changes",
    [
        {"body": {"options": OPTIONS[:1]}},
        {"body": {"options": OPTIONS * 7}},
        {"body": {"options": OPTIONS + [{"id": "a", "text": "Repetida"}]}},
        {"body": {"options": OPTIONS + [{"id": "d", "text": "x" * 501}]}},
        {"body": {"options": OPTIONS + [{"id": "d" * 33, "text": "Extra"}]}},
        {"body": {"options": OPTIONS, "extra": True}},
        {"body": {"options": [{"id": "a", "text": "Uno", "extra": 1}] + OPTIONS[1:]}},
        {"answer_key": {"correct": "d"}},
        {"answer_key": {"correct": "a", "extra": True}},
        {"answer_key": {}},
    ],
)
def test_single_choice_rejections(changes) -> None:
    rejected("single_choice", **changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"answer_key": {"correct": ["a"]}},
        {"answer_key": {"correct": ["a", "a"]}},
        {"answer_key": {"correct": ["a", "d"]}},
        {"answer_key": {"correct": ["a"] * 21}},
        {"answer_key": {"correct": "a"}},
        {"body": {"options": OPTIONS[:1]}},
        {"body": {"options": OPTIONS + [{"id": "a", "text": "Repetida"}]}},
    ],
)
def test_multiple_choice_rejections(changes) -> None:
    rejected("multiple_choice", **changes)
    check("multiple_choice", answer_key={"correct": ["a", "b"]})


@pytest.mark.parametrize(
    "changes",
    [
        {"body": {"unexpected": True}},
        {"answer_key": {"correct": "yes"}},
        {"answer_key": {"correct": 1}},
        {"answer_key": {"correct": True, "extra": True}},
        {"answer_key": {}},
    ],
)
def test_true_false_rejections(changes) -> None:
    rejected("true_false", **changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"answer_key": {"accepted": [], "case_sensitive": False}},
        {"answer_key": {"accepted": ["uno"] * 21, "case_sensitive": False}},
        {"answer_key": {"accepted": ["uno", "uno"], "case_sensitive": False}},
        {"answer_key": {"accepted": [""], "case_sensitive": False}},
        {"answer_key": {"accepted": ["x" * 201], "case_sensitive": False}},
        {"answer_key": {"accepted": [1], "case_sensitive": False}},
        {"answer_key": {"accepted": ["uno"]}},
        {"answer_key": {"accepted": ["uno"], "case_sensitive": "no"}},
        {"answer_key": {"accepted": ["uno"], "case_sensitive": False, "x": 1}},
        {"body": {"text": "extra"}},
    ],
)
def test_short_answer_rejections(changes) -> None:
    rejected("short_answer", **changes)


@pytest.mark.parametrize(
    "answer_key",
    [
        {"value": "NaN", "tolerance": "0"},
        {"value": "Infinity", "tolerance": "0"},
        {"value": "1e3", "tolerance": "0"},
        {"value": "1,5", "tolerance": "0"},
        {"value": "1/2", "tolerance": "0"},
        {"value": "1.2.3", "tolerance": "0"},
        {"value": " 1", "tolerance": "0"},
        {"value": "", "tolerance": "0"},
        {"value": 1, "tolerance": "0"},
        {"value": "1", "tolerance": "-0.1"},
        {"value": "1", "tolerance": "NaN"},
        {"value": "1"},
        {"value": "1", "tolerance": "0", "extra": True},
        {"tolerance": "0"},
    ],
)
def test_numeric_rejections(answer_key) -> None:
    rejected("numeric", answer_key=answer_key)


@pytest.mark.parametrize(
    "answer_key",
    [
        {"value": "1"},
        {"value": "0.00"},
        {"value": "-0.5"},
        {"value": "10", "tolerance": "0"},
    ],
)
def test_numeric_accepts_plain_decimal_strings(answer_key) -> None:
    check(
        "numeric",
        answer_key={**answer_key, "tolerance": answer_key.get("tolerance", "0")},
    )


def test_numeric_accepts_zero_tolerance_and_fraction_boundary() -> None:
    check("numeric", answer_key={"value": "3", "tolerance": "0.00"})
    check("numeric", answer_key={"value": "3", "tolerance": "1000000"})
    rejected("numeric", body={"extra": True})


@pytest.mark.parametrize(
    "changes",
    [
        {"stem": "Sin marcadores"},
        {"stem": "Uno {{b1}} dos {{b1}}"},
        {"stem": "Uno {{b1}} dos {{b2}} tres {{b3}}"},
        {"stem": "Uno {{b1}} dos {{b3}}"},
        {"stem": "Uno {{b1}} dos {{b2}} tres {{"},
        {"body": {"blanks": []}},
        {"body": {"blanks": [{"id": f"b{i}"} for i in range(11)]}},
        {"body": {"blanks": [{"id": "b1"}, {"id": "b1"}]}},
        {"body": {"blanks": [{"id": "b1", "prompt": "x" * 501}]}},
        {"body": {"blanks": [{"id": "b1", "extra": True}]}},
        {"answer_key": {"blanks": {"b1": ["uno"]}, "case_sensitive": True}},
        {
            "answer_key": {
                "blanks": {"b1": ["uno"], "b2": ["dos"], "b3": ["tres"]},
                "case_sensitive": True,
            }
        },
        {"answer_key": {"blanks": {"b1": [], "b2": ["dos"]}, "case_sensitive": True}},
        {
            "answer_key": {
                "blanks": {"b1": ["x"] * 11, "b2": ["dos"]},
                "case_sensitive": True,
            }
        },
        {
            "answer_key": {
                "blanks": {"b1": ["uno", "uno"], "b2": ["dos"]},
                "case_sensitive": True,
            }
        },
        {"answer_key": {"blanks": {"b1": [""], "b2": ["dos"]}, "case_sensitive": True}},
        {"answer_key": {"blanks": {"b1": ["uno"], "b2": ["dos"]}}},
        {"answer_key": {"blanks": {"b1": ["uno"], "b2": ["dos"]}, "case_sensitive": 1}},
        {"answer_key": {"blanks": [["uno"], ["dos"]], "case_sensitive": True}},
    ],
)
def test_fill_blank_rejections(changes) -> None:
    rejected("fill_blank", **changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"answer_key": {"pairs": {"l1": "r1"}}},
        {"answer_key": {"pairs": {"l1": "r1", "l2": "r1"}}},
        {"answer_key": {"pairs": {"l1": "r1", "l2": "r3"}}},
        {"answer_key": {"pairs": {"l1": "r1", "l2": "r2", "l3": "r2"}}},
        {"answer_key": {"pairs": {"l2": "r1", "l1": "r2", "l3": "r1"}}},
        {"answer_key": {"pairs": []}},
        {"answer_key": {"pairs": {"l1": "r1", "l2": "r2"}, "extra": True}},
        {"body": {"left": LEFT[:1], "right": RIGHT}},
        {"body": {"left": LEFT, "right": RIGHT * 11}},
        {"body": {"left": LEFT + [{"id": "l1", "text": "Repetida"}], "right": RIGHT}},
        {"body": {"left": LEFT, "right": RIGHT + [{"id": "r1", "text": "Repetida"}]}},
        {"body": {"left": LEFT, "right": RIGHT, "extra": []}},
    ],
)
def test_matching_rejections(changes) -> None:
    rejected("matching", **changes)
    check("matching", answer_key={"pairs": {"l1": "r2", "l2": "r1"}})


@pytest.mark.parametrize(
    "changes",
    [
        {"answer_key": {"order": ["c", "a"]}},
        {"answer_key": {"order": ["c", "a", "b", "a"]}},
        {"answer_key": {"order": ["c", "a", "d"]}},
        {"answer_key": {"order": "cab"}},
        {"answer_key": {"order": [], "extra": True}},
        {"body": {"items": OPTIONS[:1]}},
        {"body": {"items": OPTIONS + [{"id": "d", "text": "Cuatro"}] * 18}},
        {"body": {"items": OPTIONS + [{"id": "a", "text": "Repetida"}]}},
    ],
)
def test_ordering_rejections(changes) -> None:
    rejected("ordering", **changes)
