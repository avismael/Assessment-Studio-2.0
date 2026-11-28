from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.grading import domain

SINGLE = {"correct": "a"}
MULTIPLE = {"correct": ["a", "c"]}
TRUE_FALSE = {"correct": True}
SHORT = {"accepted": ["Corazón", "corazon"], "case_sensitive": False}
SHORT_CASED = {"accepted": ["Ana"], "case_sensitive": True}
NUMERIC = {"value": "1.5", "tolerance": "0.25"}
FILL = {
    "blanks": {"b1": ["rojo", "red"], "b2": ["azul"]},
    "case_sensitive": False,
}
FILL_CASED = {"blanks": {"b1": ["Rojo"]}, "case_sensitive": True}
MATCHING = {"pairs": {"l1": "r1", "l2": "r2", "l3": "r3"}}
ORDERING = {"order": ["a", "b", "c", "d"]}


def grade(question_type, key, response, maximum="2.00") -> Decimal:
    return domain.points(question_type, key, response, Decimal(maximum))


def test_single_choice_is_exact_and_all_or_nothing() -> None:
    assert grade("single_choice", SINGLE, {"option_id": "a"}) == Decimal("2.00")
    assert grade("single_choice", SINGLE, {"option_id": "b"}) == Decimal("0.00")
    assert grade("single_choice", SINGLE, {"option_id": "A"}) == Decimal("0.00")
    assert grade("single_choice", SINGLE, {"option_id": 1}) == Decimal("0.00")
    assert grade("single_choice", SINGLE, {"other": "a"}) == Decimal("0.00")
    assert grade("single_choice", SINGLE, ["a"]) == Decimal("0.00")
    assert grade("single_choice", SINGLE, None) == Decimal("0.00")


def test_multiple_choice_uses_exact_set_equality() -> None:
    assert grade("multiple_choice", MULTIPLE, {"option_ids": ["c", "a"]}) == Decimal(
        "2.00"
    )
    assert grade("multiple_choice", MULTIPLE, {"option_ids": ["a", "a", "c"]}) == (
        Decimal("2.00")
    )
    assert grade("multiple_choice", MULTIPLE, {"option_ids": ["a"]}) == Decimal("0.00")
    assert grade("multiple_choice", MULTIPLE, {"option_ids": ["a", "b", "c"]}) == (
        Decimal("0.00")
    )
    assert grade("multiple_choice", MULTIPLE, {"option_ids": "a"}) == Decimal("0.00")
    assert grade("multiple_choice", MULTIPLE, {"option_ids": [1, 2]}) == Decimal("0.00")


def test_true_false_rejects_non_boolean_values() -> None:
    assert grade("true_false", TRUE_FALSE, {"value": True}) == Decimal("2.00")
    assert grade("true_false", TRUE_FALSE, {"value": False}) == Decimal("0.00")
    assert grade("true_false", TRUE_FALSE, {"value": 1}) == Decimal("0.00")
    assert grade("true_false", TRUE_FALSE, {"value": "true"}) == Decimal("0.00")
    assert grade("true_false", TRUE_FALSE, {"correct": True}) == Decimal("0.00")


def test_short_answer_trims_nfc_and_casefolds_when_configured() -> None:
    decomposed = "corazo\u0301n"
    assert grade("short_answer", SHORT, {"text": "  CORAZÓN "}) == Decimal("2.00")
    assert grade("short_answer", SHORT, {"text": decomposed}) == Decimal("2.00")
    assert grade("short_answer", SHORT, {"text": "corazones"}) == Decimal("0.00")
    assert grade("short_answer", SHORT_CASED, {"text": "Ana"}) == Decimal("2.00")
    assert grade("short_answer", SHORT_CASED, {"text": "ana"}) == Decimal("0.00")
    assert grade("short_answer", SHORT_CASED, {"text": "A.a"}) == Decimal("0.00")
    assert grade("short_answer", SHORT, {"text": 5}) == Decimal("0.00")
    broken = {"accepted": "Corazón", "case_sensitive": False}
    assert grade("short_answer", broken, {"text": "Corazón"}) == Decimal("0.00")


def test_numeric_accepts_comma_dot_and_fraction_with_tolerance() -> None:
    for value in ("1.5", "1,5", "3/2", "6/4", " 1.5 "):
        assert grade("numeric", NUMERIC, {"value": value}) == Decimal("2.00")
    assert grade("numeric", NUMERIC, {"value": "1.75"}) == Decimal("2.00")
    assert grade("numeric", NUMERIC, {"value": "1.76"}) == Decimal("0.00")
    assert grade("numeric", NUMERIC, {"value": "1.25"}) == Decimal("2.00")
    for value in (
        "NaN",
        "Infinity",
        "-Infinity",
        "1e3",
        "1,2,3",
        "1.2.3",
        "2/0",
        "/2",
        "1/",
        "",
        "  ",
        True,
        None,
        1.5,
    ):
        assert grade("numeric", NUMERIC, {"value": value}) == Decimal("0.00")
    assert grade("numeric", NUMERIC, {"number": "1.5"}) == Decimal("0.00")


def test_fill_blank_scores_each_blank_once() -> None:
    assert grade(
        "fill_blank", FILL, {"blanks": {"b1": "RED", "b2": "azul"}}, "3.00"
    ) == Decimal("3.00")
    assert grade(
        "fill_blank", FILL, {"blanks": {"b1": "red", "b2": "verde"}}, "3.00"
    ) == Decimal("1.50")
    assert grade("fill_blank", FILL, {"blanks": {"b1": "red"}}, "3.00") == (
        Decimal("1.50")
    )
    assert grade(
        "fill_blank",
        FILL,
        {"blanks": {"b1": "red", "b2": "azul", "b3": "extra"}},
        "3.00",
    ) == Decimal("3.00")
    assert grade(
        "fill_blank", FILL, {"blanks": {"b1": "rojo", "b2": "AZUL"}}, "3.00"
    ) == Decimal("3.00")
    assert grade("fill_blank", FILL_CASED, {"blanks": {"b1": "Rojo"}}) == Decimal(
        "2.00"
    )
    assert grade("fill_blank", FILL_CASED, {"blanks": {"b1": "rojo"}}) == Decimal(
        "0.00"
    )
    assert grade("fill_blank", FILL, {"blanks": []}) == Decimal("0.00")
    assert grade("fill_blank", FILL, {"b1": "red"}) == Decimal("0.00")


def test_matching_and_ordering_use_published_proportions() -> None:
    assert grade("matching", MATCHING, {"pairs": {"l1": "r1"}}) == Decimal("0.67")
    assert grade("matching", MATCHING, {"pairs": {"l1": "r1", "l2": "r2"}}) == Decimal(
        "1.33"
    )
    assert grade(
        "matching", MATCHING, {"pairs": {"l1": "r1", "l2": "r3", "l3": "r2"}}
    ) == Decimal("0.67")
    assert grade(
        "matching",
        MATCHING,
        {"pairs": {"l1": "r1", "l2": "r2", "l3": "r3", "l9": "r9"}},
    ) == Decimal("2.00")
    assert grade("matching", MATCHING, {"pairs": {}}) == Decimal("0.00")

    assert grade("ordering", ORDERING, {"order": ["a", "b", "c", "d"]}) == Decimal(
        "2.00"
    )
    assert grade("ordering", ORDERING, {"order": ["a", "x", "c"]}) == Decimal("1.00")
    assert grade("ordering", ORDERING, {"order": ["x", "b", "c", "d"]}) == Decimal(
        "1.50"
    )
    assert grade("ordering", ORDERING, {"order": ["a", "b", "c", "d", "e"]}) == (
        Decimal("2.00")
    )
    assert grade("ordering", ORDERING, {"order": []}) == Decimal("0.00")
    assert grade("ordering", ORDERING, {"order": "a,b,c,d"}) == Decimal("0.00")


def test_points_quantize_half_up_and_never_leave_the_maximum() -> None:
    assert grade("single_choice", SINGLE, {"option_id": "a"}, "2.50") == Decimal("2.50")
    assert grade("ordering", ORDERING, {"order": ["a", "b", "c", "d"]}, "1.00") == (
        Decimal("1.00")
    )
    assert grade(
        "fill_blank",
        {"blanks": {"b1": ["x"]}, "case_sensitive": True},
        {"blanks": {}},
        "1.00",
    ) == Decimal("0.00")
    assert grade(
        "fill_blank",
        {"blanks": {"b1": ["x"], "b2": ["y"], "b3": ["z"]}, "case_sensitive": True},
        {"blanks": {"b1": "x"}},
        "1.00",
    ) == Decimal("0.33")
    assert grade("unknown_type", SINGLE, {"option_id": "a"}, "5.00") == Decimal("0.00")


def test_attempt_score_is_ten_scale_half_up_and_not_negative() -> None:
    assert domain.attempt_score(Decimal(27), Decimal(36)) == Decimal("7.5")
    assert domain.attempt_score(Decimal(0), Decimal(10)) == Decimal("0.0")
    assert domain.attempt_score(Decimal(1), Decimal(8)) == Decimal("1.3")
    assert domain.attempt_score(Decimal(2), Decimal(3)) == Decimal("6.7")
    assert domain.attempt_score(Decimal(10), Decimal(10)) == Decimal("10.0")
    assert domain.attempt_score(Decimal(0), Decimal(0)) == Decimal("0.0")


def test_manual_points_and_revision_validation() -> None:
    assert domain.manual_points("2.5") == Decimal("2.50")
    assert domain.manual_points("0") == Decimal("0.00")
    for value in ("-0.01", "100.01", True, "1e2", "1.234", None, "NaN", "Infinity"):
        with pytest.raises(domain.InvalidGrade):
            domain.manual_points(value)
    assert domain.manual_revision("pending", None, Decimal(4)) == ("pending", None)
    with pytest.raises(domain.InvalidGrade):
        domain.manual_revision("pending", Decimal(1), Decimal(4))
    with pytest.raises(domain.InvalidGrade):
        domain.manual_revision("confirmed", None, Decimal(4))
    assert domain.manual_revision("confirmed", Decimal("3.5"), Decimal(4)) == (
        "confirmed",
        Decimal("3.50"),
    )
    with pytest.raises(domain.InvalidGrade):
        domain.manual_revision("confirmed", Decimal("4.01"), Decimal(4))
    with pytest.raises(domain.InvalidGrade):
        domain.manual_revision("draft", None, Decimal(4))


def test_metadata_sanitizer_and_csv_formula_protection() -> None:
    sanitized = domain.sanitize_metadata(
        {
            "status": "graded",
            "answer_key": {"correct": "a"},
            "nested": {"response": "secret", "points": 2},
            "items": [{"token": "x", "kept": 1}],
            "raw": object(),
        }
    )
    assert sanitized["status"] == "graded"
    assert "answer_key" not in sanitized
    assert sanitized["nested"] == {"points": 2}
    assert sanitized["items"] == [{"kept": 1}]
    assert isinstance(sanitized["raw"], str)

    for value in ("=1+1", "+cmd", "-2", "@x", "\tcmd", "\x7fcmd"):
        assert domain.csv_cell(value) == "'" + value
    assert domain.csv_cell("00123") == "00123"
    assert domain.csv_cell("Ana") == "Ana"
    assert domain.csv_cell(None) == ""
    assert domain.csv_cell("") == ""


def test_grades_csv_separates_absent_and_pending_and_is_stable() -> None:
    rows = [
        SimpleNamespace(
            external_id="=00123",
            first_name="-Ana",
            last_name="Lopez",
            status="under_review",
            earned_points=Decimal("4.50"),
            max_points=Decimal("10.00"),
            score=None,
        ),
        SimpleNamespace(
            external_id="00124",
            first_name="Beto",
            last_name="Ruiz",
            status="absent",
            earned_points=None,
            max_points=None,
            score=None,
        ),
        SimpleNamespace(
            external_id="00125",
            first_name="Carla",
            last_name="Sur",
            status="graded",
            earned_points=Decimal("7.50"),
            max_points=Decimal("10.00"),
            score=Decimal("7.5"),
        ),
    ]
    text = domain.grades_csv(rows)
    lines = text.split("\r\n")
    assert lines[0] == "external_id,first,last,status,earned,max,score"
    assert lines[1] == "'=00123,'-Ana,Lopez,pending,4.50,10.00,"
    assert lines[2] == "00124,Beto,Ruiz,absent,,,"
    assert lines[3] == "00125,Carla,Sur,graded,7.50,10.00,7.5"
    assert text.endswith("\r\n")
