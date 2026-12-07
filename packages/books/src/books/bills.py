"""Pure bill logic: totals, due dates and payment status. No I/O, so it is easy to test."""

from datetime import date, datetime, timedelta
from decimal import Decimal

from books.models import (
    Bill,
    BillIn,
    BillLine,
    BillLineIn,
    BillStatus,
    Client,
    Supplier,
)
from books.money import NO_TAX, ZERO, GstSplit, line_taxable_value, split_gst

# MSMED Act, section 15: a buyer must pay a micro or small enterprise within the agreed
# period, and never more than 45 days after acceptance; with no agreement, within 15 days.
MSME_MAX_PAYMENT_DAYS = 45


def payment_due_date(bill_date: date, supplier: Supplier) -> date:
    days = supplier.payment_terms_days
    if supplier.is_micro_or_small:
        days = min(days, MSME_MAX_PAYMENT_DAYS)
    return bill_date + timedelta(days=days)


def price_line(line: BillLineIn, *, intra_state: bool) -> BillLine:
    split = split_gst(
        line_taxable_value(line.quantity, line.unit_price), line.gst_rate, intra_state=intra_state
    )
    return BillLine(
        **line.model_dump(),
        taxable_value=split.taxable_value,
        cgst=split.cgst,
        sgst=split.sgst,
        igst=split.igst,
    )


def build_bill(
    data: BillIn, *, bill_id: str, client: Client, supplier: Supplier, created_at: datetime
) -> Bill:
    """Turn a create request into a stored bill, computing every tax amount in `Decimal`."""
    supplier_gstin = data.supplier_gstin or supplier.gstin
    place_of_supply = data.place_of_supply or client.state_code
    intra_state = supplier_gstin[:2] == place_of_supply
    lines = [price_line(line, intra_state=intra_state) for line in data.lines]
    totals = sum(
        (GstSplit(line.taxable_value, line.cgst, line.sgst, line.igst) for line in lines),
        start=NO_TAX,
    )
    return Bill(
        id=bill_id,
        client_id=client.id,
        supplier_id=supplier.id,
        supplier_gstin=supplier_gstin,
        bill_number=data.bill_number,
        bill_date=data.bill_date,
        due_date=data.due_date or payment_due_date(data.bill_date, supplier),
        place_of_supply=place_of_supply,
        purchase_order_id=data.purchase_order_id,
        lines=lines,
        taxable_value=totals.taxable_value,
        cgst=totals.cgst,
        sgst=totals.sgst,
        igst=totals.igst,
        total=totals.total,
        amount_paid=ZERO,
        status=BillStatus.NEEDS_REVIEW if data.needs_review else BillStatus.UNPAID,
        notes=data.notes,
        created_at=created_at,
    )


def status_after_payments(total: Decimal, amount_paid: Decimal) -> BillStatus:
    if amount_paid <= ZERO:
        return BillStatus.UNPAID
    if amount_paid < total:
        return BillStatus.PARTIALLY_PAID
    return BillStatus.PAID
