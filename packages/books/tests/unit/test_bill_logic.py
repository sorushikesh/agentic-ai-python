from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from books.bills import build_bill, payment_due_date, status_after_payments
from books.models import (
    BillIn,
    BillLineIn,
    BillStatus,
    Client,
    Msme,
    MsmeCategory,
    Supplier,
)

D = Decimal
NOW = datetime(2026, 11, 20, tzinfo=UTC)
CLIENT = Client(
    id="C-014",
    name="Test Components Pvt Ltd",
    gstin="33AAACT1234A1Z5",
    uses_purchase_orders=True,
    created_at=NOW,
)


def supplier(
    gstin: str = "33AABCS1234B1Z1", terms: int = 30, msme: MsmeCategory | None = None
) -> Supplier:
    return Supplier(
        id="SUP-1",
        client_id="C-014",
        name="Supplier",
        gstin=gstin,
        payment_terms_days=terms,
        msme=None if msme is None else Msme(category=msme, udyam_number="UDYAM-TN-01-0000001"),
        created_at=NOW,
    )


def bill_in(**changes: object) -> BillIn:
    data: dict[str, object] = {
        "supplier_id": "SUP-1",
        "bill_number": "INV-0001",
        "bill_date": date(2026, 11, 1),
        "lines": [
            BillLineIn(
                description="MS round bar",
                hsn_sac="7214",
                ledger_head_code="RAW-MAT",
                quantity=D("1500"),
                unit_price=D("52.50"),
                gst_rate=D("18"),
            ),
            BillLineIn(
                description="Transport bhada",
                hsn_sac="996511",
                ledger_head_code="FREIGHT-IN",
                quantity=D("1"),
                unit_price=D("12.50"),
                gst_rate=D("5"),
            ),
        ],
    }
    return BillIn.model_validate(data | changes)


def test_intra_state_bill_splits_cgst_and_sgst() -> None:
    bill = build_bill(
        bill_in(), bill_id="BILL-1", client=CLIENT, supplier=supplier(), created_at=NOW
    )
    # 78750.00 @ 18% -> 7087.50 + 7087.50; 12.50 @ 5% -> 0.31 + 0.31
    assert bill.taxable_value == D("78762.50")
    assert (bill.cgst, bill.sgst, bill.igst) == (D("7087.81"), D("7087.81"), D("0.00"))
    assert bill.total == D("92938.12")
    assert bill.place_of_supply == "33"
    assert bill.status == BillStatus.UNPAID


def test_inter_state_bill_charges_igst() -> None:
    bill = build_bill(
        bill_in(),
        bill_id="BILL-1",
        client=CLIENT,
        supplier=supplier(gstin="29AABCS1234B1Z1"),
        created_at=NOW,
    )
    # 78750.00 @ 18% -> 14175.00; 12.50 @ 5% -> 0.63
    assert (bill.cgst, bill.sgst, bill.igst) == (D("0.00"), D("0.00"), D("14175.63"))
    assert bill.total == D("92938.13")


def test_gstin_printed_on_the_bill_decides_the_split() -> None:
    bill = build_bill(
        bill_in(supplier_gstin="29AABCS1234B1Z1"),
        bill_id="BILL-1",
        client=CLIENT,
        supplier=supplier(),
        created_at=NOW,
    )
    assert bill.supplier_gstin == "29AABCS1234B1Z1"
    assert bill.igst > 0


@pytest.mark.parametrize(
    ("terms", "msme", "due"),
    [
        (30, None, date(2026, 12, 1)),
        (60, None, date(2026, 12, 31)),
        (60, MsmeCategory.MEDIUM, date(2026, 12, 31)),  # medium enterprises are not covered
        (60, MsmeCategory.SMALL, date(2026, 12, 16)),  # capped at 45 days
        (60, MsmeCategory.MICRO, date(2026, 12, 16)),
        (15, MsmeCategory.MICRO, date(2026, 11, 16)),  # shorter agreed terms stand
    ],
)
def test_payment_due_date(terms: int, msme: MsmeCategory | None, due: date) -> None:
    assert payment_due_date(date(2026, 11, 1), supplier(terms=terms, msme=msme)) == due


def test_explicit_due_date_is_kept() -> None:
    bill = build_bill(
        bill_in(due_date=date(2026, 11, 5)),
        bill_id="BILL-1",
        client=CLIENT,
        supplier=supplier(),
        created_at=NOW,
    )
    assert bill.due_date == date(2026, 11, 5)


def test_due_date_before_bill_date_is_rejected() -> None:
    with pytest.raises(ValidationError, match="due_date"):
        bill_in(due_date=date(2026, 10, 1))


@pytest.mark.parametrize(
    ("paid", "status"),
    [("0", BillStatus.UNPAID), ("0.01", BillStatus.PARTIALLY_PAID), ("100.00", BillStatus.PAID)],
)
def test_status_after_payments(paid: str, status: BillStatus) -> None:
    assert status_after_payments(D("100.00"), D(paid)) == status


def test_line_rejects_rate_that_is_not_a_gst_rate() -> None:
    with pytest.raises(ValidationError, match="GST rate"):
        BillLineIn(
            description="x",
            hsn_sac="7214",
            ledger_head_code="RAW-MAT",
            quantity=D("1"),
            unit_price=D("1"),
            gst_rate=D("17"),
        )


def test_money_rejects_fractions_of_a_paisa() -> None:
    with pytest.raises(ValidationError, match="decimal places"):
        BillLineIn(
            description="x",
            hsn_sac="7214",
            ledger_head_code="RAW-MAT",
            quantity=D("1"),
            unit_price=D("1.005"),
            gst_rate=D("18"),
        )
