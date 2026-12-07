"""Money and GST arithmetic, always in `Decimal`.

Rules used throughout the books (simplified, not tax advice):

* Amounts are rupees with two decimal places (paise), rounded half-up.
* Tax is computed per line on the line's taxable value, then summed.
* A supply inside one state (supplier's state == place of supply) splits the rate
  in half between CGST and SGST; a supply across states charges the full rate as IGST.
* CGST and SGST are rounded separately, so CGST + SGST can differ from the IGST on the
  same amount by a paisa. That is how real invoices behave, and the tests pin it down.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

PAISA = Decimal("0.01")
ZERO = Decimal("0.00")

# GST rates a bill line may carry. 5, 18 and 40 are the main slabs since the
# September 2025 rate changes; 12 and 28 remain for older bills; 0.25 and 3 are
# special rates (rough diamonds, gold).
GST_RATES: frozenset[Decimal] = frozenset(
    Decimal(r) for r in ("0", "0.25", "3", "5", "12", "18", "28", "40")
)


def to_paise(amount: Decimal) -> Decimal:
    """Round to two decimal places, half-up (0.005 -> 0.01)."""
    return amount.quantize(PAISA, rounding=ROUND_HALF_UP)


@dataclass(frozen=True, slots=True)
class GstSplit:
    taxable_value: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal

    @property
    def tax(self) -> Decimal:
        return self.cgst + self.sgst + self.igst

    @property
    def total(self) -> Decimal:
        return self.taxable_value + self.tax

    def __add__(self, other: "GstSplit") -> "GstSplit":
        return GstSplit(
            taxable_value=self.taxable_value + other.taxable_value,
            cgst=self.cgst + other.cgst,
            sgst=self.sgst + other.sgst,
            igst=self.igst + other.igst,
        )


NO_TAX = GstSplit(ZERO, ZERO, ZERO, ZERO)


def split_gst(taxable_value: Decimal, rate: Decimal, *, intra_state: bool) -> GstSplit:
    """GST on one taxable value at `rate` percent."""
    if rate not in GST_RATES:
        raise ValueError(f"{rate}% is not a GST rate")
    taxable = to_paise(taxable_value)
    if intra_state:
        half = to_paise(taxable * rate / 2 / 100)
        return GstSplit(taxable, cgst=half, sgst=half, igst=ZERO)
    return GstSplit(taxable, cgst=ZERO, sgst=ZERO, igst=to_paise(taxable * rate / 100))


def line_taxable_value(quantity: Decimal, unit_price: Decimal) -> Decimal:
    return to_paise(quantity * unit_price)
