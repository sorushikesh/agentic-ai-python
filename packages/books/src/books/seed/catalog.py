"""What the synthetic businesses buy: ledger heads and catalog items per industry.

Some descriptions mix Hindi and English, the way they appear on real small-business bills;
topic 1's ledger-head task and topic 15's classifier learn from them.
"""

from dataclasses import dataclass
from decimal import Decimal

from books.models import LedgerGroup


@dataclass(frozen=True, slots=True)
class Item:
    description: str
    hsn_sac: str
    ledger_head: str
    price_range: tuple[int, int]
    quantity_range: tuple[int, int]
    gst_rate: Decimal


@dataclass(frozen=True, slots=True)
class SupplierKind:
    """A kind of supplier: what it is called, what it sells, how it is constituted."""

    trade: str  # appended to a surname: "Iyer Steel Traders"
    items: tuple[Item, ...]
    pan_type: str = "C"  # 4th PAN character: C company, F firm, P person
    goods: bool = True  # goods suppliers are the ones purchase orders are raised for


def _rate(value: str) -> Decimal:
    return Decimal(value)


COMMON_LEDGER_HEADS: tuple[tuple[str, str, LedgerGroup], ...] = (
    ("FREIGHT-IN", "Freight inward", LedgerGroup.DIRECT_EXPENSE),
    ("PACKING", "Packing material", LedgerGroup.DIRECT_EXPENSE),
    ("RENT", "Rent", LedgerGroup.INDIRECT_EXPENSE),
    ("PROF-FEES", "Professional fees", LedgerGroup.INDIRECT_EXPENSE),
    ("REPAIRS", "Repairs and maintenance", LedgerGroup.INDIRECT_EXPENSE),
    ("TELECOM", "Telephone and internet", LedgerGroup.INDIRECT_EXPENSE),
    ("OFFICE-EXP", "Printing and stationery", LedgerGroup.INDIRECT_EXPENSE),
    ("COMPUTERS", "Computers", LedgerGroup.FIXED_ASSET),
)

SERVICE_SUPPLIERS: tuple[SupplierKind, ...] = (
    SupplierKind(
        "Roadways",
        (
            Item(
                "Transport bhada local delivery",
                "996511",
                "FREIGHT-IN",
                (1500, 9000),
                (1, 1),
                _rate("5"),
            ),
            Item(
                "Freight charges - full truck load",
                "996511",
                "FREIGHT-IN",
                (12000, 45000),
                (1, 1),
                _rate("5"),
            ),
        ),
        pan_type="F",
        goods=False,
    ),
    SupplierKind(
        "Estates",
        (
            Item(
                "Godown rent for the month", "997212", "RENT", (35000, 120000), (1, 1), _rate("18")
            ),
        ),
        pan_type="P",
        goods=False,
    ),
    SupplierKind(
        "& Associates",
        (
            Item(
                "CA fees - GST return filing",
                "998221",
                "PROF-FEES",
                (5000, 25000),
                (1, 1),
                _rate("18"),
            ),
            Item(
                "Audit fees (tax audit)", "998221", "PROF-FEES", (40000, 90000), (1, 1), _rate("18")
            ),
        ),
        pan_type="F",
        goods=False,
    ),
    SupplierKind(
        "Engineering Services",
        (
            Item(
                "Machine repair aur servicing",
                "998717",
                "REPAIRS",
                (3000, 30000),
                (1, 1),
                _rate("18"),
            ),
        ),
        pan_type="F",
        goods=False,
    ),
    SupplierKind(
        "Broadband",
        (
            Item(
                "Internet leased line - monthly",
                "998422",
                "TELECOM",
                (2500, 12000),
                (1, 1),
                _rate("18"),
            ),
        ),
        goods=False,
    ),
    SupplierKind(
        "Stationers",
        (
            Item(
                "A4 copier paper (500 sheets)",
                "4802",
                "OFFICE-EXP",
                (230, 320),
                (5, 40),
                _rate("18"),
            ),
            Item("Printed bill books", "4820", "OFFICE-EXP", (80, 150), (10, 50), _rate("18")),
        ),
        pan_type="F",
    ),
)


@dataclass(frozen=True, slots=True)
class Industry:
    trade: str  # used in the client's name
    ledger_heads: tuple[tuple[str, str, LedgerGroup], ...]
    suppliers: tuple[SupplierKind, ...]


INDUSTRIES: dict[str, Industry] = {
    "auto_parts": Industry(
        "Precision Components",
        (
            ("RAW-MAT", "Raw materials", LedgerGroup.DIRECT_EXPENSE),
            ("CONSUMABLES", "Consumable stores", LedgerGroup.DIRECT_EXPENSE),
            ("PLANT-MACH", "Plant and machinery", LedgerGroup.FIXED_ASSET),
        ),
        (
            SupplierKind(
                "Steel Traders",
                (
                    Item(
                        "MS round bar 20mm", "7214", "RAW-MAT", (52, 68), (500, 3000), _rate("18")
                    ),
                    Item("EN8 steel rod", "7214", "RAW-MAT", (70, 85), (200, 1500), _rate("18")),
                ),
            ),
            SupplierKind(
                "Alloys",
                (Item("Aluminium ingot", "7601", "RAW-MAT", (230, 270), (100, 800), _rate("18")),),
            ),
            SupplierKind(
                "Bearings",
                (
                    Item(
                        "Ball bearing 6204 ZZ",
                        "8482",
                        "RAW-MAT",
                        (85, 140),
                        (100, 1000),
                        _rate("18"),
                    ),
                ),
            ),
            SupplierKind(
                "Lubricants",
                (
                    Item(
                        "Cutting oil (kaccha maal)",
                        "2710",
                        "CONSUMABLES",
                        (140, 190),
                        (50, 400),
                        _rate("18"),
                    ),
                    Item("Grinding wheel", "6804", "CONSUMABLES", (450, 900), (5, 40), _rate("18")),
                ),
            ),
            SupplierKind(
                "Packaging",
                (
                    Item(
                        "Corrugated box 5-ply",
                        "4819",
                        "PACKING",
                        (28, 55),
                        (200, 2000),
                        _rate("18"),
                    ),
                ),
            ),
            SupplierKind(
                "Machine Tools",
                (
                    Item(
                        "CNC lathe spindle motor",
                        "8501",
                        "PLANT-MACH",
                        (85000, 240000),
                        (1, 2),
                        _rate("18"),
                    ),
                ),
            ),
        ),
    ),
    "textiles": Industry(
        "Weaves",
        (
            ("RAW-MAT", "Yarn and fabric", LedgerGroup.DIRECT_EXPENSE),
            ("DYES", "Dyes and chemicals", LedgerGroup.DIRECT_EXPENSE),
            ("PLANT-MACH", "Plant and machinery", LedgerGroup.FIXED_ASSET),
        ),
        (
            SupplierKind(
                "Spinning Mills",
                (
                    Item(
                        "Cotton yarn 40s count",
                        "5205",
                        "RAW-MAT",
                        (260, 320),
                        (200, 2000),
                        _rate("5"),
                    ),
                ),
            ),
            SupplierKind(
                "Synthetics",
                (
                    Item(
                        "Polyester fabric greige",
                        "5407",
                        "RAW-MAT",
                        (60, 95),
                        (500, 5000),
                        _rate("5"),
                    ),
                ),
            ),
            SupplierKind(
                "Dye Chem",
                (
                    Item("Reactive dye red", "3204", "DYES", (380, 650), (25, 300), _rate("18")),
                    Item(
                        "Rang aur chemical mix", "3204", "DYES", (200, 420), (25, 200), _rate("18")
                    ),
                ),
            ),
            SupplierKind(
                "Packaging",
                (Item("Poly bags printed", "3923", "PACKING", (2, 6), (1000, 10000), _rate("18")),),
            ),
        ),
    ),
    "chemicals": Industry(
        "Chemicals",
        (
            ("RAW-MAT", "Raw materials", LedgerGroup.DIRECT_EXPENSE),
            ("CONSUMABLES", "Consumable stores", LedgerGroup.DIRECT_EXPENSE),
            ("PLANT-MACH", "Plant and machinery", LedgerGroup.FIXED_ASSET),
        ),
        (
            SupplierKind(
                "Alkalies",
                (
                    Item(
                        "Caustic soda flakes",
                        "2815",
                        "RAW-MAT",
                        (42, 60),
                        (1000, 8000),
                        _rate("18"),
                    ),
                ),
            ),
            SupplierKind(
                "Acids",
                (
                    Item(
                        "Sulphuric acid 98%", "2807", "RAW-MAT", (8, 14), (2000, 15000), _rate("18")
                    ),
                ),
            ),
            SupplierKind(
                "Polymers",
                (Item("HDPE drum 200L", "3923", "PACKING", (1100, 1500), (20, 200), _rate("18")),),
            ),
            SupplierKind(
                "Lab Supplies",
                (
                    Item(
                        "Lab glassware set",
                        "7017",
                        "CONSUMABLES",
                        (2500, 9000),
                        (1, 10),
                        _rate("18"),
                    ),
                ),
            ),
        ),
    ),
    "software": Industry(
        "Software",
        (
            ("HOSTING", "Cloud hosting", LedgerGroup.DIRECT_EXPENSE),
            ("SUBCONTRACT", "Subcontracted development", LedgerGroup.DIRECT_EXPENSE),
        ),
        (
            SupplierKind(
                "Infotech",
                (
                    Item(
                        "Cloud hosting charges",
                        "998315",
                        "HOSTING",
                        (18000, 160000),
                        (1, 1),
                        _rate("18"),
                    ),
                ),
                goods=False,
            ),
            SupplierKind(
                "Technologies",
                (
                    Item(
                        "Contract developer services",
                        "998314",
                        "SUBCONTRACT",
                        (90000, 450000),
                        (1, 1),
                        _rate("18"),
                    ),
                ),
                pan_type="F",
                goods=False,
            ),
            SupplierKind(
                "Computers",
                (
                    Item(
                        "Laptop 14 inch i5 16GB",
                        "8471",
                        "COMPUTERS",
                        (52000, 78000),
                        (1, 4),
                        _rate("18"),
                    ),
                    Item(
                        "Monitor 24 inch", "8528", "COMPUTERS", (9000, 14000), (1, 6), _rate("18")
                    ),
                ),
            ),
        ),
    ),
    "restaurant": Industry(
        "Kitchens",
        (
            ("RAW-MAT", "Kitchen provisions", LedgerGroup.DIRECT_EXPENSE),
            ("FUEL", "Gas and fuel", LedgerGroup.DIRECT_EXPENSE),
            ("KITCHEN-EQ", "Kitchen equipment", LedgerGroup.FIXED_ASSET),
        ),
        (
            SupplierKind(
                "Rice Traders",
                (
                    Item(
                        "Basmati chawal 25kg bag",
                        "1006",
                        "RAW-MAT",
                        (1800, 2600),
                        (5, 40),
                        _rate("5"),
                    ),
                ),
                pan_type="F",
            ),
            SupplierKind(
                "Dairy",
                (Item("Paneer fresh", "0406", "RAW-MAT", (320, 400), (20, 150), _rate("5")),),
                pan_type="F",
            ),
            SupplierKind(
                "Oils",
                (
                    Item(
                        "Refined sunflower oil 15L tin",
                        "1512",
                        "RAW-MAT",
                        (1900, 2400),
                        (4, 30),
                        _rate("5"),
                    ),
                ),
            ),
            SupplierKind(
                "Gas Agency",
                (
                    Item(
                        "Commercial LPG cylinder 19kg",
                        "2711",
                        "FUEL",
                        (1700, 2000),
                        (5, 30),
                        _rate("18"),
                    ),
                ),
                pan_type="F",
            ),
            SupplierKind(
                "Kitchen Equipment",
                (
                    Item(
                        "Commercial tandoor",
                        "8419",
                        "KITCHEN-EQ",
                        (35000, 70000),
                        (1, 1),
                        _rate("18"),
                    ),
                ),
            ),
        ),
    ),
    "pharma": Industry(
        "Pharma Distributors",
        (
            ("PURCHASES", "Purchase of medicines", LedgerGroup.DIRECT_EXPENSE),
            ("COLD-CHAIN", "Cold chain consumables", LedgerGroup.DIRECT_EXPENSE),
        ),
        (
            SupplierKind(
                "Laboratories",
                (
                    Item(
                        "Paracetamol 650mg strip x10",
                        "3004",
                        "PURCHASES",
                        (18, 32),
                        (500, 5000),
                        _rate("5"),
                    ),
                    Item(
                        "Amoxicillin 500mg strip x10",
                        "3004",
                        "PURCHASES",
                        (60, 110),
                        (200, 2000),
                        _rate("5"),
                    ),
                ),
            ),
            SupplierKind(
                "Healthcare",
                (
                    Item(
                        "Surgical gloves box of 100",
                        "4015",
                        "PURCHASES",
                        (320, 480),
                        (20, 200),
                        _rate("5"),
                    ),
                ),
            ),
            SupplierKind(
                "Cold Chain",
                (
                    Item(
                        "Insulated shipper box",
                        "3923",
                        "COLD-CHAIN",
                        (450, 900),
                        (20, 150),
                        _rate("18"),
                    ),
                    Item("Gel ice packs", "3824", "COLD-CHAIN", (25, 45), (200, 2000), _rate("18")),
                ),
            ),
        ),
    ),
}
