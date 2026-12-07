"""Generate synthetic books: pure and deterministic, so the same seed gives the same books.

Nothing here touches the database; `books.seed.load` writes what this returns. Every ID
and timestamp comes from the seeded random generator or from the bill dates, never from
the clock, so two runs with the same `SeedConfig` produce identical documents.

On top of ordinary, well-behaved books it plants the awkward cases later topics need, and
records each one as a `SeedCase` (the answer key):

* wrong_gstin: a supplier's GSTIN mistyped in the books (supplier master or a single bill)
* missing_from_filing: a bill the supplier never reported to the GST portal
* tax_mismatch: a bill the supplier reported with a different amount
* missing_from_books: an invoice the supplier reported that was never entered
* near_duplicate: the same bill entered twice, with a changed number and date
* overdue_msme: an unpaid bill to a micro or small supplier past the 45-day limit
"""

import random
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from enum import StrEnum

from faker import Faker
from pydantic import Field

from books.bills import build_bill, payment_due_date
from books.gstin import STATES, check_character, is_valid_gstin
from books.models import (
    IST,
    BankAccount,
    Bill,
    BillIn,
    BillLineIn,
    BillStatus,
    Client,
    ClientId,
    EntityId,
    LedgerHead,
    Model,
    Msme,
    MsmeCategory,
    Payment,
    PaymentMode,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseOrderStatus,
    Supplier,
    SupplierFiling,
)
from books.money import ZERO, line_taxable_value, split_gst, to_paise
from books.repository import (
    BILLS,
    ID_PREFIXES,
    LEDGER_HEADS,
    PAYMENTS,
    PURCHASE_ORDERS,
    SEED_CASES,
    SUPPLIER_FILINGS,
    SUPPLIERS,
)
from books.seed.catalog import (
    COMMON_LEDGER_HEADS,
    INDUSTRIES,
    SERVICE_SUPPLIERS,
    Item,
    SupplierKind,
)

UDYAM_STATE = {
    "06": "HR", "07": "DL", "08": "RJ", "09": "UP", "19": "WB", "23": "MP",
    "24": "GJ", "27": "MH", "29": "KA", "32": "KL", "33": "TN", "36": "TS",
}  # fmt: skip
BANKS = ("HDFC", "ICIC", "SBIN", "UTIB", "KKBK", "PUNB", "BARB", "CNRB")


class CaseKind(StrEnum):
    WRONG_GSTIN = "wrong_gstin"
    MISSING_FROM_FILING = "missing_from_filing"
    TAX_MISMATCH = "tax_mismatch"
    MISSING_FROM_BOOKS = "missing_from_books"
    NEAR_DUPLICATE = "near_duplicate"
    OVERDUE_MSME = "overdue_msme"


class SeedCase(Model):
    """One planted awkward case. Stored in `seed_cases`, which the API does not expose."""

    id: EntityId
    client_id: ClientId
    kind: CaseKind
    bill_id: str | None = None
    related_bill_id: str | None = None
    supplier_id: str | None = None
    detail: str = Field(min_length=1)


@dataclass(frozen=True, slots=True)
class ClientSpec:
    id: str
    industry: str
    state_code: str
    uses_purchase_orders: bool
    suppliers: int
    bills_per_month: int


DEFAULT_CLIENTS: tuple[ClientSpec, ...] = (
    ClientSpec("C-011", "textiles", "27", uses_purchase_orders=True, suppliers=12,
               bills_per_month=16),
    ClientSpec("C-012", "software", "29", uses_purchase_orders=False, suppliers=10,
               bills_per_month=12),
    ClientSpec("C-013", "chemicals", "24", uses_purchase_orders=True, suppliers=12,
               bills_per_month=18),
    ClientSpec("C-014", "auto_parts", "33", uses_purchase_orders=True, suppliers=16,
               bills_per_month=24),
    ClientSpec("C-015", "restaurant", "07", uses_purchase_orders=False, suppliers=12,
               bills_per_month=20),
    ClientSpec("C-016", "pharma", "36", uses_purchase_orders=True, suppliers=12,
               bills_per_month=18),
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class SeedConfig:
    seed: int = 7
    # The day the books are "as of". Fixed rather than today, so the seed is repeatable;
    # bills cover the `months` whole months before this date's month.
    as_of: date = date(2026, 12, 1)
    months: int = 4
    clients: tuple[ClientSpec, ...] = DEFAULT_CLIENTS


@dataclass
class ClientBooksSeed:
    client: Client
    ledger_heads: list[LedgerHead] = field(default_factory=list)
    suppliers: list[Supplier] = field(default_factory=list)
    purchase_orders: list[PurchaseOrder] = field(default_factory=list)
    bills: list[Bill] = field(default_factory=list)
    payments: list[Payment] = field(default_factory=list)
    filings: list[SupplierFiling] = field(default_factory=list)
    cases: list[SeedCase] = field(default_factory=list)


def generate(config: SeedConfig | None = None) -> list[ClientBooksSeed]:
    config = config or SeedConfig()
    rng = random.Random(config.seed)
    fake = Faker("en_IN")
    fake.seed_instance(config.seed)
    months = _months_before(config.as_of, config.months)
    return [
        _ClientGenerator(spec, rng, fake, months, config.as_of).run() for spec in config.clients
    ]


def _months_before(as_of: date, count: int) -> list[date]:
    """First days of the `count` whole months before `as_of`'s month, oldest first."""
    firsts: list[date] = []
    day = as_of.replace(day=1)
    for _ in range(count):
        day = (day - timedelta(days=1)).replace(day=1)
        firsts.append(day)
    return firsts[::-1]


def _month_end(day: date) -> date:
    """The last day of `day`'s month."""
    return (day.replace(day=1) + timedelta(days=32)).replace(day=1) - timedelta(days=1)


def _period(day: date) -> str:
    return f"{day:%Y-%m}"


def _at(day: date, hour: int) -> datetime:
    """A deterministic timestamp on `day`, in IST, as UTC."""
    return datetime.combine(day, time(hour), tzinfo=IST).astimezone(UTC)


def mistype_gstin(gstin: str, rng: random.Random) -> str:
    """A GSTIN with the right shape and state but a typo that fails the checksum."""
    while True:
        chars = list(gstin)
        if rng.random() < 0.5:
            # Swap two adjacent digits of the PAN's numeric part (positions 7-10).
            i = rng.randint(7, 9)
            chars[i], chars[i + 1] = chars[i + 1], chars[i]
        else:
            # A wrong check character.
            chars[14] = rng.choice(
                [c for c in "0123456789ABCDEFGHJKLMNPQRTUVWXYZ" if c != gstin[14]]
            )
        wrong = "".join(chars)
        if wrong != gstin and not is_valid_gstin(wrong):
            return wrong


class _ClientGenerator:
    def __init__(
        self, spec: ClientSpec, rng: random.Random, fake: Faker, months: list[date], as_of: date
    ) -> None:
        self.spec = spec
        self.rng = rng
        self.fake = fake
        self.months = months
        self.as_of = as_of
        self.industry = INDUSTRIES[spec.industry]
        self.true_gstin: dict[str, str] = {}  # supplier ID -> its real GSTIN
        self.bill_counters: dict[str, int] = {}
        self.bill_formats: dict[str, str] = {}
        self.kinds: dict[str, SupplierKind] = {}  # supplier ID -> what it sells
        # Bookkeeping for the planted cases.
        self.case_bills: set[str] = set()
        self.missing_from_filing: set[str] = set()
        self.tax_mismatch: dict[str, Decimal] = {}
        self.overdue_msme: set[str] = set()
        self.duplicates: set[str] = set()
        self.unentered_invoice: tuple[Supplier, str, date] | None = None
        self.client = Client(
            id=spec.id,
            name=f"{fake.last_name()} {self.industry.trade} Pvt Ltd",
            gstin=self._gstin(spec.state_code, "C", "A"),
            uses_purchase_orders=spec.uses_purchase_orders,
            created_at=_at(months[0] - timedelta(days=90), 10),
        )
        self.out = ClientBooksSeed(client=self.client)

    # --- ids and identifiers -------------------------------------------------

    def _id(self, collection: str) -> str:
        return f"{ID_PREFIXES[collection]}-{self.rng.getrandbits(48):012x}"

    def _gstin(self, state: str, pan_type: str, initial: str) -> str:
        letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        pan = (
            "".join(self.rng.choice(letters) for _ in range(3))
            + pan_type
            + (initial if initial in letters else "X")
            + f"{self.rng.randint(0, 9999):04d}"
            + self.rng.choice(letters)
        )
        first14 = f"{state}{pan}1Z"
        return first14 + check_character(first14)

    # --- master data ---------------------------------------------------------

    def run(self) -> ClientBooksSeed:
        self._ledger_heads()
        self._suppliers()
        for month in self.months:
            self._month(month)
        self._plant_cases()
        self._pay_bills()
        self._file_bills()
        return self.out

    def _ledger_heads(self) -> None:
        for code, name, group in (*self.industry.ledger_heads, *COMMON_LEDGER_HEADS):
            self.out.ledger_heads.append(
                LedgerHead(
                    id=self._id(LEDGER_HEADS),
                    client_id=self.client.id,
                    code=code,
                    name=name,
                    group=group,
                )
            )

    def _suppliers(self) -> None:
        kinds = list(self.industry.suppliers) + list(SERVICE_SUPPLIERS)
        # Every industry supplier at least once, then fill up with more of the goods suppliers.
        extra = self.spec.suppliers - len(kinds)
        kinds += [self.rng.choice(self.industry.suppliers) for _ in range(max(extra, 0))]
        for index, kind in enumerate(kinds):
            # The first three suppliers are always micro or small, so every client has some.
            self._supplier(kind, msme_first=index < 3)

    def _supplier(self, kind: SupplierKind, *, msme_first: bool) -> None:
        surname = self.fake.last_name()
        name = (
            f"{self.fake.first_name()} {surname}"
            if kind.pan_type == "P"
            else f"{surname} {kind.trade}" + ("" if kind.pan_type == "F" else " Pvt Ltd")
        )
        state = (
            self.spec.state_code
            if self.rng.random() < 0.65
            else self.rng.choice([s for s in STATES if s != self.spec.state_code])
        )
        gstin = self._gstin(state, kind.pan_type, surname[0].upper())
        roll = self.rng.random()
        msme: Msme | None = None
        if msme_first or roll < 0.45:
            category = MsmeCategory.MICRO if self.rng.random() < 0.6 else MsmeCategory.SMALL
            msme = Msme(category=category, udyam_number=self._udyam(state))
        elif roll < 0.55:
            msme = Msme(category=MsmeCategory.MEDIUM, udyam_number=self._udyam(state))
        supplier_id = self._id(SUPPLIERS)
        slug = "".join(c for c in surname.lower() if c.isalpha())
        supplier = Supplier(
            id=supplier_id,
            client_id=self.client.id,
            name=name,
            gstin=gstin,
            email=f"accounts.{slug}{self.rng.randint(1, 99)}@example.com",
            phone=f"+91 9{self.rng.randint(100000000, 999999999)}",
            msme=msme,
            payment_terms_days=self.rng.choice([15, 30, 30, 45, 60]),
            bank=BankAccount(
                holder_name=name,
                account_number=str(self.rng.randint(10**10, 10**14)),
                ifsc=f"{self.rng.choice(BANKS)}0{self.rng.randint(0, 999999):06d}",
            ),
            created_at=self.client.created_at,
        )
        self.true_gstin[supplier_id] = gstin
        self.bill_formats[supplier_id] = self.rng.choice(
            ["INV-{n:04d}", "{n}", "TI/{fy}/{n:03d}", "GST-{n:05d}", "{initial}{n:04d}"]
        )
        self.bill_counters[supplier_id] = self.rng.randint(1, 400)
        self.out.suppliers.append(supplier)
        self.kinds[supplier_id] = kind

    def _udyam(self, state: str) -> str:
        district, serial = self.rng.randint(1, 40), self.rng.randint(0, 9999999)
        return f"UDYAM-{UDYAM_STATE[state]}-{district:02d}-{serial:07d}"

    # --- bills ---------------------------------------------------------------

    def _month(self, first: date) -> None:
        last = _month_end(first)
        for _ in range(self.spec.bills_per_month):
            supplier = self.rng.choice(self.out.suppliers)
            bill_date = first + timedelta(days=self.rng.randint(0, (last - first).days))
            self._bill(supplier, bill_date)

    def _next_bill_number(self, supplier: Supplier, bill_date: date) -> str:
        self.bill_counters[supplier.id] += 1
        fy_start = bill_date.year if bill_date.month >= 4 else bill_date.year - 1
        return self.bill_formats[supplier.id].format(
            n=self.bill_counters[supplier.id],
            fy=f"{fy_start % 100:02d}-{(fy_start + 1) % 100:02d}",
            initial=supplier.name[0].upper(),
        )

    def _lines(self, kind: SupplierKind) -> list[BillLineIn]:
        chosen: list[Item] = self.rng.sample(kind.items, k=self.rng.randint(1, len(kind.items)))
        return [
            BillLineIn(
                description=item.description,
                hsn_sac=item.hsn_sac,
                ledger_head_code=item.ledger_head,
                quantity=Decimal(self.rng.randint(*item.quantity_range)),
                unit_price=Decimal(
                    f"{self.rng.randint(*item.price_range)}.{self.rng.choice(['00', '50'])}"
                ),
                gst_rate=item.gst_rate,
            )
            for item in chosen
        ]

    def _bill(self, supplier: Supplier, bill_date: date) -> Bill:
        kind = self.kinds[supplier.id]
        lines = self._lines(kind)
        po_id = None
        if self.client.uses_purchase_orders and kind.goods and self.rng.random() < 0.75:
            po_id = self._purchase_order(supplier, bill_date, lines)
        bill = build_bill(
            BillIn(
                supplier_id=supplier.id,
                bill_number=self._next_bill_number(supplier, bill_date),
                bill_date=bill_date,
                lines=lines,
                purchase_order_id=po_id,
            ),
            bill_id=self._id(BILLS),
            client=self.client,
            supplier=supplier,
            created_at=_at(min(bill_date + timedelta(days=self.rng.randint(0, 4)), self.as_of), 11),
        )
        self.out.bills.append(bill)
        return bill

    def _purchase_order(self, supplier: Supplier, bill_date: date, lines: list[BillLineIn]) -> str:
        order_date = bill_date - timedelta(days=self.rng.randint(3, 20))
        po_id = self._id(PURCHASE_ORDERS)
        self.out.purchase_orders.append(
            PurchaseOrder(
                id=po_id,
                client_id=self.client.id,
                po_number=f"PO/{order_date:%y%m}/{len(self.out.purchase_orders) + 1:04d}",
                supplier_id=supplier.id,
                order_date=order_date,
                lines=[
                    PurchaseOrderLine(
                        description=line.description,
                        hsn_sac=line.hsn_sac,
                        quantity=line.quantity,
                        unit_price=line.unit_price,
                        gst_rate=line.gst_rate,
                    )
                    for line in lines
                ],
                status=PurchaseOrderStatus.CLOSED,
                taxable_value=sum(
                    (line_taxable_value(line.quantity, line.unit_price) for line in lines),
                    start=ZERO,
                ),
                created_at=_at(order_date, 10),
            )
        )
        return po_id

    # --- awkward cases -------------------------------------------------------

    def _case(self, kind: CaseKind, detail: str, **refs: str | None) -> None:
        self.out.cases.append(
            SeedCase(
                id=self._id(SEED_CASES), client_id=self.client.id, kind=kind, detail=detail, **refs
            )
        )

    def _supplier_of(self, bill: Bill) -> Supplier:
        return next(s for s in self.out.suppliers if s.id == bill.supplier_id)

    def _plant_cases(self) -> None:
        latest = self.months[-1]

        def pick(
            month: date | None = None, *, msme: bool | None = None, before: date | None = None
        ) -> Bill:
            candidates = [
                b
                for b in self.out.bills
                if b.id not in self.case_bills
                and (month is None or b.bill_date.replace(day=1) == month)
                and (msme is None or self._supplier_of(b).is_micro_or_small == msme)
                and (before is None or b.bill_date <= before)
            ]
            bill = self.rng.choice(candidates)
            self.case_bills.add(bill.id)
            return bill

        # A supplier whose GSTIN was mistyped in the supplier master: every bill carries it.
        supplier = self.rng.choice(self.out.suppliers[3:])
        wrong = mistype_gstin(supplier.gstin, self.rng)
        self.out.suppliers[self.out.suppliers.index(supplier)] = supplier.model_copy(
            update={"gstin": wrong}
        )
        self.out.bills = [
            b.model_copy(update={"supplier_gstin": wrong}) if b.supplier_id == supplier.id else b
            for b in self.out.bills
        ]
        self._case(
            CaseKind.WRONG_GSTIN,
            f"supplier master has {wrong}; the supplier files under {supplier.gstin}",
            supplier_id=supplier.id,
        )

        # One bill with a GSTIN mistyped when it was entered.
        bill = pick(latest)
        wrong = mistype_gstin(bill.supplier_gstin, self.rng)
        self._replace(bill.model_copy(update={"supplier_gstin": wrong}))
        self._case(
            CaseKind.WRONG_GSTIN,
            f"bill entered with {wrong}; the supplier files under {bill.supplier_gstin}",
            bill_id=bill.id,
            supplier_id=bill.supplier_id,
        )

        # Bills the supplier never reported: two in the latest month, one in each earlier one.
        for month in [latest, *self.months]:
            bill = pick(month)
            self.missing_from_filing.add(bill.id)
            self._case(
                CaseKind.MISSING_FROM_FILING,
                f"bill {bill.bill_number} ({_period(bill.bill_date)}) is not in the supplier's "
                f"filing; input tax credit of {bill.cgst + bill.sgst + bill.igst} is at risk",
                bill_id=bill.id,
                supplier_id=bill.supplier_id,
            )

        # A bill the supplier reported with a different taxable value.
        bill = pick(latest)
        delta = to_paise(bill.taxable_value * Decimal(self.rng.choice(["0.1", "-0.1", "0.02"])))
        self.tax_mismatch[bill.id] = delta
        self._case(
            CaseKind.TAX_MISMATCH,
            f"supplier reported taxable value {bill.taxable_value + delta} against "
            f"{bill.taxable_value} in the books",
            bill_id=bill.id,
            supplier_id=bill.supplier_id,
        )

        # The same bill entered twice, with a changed number and date.
        original = pick(latest)
        self._near_duplicate(original)

        # Unpaid bills to micro and small suppliers, past the 45-day limit.
        for _ in range(2):
            bill = pick(msme=True, before=self.as_of - timedelta(days=50))
            self.overdue_msme.add(bill.id)
            self._case(
                CaseKind.OVERDUE_MSME,
                f"unpaid since {bill.bill_date}; due {bill.due_date} under the MSMED Act limit",
                bill_id=bill.id,
                supplier_id=bill.supplier_id,
            )

    def _replace(self, bill: Bill) -> None:
        self.out.bills = [bill if b.id == bill.id else b for b in self.out.bills]

    def _near_duplicate(self, original: Bill) -> None:
        number = original.bill_number
        digits = "".join(c for c in number if c.isdigit())
        variants = [
            number.replace("-", "").replace("/", ""),
            number.lower() if number.lower() != number else f"{number}A",
            number.replace("-0", "-").replace("/0", "/"),
            f"{number}/1" if len(number) <= 14 else digits[-6:],
        ]
        new_number = next(v for v in self.rng.sample(variants, len(variants)) if v != number and v)
        # Within a few days of the original, and in the same month, so one reconciliation sees both.
        new_date = min(
            original.bill_date + timedelta(days=self.rng.randint(0, 3)),
            _month_end(original.bill_date),
        )
        supplier = self._supplier_of(original)
        duplicate = original.model_copy(
            update={
                "id": self._id(BILLS),
                "bill_number": new_number,
                "bill_date": new_date,
                "due_date": payment_due_date(new_date, supplier),
                "created_at": _at(min(new_date + timedelta(days=5), self.as_of), 15),
            }
        )
        self.out.bills.append(duplicate)
        self.case_bills.add(duplicate.id)
        self.duplicates.add(duplicate.id)
        self._case(
            CaseKind.NEAR_DUPLICATE,
            f"bill {new_number} dated {new_date} repeats bill {original.bill_number} dated "
            f"{original.bill_date} for the same amount {original.total}",
            bill_id=duplicate.id,
            related_bill_id=original.id,
            supplier_id=original.supplier_id,
        )
        # The same supplier also filed an invoice that nobody entered in the books.
        number = self._next_bill_number(supplier, original.bill_date)
        self.unentered_invoice = (supplier, number, original.bill_date)

    # --- payments and filings ------------------------------------------------

    def _pay_bills(self) -> None:
        recent = self.months[-1]
        review = [
            b for b in self.out.bills if b.bill_date >= recent and b.id not in self.case_bills
        ]
        needs_review = {b.id for b in self.rng.sample(review, k=min(2, len(review)))}
        for bill in list(self.out.bills):
            if bill.id in needs_review:
                self._replace(bill.model_copy(update={"status": BillStatus.NEEDS_REVIEW}))
                continue
            if bill.id in self.overdue_msme:
                continue
            msme = self._supplier_of(bill).is_micro_or_small
            last_day = self.as_of - timedelta(days=1)
            if bill.due_date <= last_day:
                roll = self.rng.random()
                if msme or roll < 0.82:
                    lateness = self.rng.randint(-12, 0 if msme else 10)
                    paid_on = min(
                        max(bill.due_date + timedelta(days=lateness), bill.bill_date), last_day
                    )
                    self._pay(bill, bill.total, paid_on)
                elif roll < 0.9:
                    self._pay(bill, to_paise(bill.total / 2), bill.due_date)
            elif self.rng.random() < 0.25 and bill.bill_date < last_day:
                paid_on = bill.bill_date + timedelta(
                    days=self.rng.randint(1, (last_day - bill.bill_date).days)
                )
                self._pay(bill, bill.total, paid_on)

    def _pay(self, bill: Bill, amount: Decimal, paid_on: date) -> None:
        mode = self.rng.choice(list(PaymentMode))
        reference = {
            PaymentMode.NEFT: f"N{self.rng.randint(10**15, 10**16 - 1)}",
            PaymentMode.RTGS: f"RTGSR{self.rng.randint(10**13, 10**14 - 1)}",
            PaymentMode.UPI: str(self.rng.randint(10**11, 10**12 - 1)),
            PaymentMode.CHEQUE: f"{self.rng.randint(0, 999999):06d}",
        }[mode]
        self.out.payments.append(
            Payment(
                id=self._id(PAYMENTS),
                client_id=self.client.id,
                bill_id=bill.id,
                supplier_id=bill.supplier_id,
                paid_on=paid_on,
                amount=amount,
                mode=mode,
                reference=reference,
                created_at=_at(paid_on, 16),
            )
        )
        paid = bill.amount_paid + amount
        self._replace(
            bill.model_copy(
                update={
                    "amount_paid": paid,
                    "status": BillStatus.PAID if paid >= bill.total else BillStatus.PARTIALLY_PAID,
                }
            )
        )

    def _file_bills(self) -> None:
        for bill in self.out.bills:
            # A near-duplicate is one invoice entered twice: the supplier filed it once.
            if bill.id in self.missing_from_filing or bill.id in self.duplicates:
                continue
            delta = self.tax_mismatch.get(bill.id, ZERO)
            self.out.filings.append(self._filing(bill, delta))

        if self.unentered_invoice is None:
            return
        supplier, number, day = self.unentered_invoice
        kind = self.kinds[supplier.id]
        lines = self._lines(kind)
        intra = supplier.gstin[:2] == self.client.state_code
        taxes = [
            split_gst(
                line_taxable_value(li.quantity, li.unit_price), li.gst_rate, intra_state=intra
            )
            for li in lines
        ]
        self.out.filings.append(
            SupplierFiling(
                id=self._id(SUPPLIER_FILINGS),
                client_id=self.client.id,
                period=_period(day),
                supplier_gstin=self.true_gstin[supplier.id],
                supplier_name=supplier.name.upper(),
                invoice_number=number,
                invoice_date=day,
                taxable_value=sum((t.taxable_value for t in taxes), start=ZERO),
                cgst=sum((t.cgst for t in taxes), start=ZERO),
                sgst=sum((t.sgst for t in taxes), start=ZERO),
                igst=sum((t.igst for t in taxes), start=ZERO),
                loaded_at=_at(self.as_of, 9),
            )
        )
        self._case(
            CaseKind.MISSING_FROM_BOOKS,
            f"supplier filed invoice {number} dated {day}, which is not in the books",
            supplier_id=supplier.id,
        )

    def _filing(self, bill: Bill, delta: Decimal) -> SupplierFiling:
        taxable = bill.taxable_value + delta
        ratio = taxable / bill.taxable_value if bill.taxable_value else Decimal(1)
        supplier = self._supplier_of(bill)
        return SupplierFiling(
            id=self._id(SUPPLIER_FILINGS),
            client_id=self.client.id,
            period=_period(bill.bill_date),
            supplier_gstin=self.true_gstin[bill.supplier_id],
            supplier_name=supplier.name.upper(),
            invoice_number=bill.bill_number,
            invoice_date=bill.bill_date,
            taxable_value=taxable,
            cgst=to_paise(bill.cgst * ratio),
            sgst=to_paise(bill.sgst * ratio),
            igst=to_paise(bill.igst * ratio),
            loaded_at=_at(self.as_of, 9),
        )
