"""The generator alone, no database: repeatable, internally consistent, and carrying every case."""

from collections import Counter
from datetime import date
from decimal import Decimal

import pytest

from books.bills import payment_due_date
from books.gstin import is_valid_gstin
from books.models import OPEN_BILL_STATUSES, Bill, BillStatus
from books.money import ZERO
from books.seed import CaseKind, ClientBooksSeed, SeedConfig, generate

AS_OF = SeedConfig().as_of


@pytest.fixture(scope="module")
def seeds() -> list[ClientBooksSeed]:
    return generate()


def test_same_seed_same_books(seeds: list[ClientBooksSeed]) -> None:
    again = generate()
    assert [s.client for s in again] == [s.client for s in seeds]
    for first, second in zip(seeds, again, strict=True):
        assert first.bills == second.bills
        assert first.payments == second.payments
        assert first.filings == second.filings
        assert first.cases == second.cases


def test_different_seed_different_books(seeds: list[ClientBooksSeed]) -> None:
    other = generate(SeedConfig(seed=8))
    assert [b.id for b in other[0].bills] != [b.id for b in seeds[0].bills]


def test_several_clients_including_c014(seeds: list[ClientBooksSeed]) -> None:
    ids = [s.client.id for s in seeds]
    assert "C-014" in ids
    assert len(ids) == len(set(ids)) >= 5
    assert {s.client.uses_purchase_orders for s in seeds} == {True, False}


def test_every_client_has_every_kind_of_case(seeds: list[ClientBooksSeed]) -> None:
    for seed in seeds:
        kinds = Counter(case.kind for case in seed.cases)
        assert set(kinds) == set(CaseKind), seed.client.id
        latest_month = [
            c
            for c in seed.cases
            if c.kind == CaseKind.MISSING_FROM_FILING
            and c.bill_id is not None
            and _bill(seed, c.bill_id).bill_date >= date(2026, 11, 1)
        ]
        assert len(latest_month) >= 2, "topic 7 reconciles C-014 for 2026-11"


def test_every_document_belongs_to_its_client(seeds: list[ClientBooksSeed]) -> None:
    for seed in seeds:
        cid = seed.client.id
        for group in (
            seed.ledger_heads,
            seed.suppliers,
            seed.purchase_orders,
            seed.bills,
            seed.payments,
            seed.filings,
            seed.cases,
        ):
            assert all(doc.client_id == cid for doc in group)


def test_ids_are_unique_across_all_clients(seeds: list[ClientBooksSeed]) -> None:
    ids = [
        doc.id
        for seed in seeds
        for group in (
            seed.ledger_heads,
            seed.suppliers,
            seed.purchase_orders,
            seed.bills,
            seed.payments,
            seed.filings,
            seed.cases,
        )
        for doc in group
    ]
    assert len(ids) == len(set(ids))


def test_bills_are_consistent(seeds: list[ClientBooksSeed]) -> None:
    for seed in seeds:
        heads = {h.code for h in seed.ledger_heads}
        suppliers = {s.id for s in seed.suppliers}
        orders = {o.id for o in seed.purchase_orders}
        numbers = Counter((b.supplier_id, b.bill_number) for b in seed.bills)
        assert max(numbers.values()) == 1, "exact duplicates would break the unique index"
        for bill in seed.bills:
            assert bill.supplier_id in suppliers
            assert bill.purchase_order_id is None or bill.purchase_order_id in orders
            assert {line.ledger_head_code for line in bill.lines} <= heads
            assert bill.total == bill.taxable_value + bill.cgst + bill.sgst + bill.igst
            assert bill.taxable_value == sum((line.taxable_value for line in bill.lines), ZERO)
            assert bill.bill_date < AS_OF
            assert bill.due_date >= bill.bill_date
        if not seed.client.uses_purchase_orders:
            assert not seed.purchase_orders


def test_payments_match_bill_status(seeds: list[ClientBooksSeed]) -> None:
    for seed in seeds:
        paid: dict[str, Decimal] = {}
        for payment in seed.payments:
            paid[payment.bill_id] = paid.get(payment.bill_id, ZERO) + payment.amount
            assert payment.paid_on < AS_OF
        for bill in seed.bills:
            assert bill.amount_paid == paid.get(bill.id, ZERO)
            expected = {
                ZERO: {BillStatus.UNPAID, BillStatus.NEEDS_REVIEW},
                bill.total: {BillStatus.PAID},
            }.get(bill.amount_paid, {BillStatus.PARTIALLY_PAID})
            assert bill.status in expected, bill.id


def test_wrong_gstins_fail_the_checksum(seeds: list[ClientBooksSeed]) -> None:
    for seed in seeds:
        wrong = [c for c in seed.cases if c.kind == CaseKind.WRONG_GSTIN]
        assert any(c.bill_id is None for c in wrong), "one in the supplier master"
        assert any(c.bill_id is not None for c in wrong), "one on a single bill"
        for case in wrong:
            if case.bill_id is not None:
                assert not is_valid_gstin(_bill(seed, case.bill_id).supplier_gstin)
            else:
                supplier = next(s for s in seed.suppliers if s.id == case.supplier_id)
                assert not is_valid_gstin(supplier.gstin)
        # Everything not planted is valid.
        planted = {c.supplier_id for c in wrong if c.bill_id is None}
        assert all(is_valid_gstin(s.gstin) for s in seed.suppliers if s.id not in planted)
        # Suppliers file under their real GSTIN.
        assert all(is_valid_gstin(f.supplier_gstin) for f in seed.filings)


def test_filings_leave_out_exactly_the_missing_bills(seeds: list[ClientBooksSeed]) -> None:
    for seed in seeds:
        missing = {c.bill_id for c in seed.cases if c.kind == CaseKind.MISSING_FROM_FILING}
        duplicates = {c.bill_id for c in seed.cases if c.kind == CaseKind.NEAR_DUPLICATE}
        filed = {(f.invoice_number, f.invoice_date) for f in seed.filings}
        for bill in seed.bills:
            is_filed = (bill.bill_number, bill.bill_date) in filed
            assert is_filed == (bill.id not in missing | duplicates), bill.bill_number
        assert len(seed.filings) == len(seed.bills) - len(missing) - len(duplicates) + 1


def test_tax_mismatch_differs_only_where_planted(seeds: list[ClientBooksSeed]) -> None:
    for seed in seeds:
        mismatched = {c.bill_id for c in seed.cases if c.kind == CaseKind.TAX_MISMATCH}
        by_number = {(f.invoice_number, f.invoice_date): f for f in seed.filings}
        for bill in seed.bills:
            filing = by_number.get((bill.bill_number, bill.bill_date))
            if filing is None:
                continue
            same = (filing.taxable_value, filing.cgst + filing.sgst + filing.igst) == (
                bill.taxable_value,
                bill.cgst + bill.sgst + bill.igst,
            )
            assert same == (bill.id not in mismatched)


def test_near_duplicates_look_alike(seeds: list[ClientBooksSeed]) -> None:
    for seed in seeds:
        for case in (c for c in seed.cases if c.kind == CaseKind.NEAR_DUPLICATE):
            assert case.bill_id is not None
            assert case.related_bill_id is not None
            duplicate, original = _bill(seed, case.bill_id), _bill(seed, case.related_bill_id)
            assert duplicate.supplier_id == original.supplier_id
            assert duplicate.total == original.total
            assert duplicate.lines == original.lines
            assert duplicate.bill_number != original.bill_number
            assert 0 <= (duplicate.bill_date - original.bill_date).days <= 3


def test_overdue_msme_bills_are_unpaid_past_45_days(seeds: list[ClientBooksSeed]) -> None:
    for seed in seeds:
        cases = [c for c in seed.cases if c.kind == CaseKind.OVERDUE_MSME]
        assert len(cases) >= 2
        for case in cases:
            assert case.bill_id is not None
            bill = _bill(seed, case.bill_id)
            supplier = next(s for s in seed.suppliers if s.id == bill.supplier_id)
            assert supplier.is_micro_or_small
            assert bill.status in OPEN_BILL_STATUSES
            assert bill.amount_paid == ZERO
            assert (AS_OF - bill.bill_date).days > 45
            assert bill.due_date == payment_due_date(bill.bill_date, supplier) < AS_OF


def test_no_unplanted_overdue_msme_bills(seeds: list[ClientBooksSeed]) -> None:
    # The answer key is complete: every overdue bill to a micro or small supplier is a case.
    for seed in seeds:
        planted = {c.bill_id for c in seed.cases if c.kind == CaseKind.OVERDUE_MSME}
        msme = {s.id for s in seed.suppliers if s.is_micro_or_small}
        overdue = {
            b.id
            for b in seed.bills
            if b.supplier_id in msme and b.status in OPEN_BILL_STATUSES and b.due_date < AS_OF
        }
        assert overdue == planted


def _bill(seed: ClientBooksSeed, bill_id: str) -> Bill:
    return next(b for b in seed.bills if b.id == bill_id)
