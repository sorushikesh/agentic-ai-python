import random

import pytest

from books.gstin import check_character, has_gstin_shape, is_valid_gstin
from books.seed.generate import mistype_gstin


@pytest.mark.parametrize("gstin", ["27AAPFU0939F1ZV", "29AAGCB7383J1Z4"])
def test_published_examples_are_valid(gstin: str) -> None:
    assert is_valid_gstin(gstin)
    assert check_character(gstin[:14]) == gstin[14]


@pytest.mark.parametrize(
    ("gstin", "shape_ok"),
    [
        ("27AAPFU0939F1ZW", True),  # wrong check character
        ("27AAPFU9039F1ZV", True),  # two digits transposed
        ("99AAPFU0939F1ZV", True),  # no such state
        ("27AAPFU0939F1Z", False),  # too short
        ("27aapfu0939f1zv", False),  # lower case
        ("27AAPFU0939F0ZV", False),  # entity number 0
        ("27AAPFU0939F1YV", False),  # 14th character must be Z
    ],
)
def test_invalid_gstins(gstin: str, shape_ok: bool) -> None:
    assert has_gstin_shape(gstin) is shape_ok
    assert not is_valid_gstin(gstin)


def test_mistyped_gstin_keeps_shape_and_state_but_fails_checksum() -> None:
    rng = random.Random(1)
    for _ in range(200):
        wrong = mistype_gstin("27AAPFU0939F1ZV", rng)
        assert has_gstin_shape(wrong)
        assert wrong[:2] == "27"
        assert not is_valid_gstin(wrong)


def test_check_character_needs_14_characters() -> None:
    with pytest.raises(ValueError, match="14 characters"):
        check_character("27AAPFU0939F1")
