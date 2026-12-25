import pytest
from hypothesis import given
from hypothesis import strategies as st

from ip_hub.domain import identifiers as ids
from ip_hub.domain import similarity as sim
from ip_hub.domain.enums import AlertSeverity
from ip_hub.domain.errors import ValidationFailed


def test_transliteration_and_skeleton():
    assert sim.transliterate("Щука") == "schuka"
    assert sim.normalize("Сол-Нышко!") == "solnyshko"
    assert sim.skeleton("Ксерокс") == sim.skeleton("Xerox")
    assert sim.skeleton("") == ""


def test_compare_cross_script_high():
    score = sim.compare("Ромашка", "ROMASHKA", frozenset({3, 5}), frozenset({3}))
    assert score.severity is AlertSeverity.HIGH
    assert score.textual == 1.0
    assert "скрининг" in score.notice


def test_compare_different_classes_downgraded():
    score = sim.compare("Ромашка", "Romashka", frozenset({3}), frozenset({12}))
    assert score.classes == 0.0
    assert score.severity is AlertSeverity.LOW


def test_compare_containment_and_empty():
    assert sim.compare("Lumina", "Lumina Pro", frozenset({9}), frozenset({9})).textual >= 0.85
    assert sim.compare("!!!", "Lumina", frozenset({9}), frozenset({9})).score == 0.0
    assert sim.class_overlap(frozenset(), frozenset({1})) == 0.0
    medium = sim.compare("Lumina", "Lumora", frozenset({9}), frozenset({9}))
    assert medium.severity is AlertSeverity.MEDIUM


@given(st.text(max_size=20), st.text(max_size=20), st.frozensets(st.integers(1, 45)), st.frozensets(st.integers(1, 45)))
def test_compare_bounds_and_symmetry(a, b, ca, cb):
    left = sim.compare(a, b, ca, cb)
    right = sim.compare(b, a, cb, ca)
    assert 0.0 <= left.score <= 1.0
    assert left.score == right.score


def test_identifiers():
    inn = ids.complete_inn10("000000001")
    assert ids.is_valid_inn(inn)
    assert not ids.is_valid_inn(inn[:-1] + str((int(inn[-1]) + 1) % 10))
    ogrn = ids.complete_ogrn13("100000000001")
    assert ids.is_valid_ogrn(ogrn)
    assert ids.ensure_inn(None) is None
    assert ids.ensure_ogrn(ogrn) == ogrn
    with pytest.raises(ValidationFailed):
        ids.ensure_inn("123")
    with pytest.raises(ValidationFailed):
        ids.ensure_ogrn(ogrn[:-1] + str((int(ogrn[-1]) + 1) % 10))


@pytest.mark.parametrize("value", ["abc", "１２３４５６７８９０", "12345", ""])
def test_identifier_garbage(value):
    assert not ids.is_valid_inn(value)
    assert not ids.is_valid_ogrn(value)


def test_twelve_and_fifteen_digit_forms():
    head = "0000000012"
    first = ids._control(head, ids.INN_12_A)
    second = ids._control(head + str(first), ids.INN_12_B)
    inn12 = f"{head}{first}{second}"
    assert ids.is_valid_inn(inn12)
    assert not ids.is_valid_inn(inn12[:-1] + str((second + 1) % 10))
    ogrnip = "30400000000001"
    ogrnip += str(int(ogrnip) % 13 % 10)
    assert ids.is_valid_ogrn(ogrnip)
    assert not ids.is_valid_ogrn(ogrnip[:-1] + str((int(ogrnip[-1]) + 1) % 10))


@given(st.text(alphabet="0123456789", min_size=9, max_size=9))
def test_completed_inn_always_valid(prefix):
    assert ids.is_valid_inn(ids.complete_inn10(prefix))
