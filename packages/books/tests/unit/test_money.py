"""GST arithmetic against reference values worked out by hand.

Every expected value is written as a string literal, so the test cannot inherit a float
rounding error from the code it checks.
"""

from decimal import Decimal

import pytest

from books.money import GstSplit, line_taxable_value, split_gst, to_paise

D = Decimal


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        ("0.005", "0.01"),  # half-up, not banker's rounding
        ("0.015", "0.02"),
        ("0.025", "0.03"),  # round-half-even would give 0.02
        ("2.675", "2.68"),  # the float 2.675 is 2.67499999..., Decimal is exact
        ("-0.005", "-0.01"),
        ("100", "100.00"),
    ],
)
def test_to_paise_rounds_half_up(amount: str, expected: str) -> None:
    assert to_paise(D(amount)) == D(expected)
    assert str(to_paise(D(amount))) == expected


@pytest.mark.parametrize(
    ("taxable", "rate", "intra", "cgst", "sgst", "igst", "total"),
    [
        # Intra-state: rate split equally between CGST and SGST.
        ("1000.00", "18", True, "90.00", "90.00", "0.00", "1180.00"),
        ("1000.00", "5", True, "25.00", "25.00", "0.00", "1050.00"),
        ("999.99", "18", True, "90.00", "90.00", "0.00", "1179.99"),  # 89.9991 -> 90.00
        ("12.50", "5", True, "0.31", "0.31", "0.00", "13.12"),  # 0.3125 -> 0.31
        ("1.00", "0.25", True, "0.00", "0.00", "0.00", "1.00"),  # 0.00125 -> 0.00
        ("250000.00", "40", True, "50000.00", "50000.00", "0.00", "350000.00"),
        # Inter-state: the full rate as IGST.
        ("1000.00", "18", False, "0.00", "0.00", "180.00", "1180.00"),
        ("999.99", "18", False, "0.00", "0.00", "180.00", "1179.99"),  # 179.9982 -> 180.00
        ("12.50", "5", False, "0.00", "0.00", "0.63", "13.13"),  # 0.625 -> 0.63
        ("1.00", "0.25", False, "0.00", "0.00", "0.00", "1.00"),
        ("3333.33", "3", False, "0.00", "0.00", "100.00", "3433.33"),  # 99.9999 -> 100.00
        # Zero-rated.
        ("5400.00", "0", True, "0.00", "0.00", "0.00", "5400.00"),
    ],
)
def test_split_gst_reference_values(
    taxable: str, rate: str, intra: bool, cgst: str, sgst: str, igst: str, total: str
) -> None:
    split = split_gst(D(taxable), D(rate), intra_state=intra)
    assert (split.cgst, split.sgst, split.igst) == (D(cgst), D(sgst), D(igst))
    assert split.total == D(total)


def test_cgst_plus_sgst_can_differ_from_igst_by_a_paisa() -> None:
    # Rounding each half separately is how invoices are printed, and it matters when the
    # reconciliation in topic 7 compares an intra-state bill with an inter-state filing.
    intra = split_gst(D("12.50"), D("5"), intra_state=True)
    inter = split_gst(D("12.50"), D("5"), intra_state=False)
    assert intra.tax == D("0.62")
    assert inter.tax == D("0.63")


def test_split_rejects_a_rate_that_is_not_a_gst_rate() -> None:
    with pytest.raises(ValueError, match="not a GST rate"):
        split_gst(D("100"), D("17"), intra_state=True)


def test_float_would_get_it_wrong() -> None:
    # The reason money is never a float: 1.10 * 3 in binary floating point is 3.3000000000000003.
    assert 1.10 * 3 != 3.30
    assert line_taxable_value(D("3"), D("1.10")) == D("3.30")


def test_splits_add_up() -> None:
    lines = [
        split_gst(D("1000.00"), D("18"), intra_state=True),
        split_gst(D("12.50"), D("5"), intra_state=True),
    ]
    total = lines[0] + lines[1]
    assert total == GstSplit(D("1012.50"), D("90.31"), D("90.31"), D("0.00"))
    assert total.total == D("1193.12")


@pytest.mark.parametrize(
    ("quantity", "price", "expected"),
    [
        ("3", "1.10", "3.30"),
        ("2.5", "33.33", "83.33"),
        ("0.125", "10.00", "1.25"),
        ("1500", "52.50", "78750.00"),
    ],
)
def test_line_taxable_value(quantity: str, price: str, expected: str) -> None:
    assert line_taxable_value(D(quantity), D(price)) == D(expected)
