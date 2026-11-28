"""Independent verifier probes for F2 T4 grading rules (ADR-012). No DB needed."""

from decimal import Decimal

import pytest

from app.grading import domain

MAX16 = Decimal("16.00")


def frac(qtype, key, response):
    return domain.fraction(qtype, key, response)


def pts(qtype, key, response, maximum):
    return domain.points(qtype, key, response, Decimal(maximum))


KEYS = {
    "single_choice": ({"correct": "a"}, {"option_id": "a"}, {"option_id": "b"}),
    "true_false": ({"correct": True}, {"value": True}, {"value": False}),
    "multiple_choice": (
        {"correct": ["a", "c"]},
        {"option_ids": ["a", "c"]},
        {"option_ids": ["a", "b"]},
    ),
    "short_answer": (
        {"accepted": ["Corazón"], "case_sensitive": False},
        {"text": " corazo\u0301n "},
        {"text": "corazon"},
    ),
    "numeric": (
        {"value": "5", "tolerance": "0.5"},
        {"value": "5,5"},
        {"value": "6"},
    ),
    "fill_blank": (
        {
            "blanks": {"b1": ["rojo"], "b2": ["azul"], "b3": ["verde"]},
            "case_sensitive": False,
        },
        {"blanks": {"b1": "ROJO", "b2": "azul", "b3": "verde"}},
        {"blanks": {"b1": "x", "b2": "y", "b3": "z"}},
    ),
    "matching": (
        {"pairs": {"l1": "r1", "l2": "r2", "l3": "r3", "l4": "r4"}},
        {"pairs": {"l1": "r1", "l2": "r2", "l3": "r3", "l4": "r4"}},
        {"pairs": {"l1": "r2", "l2": "r1", "l3": "r4", "l4": "r3"}},
    ),
    "ordering": (
        {"order": ["a", "b", "c", "d"]},
        {"order": ["a", "b", "c", "d"]},
        {"order": ["d", "c", "b", "a"]},
    ),
}


@pytest.mark.parametrize("qtype", sorted(KEYS))
def test_all_types_correct_and_incorrect(qtype):
    key, good, bad = KEYS[qtype]
    assert frac(qtype, key, good) == Decimal(1)
    assert frac(qtype, key, bad) == Decimal(0)
    assert pts(qtype, key, good, "2.00") == Decimal("2.00")
    assert pts(qtype, key, bad, "2.00") == Decimal("0.00")


def test_partial_fractions_only_where_the_rule_is_proportional():
    key = {"blanks": {"b1": ["x"], "b2": ["y"], "b3": ["z"]}, "case_sensitive": False}
    assert frac("fill_blank", key, {"blanks": {"b1": "x"}}) == Decimal(1) / 3
    assert frac(
        "matching",
        {"pairs": {"a": "1", "b": "2", "c": "3", "d": "4"}},
        {"pairs": {"a": "1", "b": "2", "c": "x", "d": "y"}},
    ) == Decimal("0.5")
    assert frac(
        "ordering", {"order": ["a", "b", "c", "d"]}, {"order": ["a", "b", "x", "y"]}
    ) == Decimal("0.5")
    # Exact-only types give no partial credit for a subset of the key.
    assert frac(
        "multiple_choice", {"correct": ["a", "c"]}, {"option_ids": ["a"]}
    ) == Decimal(0)


def test_no_negative_and_never_above_max():
    for qtype, (key, good, _bad) in KEYS.items():
        for response in (good, None, {}, {"blanks": {"b1": "x"}}, {"pairs": {}}):
            value = pts(qtype, key, response, "2.00")
            assert Decimal(0) <= value <= Decimal("2.00")


def test_numeric_parsing_and_tolerance_boundaries():
    key = {"value": "5", "tolerance": "0.5"}
    assert frac("numeric", key, {"value": "5.5"}) == 1  # inclusive
    assert frac("numeric", key, {"value": "4.5"}) == 1
    assert frac("numeric", key, {"value": "5.5000000000000000000000000001"}) == 0
    assert frac("numeric", key, {"value": "1e3"}) == 0
    assert frac("numeric", key, {"value": "NaN"}) == 0
    assert frac("numeric", key, {"value": "Infinity"}) == 0
    assert frac("numeric", key, {"value": "abc"}) == 0
    assert frac("numeric", key, {"value": "1/0"}) == 0
    assert frac("numeric", key, {"value": " 5 "}) == 1
    assert frac("numeric", key, {"value": 5}) == 0  # non-string is malformed
    assert frac("numeric", {"value": "2", "tolerance": "0.6"}, {"value": "3/2"}) == 1
    assert frac("numeric", {"value": "1", "tolerance": "-0.1"}, {"value": "1"}) == 0


def test_short_answer_nfc_casefold_aliases_no_regex():
    key = {"accepted": ["Árbol", "tree"], "case_sensitive": False}
    assert frac("short_answer", key, {"text": "  A\u0301RBOL "}) == 1
    assert frac("short_answer", key, {"text": "TREE"}) == 1
    assert frac("short_answer", key, {"text": "arbol"}) == 0  # accent differs
    assert (
        frac(
            "short_answer",
            {"accepted": ["Arbol"], "case_sensitive": True},
            {"text": "arbol"},
        )
        == 0
    )
    assert (
        frac(
            "short_answer",
            {"accepted": ["a.*"], "case_sensitive": False},
            {"text": "abc"},
        )
        == 0
    )


def test_score_and_point_quantization():
    assert domain.attempt_score(Decimal("27"), Decimal("36")) == Decimal("7.5")
    assert domain.attempt_score(Decimal("3"), Decimal("8")) == Decimal("3.8")  # half-up
    assert domain.attempt_score(Decimal("0"), Decimal("36")) == Decimal("0.0")
    assert domain.attempt_score(Decimal("36"), Decimal("36")) == Decimal("10.0")
    assert domain.attempt_score(Decimal("3.17"), MAX16) == Decimal("2.0")
    assert domain.attempt_score(Decimal("1"), Decimal("16")) == Decimal("0.6")
    assert pts(
        "fill_blank",
        {"blanks": {"a": ["x"], "b": ["y"], "c": ["z"]}, "case_sensitive": False},
        {"blanks": {"a": "x"}},
        "1.00",
    ) == Decimal("0.33")
    assert pts(
        "fill_blank",
        {"blanks": {"a": ["x"], "b": ["y"], "c": ["z"]}, "case_sensitive": False},
        {"blanks": {"a": "x"}},
        "0.10",
    ) == Decimal("0.03")


def test_manual_point_validation():
    assert domain.manual_points("0") == Decimal("0.00")
    assert domain.manual_points(0) == Decimal("0.00")
    assert domain.manual_points("1.5") == Decimal("1.50")
    for bad in ("-0.01", "100.01", "1.234", "1e2", True, None, "NaN", "Infinity", {}):
        with pytest.raises(domain.InvalidGrade):
            domain.manual_points(bad)
    with pytest.raises(domain.InvalidGrade):
        domain.manual_revision("pending", "1.00", Decimal("2.00"))
    with pytest.raises(domain.InvalidGrade):
        domain.manual_revision("confirmed", None, Decimal("2.00"))
    with pytest.raises(domain.InvalidGrade):
        domain.manual_revision("confirmed", "2.01", Decimal("2.00"))
    assert domain.manual_revision("pending", None, Decimal("2")) == ("pending", None)
    assert domain.manual_revision("confirmed", "1.00", Decimal("100")) == (
        "confirmed",
        Decimal("1.00"),
    )


class Row:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def test_csv_pending_absent_zero_and_formula_guards():
    rows = [
        Row(
            external_id="00123",
            first_name="Ana",
            last_name="Lopez",
            status="graded",
            earned_points=Decimal("0.00"),
            max_points=Decimal("16.00"),
            score=Decimal("0.0"),
        ),
        Row(
            external_id="00124",
            first_name="Beto",
            last_name="Ruiz",
            status="under_review",
            earned_points=None,
            max_points=None,
            score=None,
        ),
        Row(
            external_id="00125",
            first_name="Carla",
            last_name="Sur",
            status="absent",
            earned_points=None,
            max_points=None,
            score=None,
        ),
    ]
    text = domain.grades_csv(rows)
    lines = text.splitlines()
    assert lines[0] == "external_id,first,last,status,earned,max,score"
    assert lines[1] == "00123,Ana,Lopez,graded,0.00,16.00,0.0"
    assert lines[2] == "00124,Beto,Ruiz,pending,,,"
    assert lines[3] == "00125,Carla,Sur,absent,,,"
    assert domain.csv_cell("=1+1") == "'=1+1"
    assert domain.csv_cell("+1") == "'+1"
    assert domain.csv_cell("-1") == "'-1"
    assert domain.csv_cell("@cmd") == "'@cmd"
    assert domain.csv_cell("\tx") == "'\tx"
    assert domain.csv_cell("normal") == "normal"


def test_sanitize_metadata_drops_secrets():
    meta = domain.sanitize_metadata(
        {
            "Answer_Key": "a",
            "correct": "a",
            "response": "x",
            "nie": "00123",
            "order": [1],
            "note": {"keep": "yes", "token": "t"},
            "count": 3,
        }
    )
    assert meta == {"note": {"keep": "yes"}, "count": 3}
