"""Pydantic models for the books, at the API edge and at the database edge.

Each entity comes in up to three shapes, like request/response DTOs in Spring:

* `XxxIn`: what a caller sends to create one.
* `Xxx`: what is stored and returned. It adds the ID, the owning client and server-computed fields.
* `XxxUpdate`: a partial update; fields left out are not changed.

Every stored entity except `Client` carries `client_id`. The repository layer sets it and
filters on it; callers never choose it.
"""

from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    model_validator,
)

from books.gstin import GSTIN_PATTERN, STATES
from books.money import GST_RATES, ZERO

# --- Field types ------------------------------------------------------------


def _date_from_mongo(value: object) -> object:
    # MongoDB has no date-only type: dates are stored as midnight UTC and come back as datetimes.
    return value.date() if isinstance(value, datetime) else value


def _gst_rate(value: Decimal) -> Decimal:
    if value not in GST_RATES:
        allowed = ", ".join(str(r) for r in sorted(GST_RATES))
        raise ValueError(f"GST rate must be one of {allowed}")
    return value


def _known_state(value: str) -> str:
    if value not in STATES:
        raise ValueError(f"unknown state code {value!r}")
    return value


Day = Annotated[date, BeforeValidator(_date_from_mongo)]
Money = Annotated[Decimal, Field(ge=0, max_digits=15, decimal_places=2)]
Quantity = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=3)]
GstRate = Annotated[Decimal, AfterValidator(_gst_rate)]
Gstin = Annotated[str, Field(pattern=GSTIN_PATTERN, examples=["27AAPFU0939F1ZV"])]
StateCode = Annotated[str, AfterValidator(_known_state)]
ClientId = Annotated[str, Field(pattern=r"^C-[0-9]{3}$", examples=["C-014"])]
EntityId = Annotated[str, Field(min_length=3, max_length=40)]
Period = Annotated[str, Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$", examples=["2026-11"])]
HsnSac = Annotated[str, Field(pattern=r"^[0-9]{4,8}$")]
# GST invoice numbers: at most 16 characters, letters, digits, "-" and "/".
BillNumber = Annotated[str, Field(pattern=r"^[A-Za-z0-9/-]{1,16}$")]


IST = timezone(timedelta(hours=5, minutes=30), "IST")


def utc_now() -> datetime:
    """Now, in UTC, to the millisecond: the precision MongoDB stores, so values round-trip."""
    now = datetime.now(UTC)
    return now.replace(microsecond=now.microsecond // 1000 * 1000)


def today_in_india() -> date:
    """Today's date in India, where every client business is. Due dates are judged on it."""
    return datetime.now(IST).date()


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# --- Clients ----------------------------------------------------------------


class ClientIn(Model):
    id: ClientId
    name: str = Field(min_length=1, max_length=200)
    gstin: Gstin
    uses_purchase_orders: bool = False

    @property
    def state_code(self) -> str:
        return self.gstin[:2]


class Client(ClientIn):
    created_at: datetime


class ClientUpdate(Model):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    uses_purchase_orders: bool | None = None


# --- Ledger heads -----------------------------------------------------------


class LedgerGroup(StrEnum):
    DIRECT_EXPENSE = "direct_expense"
    INDIRECT_EXPENSE = "indirect_expense"
    FIXED_ASSET = "fixed_asset"


class LedgerHeadIn(Model):
    code: str = Field(pattern=r"^[A-Z0-9-]{2,20}$", examples=["RAW-MAT"])
    name: str = Field(min_length=1, max_length=100)
    group: LedgerGroup


class LedgerHead(LedgerHeadIn):
    id: EntityId
    client_id: ClientId


class LedgerHeadUpdate(Model):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    group: LedgerGroup | None = None


# --- Suppliers --------------------------------------------------------------


class MsmeCategory(StrEnum):
    MICRO = "micro"
    SMALL = "small"
    MEDIUM = "medium"


class Msme(Model):
    category: MsmeCategory
    udyam_number: str = Field(pattern=r"^UDYAM-[A-Z]{2}-[0-9]{2}-[0-9]{7}$")


class BankAccount(Model):
    holder_name: str = Field(min_length=1, max_length=200)
    account_number: str = Field(pattern=r"^[0-9]{9,18}$")
    ifsc: str = Field(pattern=r"^[A-Z]{4}0[A-Z0-9]{6}$")


class SupplierIn(Model):
    name: str = Field(min_length=1, max_length=200)
    gstin: Gstin
    email: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=20)
    msme: Msme | None = None
    payment_terms_days: int = Field(default=30, ge=0, le=180)
    bank: BankAccount | None = None


class Supplier(SupplierIn):
    id: EntityId
    client_id: ClientId
    created_at: datetime

    @property
    def is_micro_or_small(self) -> bool:
        return self.msme is not None and self.msme.category in {
            MsmeCategory.MICRO,
            MsmeCategory.SMALL,
        }


class SupplierUpdate(Model):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    gstin: Gstin | None = None
    email: str | None = None
    phone: str | None = None
    msme: Msme | None = None
    payment_terms_days: int | None = Field(default=None, ge=0, le=180)
    bank: BankAccount | None = None


# --- Purchase orders --------------------------------------------------------


class PurchaseOrderStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"
    CANCELLED = "cancelled"


class PurchaseOrderLine(Model):
    description: str = Field(min_length=1, max_length=300)
    hsn_sac: HsnSac
    quantity: Quantity
    unit_price: Money
    gst_rate: GstRate


class PurchaseOrderIn(Model):
    po_number: str = Field(pattern=r"^[A-Za-z0-9/-]{1,20}$")
    supplier_id: EntityId
    order_date: Day
    lines: list[PurchaseOrderLine] = Field(min_length=1, max_length=200)


class PurchaseOrder(PurchaseOrderIn):
    id: EntityId
    client_id: ClientId
    status: PurchaseOrderStatus
    taxable_value: Money
    created_at: datetime


class PurchaseOrderUpdate(Model):
    status: PurchaseOrderStatus | None = None


# --- Bills ------------------------------------------------------------------


class BillStatus(StrEnum):
    NEEDS_REVIEW = "needs_review"
    UNPAID = "unpaid"
    PARTIALLY_PAID = "partially_paid"
    PAID = "paid"
    CANCELLED = "cancelled"


OPEN_BILL_STATUSES = (BillStatus.UNPAID, BillStatus.PARTIALLY_PAID)


class BillLineIn(Model):
    description: str = Field(min_length=1, max_length=300)
    hsn_sac: HsnSac
    ledger_head_code: str = Field(pattern=r"^[A-Z0-9-]{2,20}$")
    quantity: Quantity
    unit_price: Money
    gst_rate: GstRate


class BillLine(BillLineIn):
    taxable_value: Money
    cgst: Money
    sgst: Money
    igst: Money


class BillIn(Model):
    supplier_id: EntityId
    bill_number: BillNumber
    bill_date: Day
    lines: list[BillLineIn] = Field(min_length=1, max_length=200)
    supplier_gstin: Gstin | None = Field(
        default=None,
        description="The GSTIN printed on the bill. Defaults to the supplier's GSTIN.",
    )
    place_of_supply: StateCode | None = Field(
        default=None, description="State code. Defaults to the client's state."
    )
    due_date: Day | None = Field(
        default=None,
        description="Defaults to the supplier's payment terms, capped at 45 days for "
        "micro and small enterprises.",
    )
    purchase_order_id: EntityId | None = None
    needs_review: bool = False
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _due_after_bill(self) -> Self:
        if self.due_date is not None and self.due_date < self.bill_date:
            raise ValueError("due_date cannot be before bill_date")
        return self


class Bill(Model):
    id: EntityId
    client_id: ClientId
    supplier_id: EntityId
    supplier_gstin: Gstin
    bill_number: BillNumber
    bill_date: Day
    due_date: Day
    place_of_supply: StateCode
    purchase_order_id: EntityId | None = None
    lines: list[BillLine]
    taxable_value: Money
    cgst: Money
    sgst: Money
    igst: Money
    total: Money
    amount_paid: Money = ZERO
    status: BillStatus
    notes: str | None = None
    created_at: datetime

    @property
    def outstanding(self) -> Decimal:
        return self.total - self.amount_paid


class BillUpdate(Model):
    """Fields an accountant may correct. Payment status changes only through payments."""

    bill_number: BillNumber | None = None
    bill_date: Day | None = None
    due_date: Day | None = None
    notes: str | None = Field(default=None, max_length=2000)
    status: BillStatus | None = Field(
        default=None, description="Only needs_review, unpaid or cancelled may be set directly."
    )


# --- Payments ---------------------------------------------------------------


class PaymentMode(StrEnum):
    NEFT = "neft"
    RTGS = "rtgs"
    UPI = "upi"
    CHEQUE = "cheque"


class PaymentIn(Model):
    bill_id: EntityId
    paid_on: Day
    amount: Annotated[Decimal, Field(gt=0, max_digits=15, decimal_places=2)]
    mode: PaymentMode
    reference: str = Field(min_length=1, max_length=50)


class Payment(PaymentIn):
    id: EntityId
    client_id: ClientId
    supplier_id: EntityId
    created_at: datetime


# --- Supplier filings -------------------------------------------------------


class SupplierFilingIn(Model):
    """One invoice as a supplier reported it to the GST portal for this client.

    A stand-in for a row of the portal's monthly statement (GSTR-2B). The seed script
    writes these until topic 8's portal agent downloads real ones from the mock portal.
    """

    period: Period
    supplier_gstin: Gstin
    supplier_name: str = Field(min_length=1, max_length=200)
    invoice_number: BillNumber
    invoice_date: Day
    taxable_value: Money
    cgst: Money
    sgst: Money
    igst: Money


class SupplierFiling(SupplierFilingIn):
    id: EntityId
    client_id: ClientId
    loaded_at: datetime
