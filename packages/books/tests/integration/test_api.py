"""The HTTP API end to end, against a real MongoDB."""

from typing import Any
from unittest.mock import ANY

import pytest
from flask import Flask
from flask.testing import FlaskClient
from werkzeug.test import TestResponse

pytestmark = pytest.mark.integration

CLIENT = {
    "id": "C-014",
    "name": "Test Components Pvt Ltd",
    "gstin": "33AAACT1234A1Z5",
    "uses_purchase_orders": True,
}
SUPPLIER = {
    "name": "Jha Steel Traders",
    "gstin": "33AABCS1234B1Z1",
    "payment_terms_days": 60,
    "msme": {"category": "micro", "udyam_number": "UDYAM-TN-01-0000001"},
}
LINE = {
    "description": "MS round bar",
    "hsn_sac": "7214",
    "ledger_head_code": "RAW-MAT",
    "quantity": "1500",
    "unit_price": "52.50",
    "gst_rate": "18",
}


def ok(response: TestResponse, status: int = 200) -> Any:
    assert response.status_code == status, response.text
    return response.get_json() if response.data else None


@pytest.fixture
def setup(client: FlaskClient) -> dict[str, str]:
    ok(client.post("/clients", json=CLIENT), 201)
    ok(
        client.post(
            "/clients/C-014/ledger-heads",
            json={"code": "RAW-MAT", "name": "Raw materials", "group": "direct_expense"},
        ),
        201,
    )
    supplier = ok(client.post("/clients/C-014/suppliers", json=SUPPLIER), 201)
    return {"supplier_id": supplier["id"]}


def create_bill(client: FlaskClient, supplier_id: str, **extra: Any) -> Any:
    body = {
        "supplier_id": supplier_id,
        "bill_number": "INV-0001",
        "bill_date": "2026-11-01",
        "lines": [LINE],
    } | extra
    return ok(client.post("/clients/C-014/bills", json=body), 201)


def test_routes_and_health(app: Flask, client: FlaskClient) -> None:
    rules = {rule.rule for rule in app.url_map.iter_rules()}
    assert "/clients/<client_id>/bills" in rules
    assert "/clients/<client_id>/bills/<bill_id>" in rules
    assert ok(client.get("/health")) == {"status": "ok"}


def test_errors_are_json(client: FlaskClient) -> None:
    assert ok(client.get("/nowhere"), 404) == {"detail": ANY}
    ok(client.post("/clients", data="not json", content_type="application/json"), 400)
    ok(client.post("/clients", data="{}", content_type="text/plain"), 415)
    invalid = ok(client.post("/clients", json=CLIENT | {"gstin": "bad"}), 422)
    assert [error["loc"] for error in invalid["detail"]] == [["gstin"]]
    ok(client.get("/clients/C-014/bills?limit=0"), 404)  # the client is checked first
    ok(client.post("/clients", json=CLIENT), 201)
    ok(client.get("/clients/C-014/bills?limit=0"), 422)


def test_client_crud(client: FlaskClient) -> None:
    created = ok(client.post("/clients", json=CLIENT), 201)
    assert created["id"] == "C-014"
    ok(client.post("/clients", json=CLIENT), 409)
    patched = ok(client.patch("/clients/C-014", json={"name": "Renamed"}))
    assert patched["name"] == "Renamed"
    assert [c["id"] for c in ok(client.get("/clients"))] == ["C-014"]
    ok(client.get("/clients/C-099"), 404)
    ok(client.get("/clients/not-an-id"), 422)


def test_bill_is_priced_in_decimal(client: FlaskClient, setup: dict[str, str]) -> None:
    bill = create_bill(client, setup["supplier_id"])
    # Money goes over the wire as strings, so no client parses it as a float.
    assert bill["taxable_value"] == "78750.00"
    assert (bill["cgst"], bill["sgst"], bill["igst"]) == ("7087.50", "7087.50", "0.00")
    assert bill["total"] == "92925.00"
    assert bill["due_date"] == "2026-12-16"  # micro supplier: 60-day terms capped at 45
    assert bill["status"] == "unpaid"
    assert bill["client_id"] == "C-014"
    fetched = ok(client.get(f"/clients/C-014/bills/{bill['id']}"))
    assert fetched == bill


def test_bill_validation(client: FlaskClient, setup: dict[str, str]) -> None:
    sid = setup["supplier_id"]
    base = {"supplier_id": sid, "bill_number": "INV-9", "bill_date": "2026-11-01"}
    cases = [
        (base | {"lines": [LINE | {"gst_rate": "17"}]}, 422),
        (base | {"lines": [LINE | {"unit_price": "1.005"}]}, 422),
        (base | {"lines": [LINE | {"ledger_head_code": "NOPE"}]}, 422),
        (base | {"lines": []}, 422),
        (base | {"lines": [LINE], "supplier_id": "SUP-missing"}, 422),
        (base | {"lines": [LINE], "purchase_order_id": "PO-missing"}, 422),
        (base | {"lines": [LINE], "due_date": "2026-10-01"}, 422),
    ]
    for body, status in cases:
        ok(client.post("/clients/C-014/bills", json=body), status)
    create_bill(client, sid)
    ok(
        client.post(
            "/clients/C-014/bills", json=base | {"lines": [LINE], "bill_number": "INV-0001"}
        ),
        409,
    )


def test_list_bills_with_filters(client: FlaskClient, setup: dict[str, str]) -> None:
    sid = setup["supplier_id"]
    old = create_bill(client, sid, bill_number="A-1", bill_date="2026-08-01")
    new = create_bill(client, sid, bill_number="A-2", bill_date="2026-11-20")
    review = create_bill(client, sid, bill_number="A-3", bill_date="2026-11-21", needs_review=True)

    def ids(query: str) -> list[str]:
        return [b["id"] for b in ok(client.get(f"/clients/C-014/bills?{query}"))]

    assert ids("") == [review["id"], new["id"], old["id"]]  # newest first
    assert ids("status=unpaid") == [new["id"], old["id"]]
    assert ids("status=needs_review") == [review["id"]]
    assert ids("overdue=true&as_of=2026-12-01") == [old["id"]]
    assert ids("overdue=true&status=paid&as_of=2026-12-01") == []
    assert ids("bill_date_from=2026-11-01&bill_date_to=2026-11-20") == [new["id"]]
    assert ids(f"supplier_id={sid}&limit=1&offset=1") == [new["id"]]


def test_payments_drive_bill_status(client: FlaskClient, setup: dict[str, str]) -> None:
    bill = create_bill(client, setup["supplier_id"])
    url = f"/clients/C-014/bills/{bill['id']}"
    pay = {"bill_id": bill["id"], "paid_on": "2026-11-10", "mode": "neft", "reference": "N1"}

    first = ok(client.post("/clients/C-014/payments", json=pay | {"amount": "92000.00"}), 201)
    assert (ok(client.get(url)))["status"] == "partially_paid"

    # More than is outstanding (925.00) is refused, and changes nothing.
    ok(client.post("/clients/C-014/payments", json=pay | {"amount": "925.01"}), 409)
    assert (ok(client.get(url)))["amount_paid"] == "92000.00"

    ok(client.post("/clients/C-014/payments", json=pay | {"amount": "925.00"}), 201)
    paid = ok(client.get(url))
    assert (paid["status"], paid["amount_paid"]) == ("paid", "92925.00")
    ok(client.post("/clients/C-014/payments", json=pay | {"amount": "1.00"}), 409)

    # A bill with payments cannot be deleted or have its status set by hand.
    ok(client.delete(url), 409)
    ok(client.patch(url, json={"status": "cancelled"}), 409)
    ok(client.patch(url, json={"status": "paid"}), 422)

    # Reversing a payment puts the amount back on the bill.
    ok(client.delete(f"/clients/C-014/payments/{first['id']}"), 204)
    reversed_ = ok(client.get(url))
    assert (reversed_["status"], reversed_["amount_paid"]) == ("partially_paid", "925.00")
    listed = ok(client.get(f"/clients/C-014/payments?bill_id={bill['id']}"))
    assert [p["amount"] for p in listed] == ["925.00"]


def test_payment_rules(client: FlaskClient, setup: dict[str, str]) -> None:
    review = create_bill(client, setup["supplier_id"], needs_review=True)
    pay = {
        "bill_id": review["id"],
        "paid_on": "2026-11-10",
        "amount": "1.00",
        "mode": "upi",
        "reference": "U1",
    }
    ok(client.post("/clients/C-014/payments", json=pay), 409)  # review it first
    ok(client.post("/clients/C-014/payments", json=pay | {"amount": "0"}), 422)
    ok(client.post("/clients/C-014/payments", json=pay | {"bill_id": "BILL-x"}), 422)
    ok(client.patch(f"/clients/C-014/bills/{review['id']}", json={"status": "unpaid"}))
    ok(client.post("/clients/C-014/payments", json=pay | {"paid_on": "2026-10-01"}), 422)
    ok(client.post("/clients/C-014/payments", json=pay), 201)


def test_bill_update_and_delete(client: FlaskClient, setup: dict[str, str]) -> None:
    bill = create_bill(client, setup["supplier_id"])
    url = f"/clients/C-014/bills/{bill['id']}"
    patched = ok(client.patch(url, json={"notes": "checked", "due_date": "2026-11-30"}))
    assert (patched["notes"], patched["due_date"]) == ("checked", "2026-11-30")
    ok(client.patch(url, json={"due_date": "2026-10-01"}), 422)
    cancelled = ok(client.patch(url, json={"status": "cancelled"}))
    assert cancelled["status"] == "cancelled"
    ok(client.patch(url, json={"notes": "again"}), 409)
    ok(client.delete(url), 204)
    ok(client.get(url), 404)


def test_supplier_crud(client: FlaskClient, setup: dict[str, str]) -> None:
    url = f"/clients/C-014/suppliers/{setup['supplier_id']}"
    patched = ok(client.patch(url, json={"payment_terms_days": 15, "msme": None}))
    assert (patched["payment_terms_days"], patched["msme"]) == (15, None)
    ok(client.patch(url, json={"gstin": "bad"}), 422)
    found = ok(client.get("/clients/C-014/suppliers?gstin=33AABCS1234B1Z1"))
    assert [s["id"] for s in found] == [setup["supplier_id"]]
    create_bill(client, setup["supplier_id"])
    ok(client.delete(url), 409)  # has bills
    other = ok(client.post("/clients/C-014/suppliers", json=SUPPLIER | {"name": "B"}), 201)
    ok(client.delete(f"/clients/C-014/suppliers/{other['id']}"), 204)
    ok(client.get(f"/clients/C-014/suppliers/{other['id']}"), 404)


def test_ledger_head_crud(client: FlaskClient, setup: dict[str, str]) -> None:
    heads = ok(client.get("/clients/C-014/ledger-heads"))
    url = f"/clients/C-014/ledger-heads/{heads[0]['id']}"
    assert (ok(client.patch(url, json={"name": "Steel"})))["name"] == "Steel"
    ok(
        client.post(
            "/clients/C-014/ledger-heads",
            json={"code": "RAW-MAT", "name": "dup", "group": "direct_expense"},
        ),
        409,
    )
    create_bill(client, setup["supplier_id"])
    ok(client.delete(url), 409)  # used by a bill


def test_purchase_orders(client: FlaskClient, setup: dict[str, str]) -> None:
    sid = setup["supplier_id"]
    body = {
        "po_number": "PO/2611/0001",
        "supplier_id": sid,
        "order_date": "2026-10-25",
        "lines": [{k: v for k, v in LINE.items() if k != "ledger_head_code"}],
    }
    order = ok(client.post("/clients/C-014/purchase-orders", json=body), 201)
    assert (order["status"], order["taxable_value"]) == ("open", "78750.00")
    ok(client.post("/clients/C-014/purchase-orders", json=body), 409)
    bill = create_bill(client, sid, purchase_order_id=order["id"])
    assert bill["purchase_order_id"] == order["id"]
    url = f"/clients/C-014/purchase-orders/{order['id']}"
    assert (ok(client.patch(url, json={"status": "closed"})))["status"] == "closed"
    listed = ok(client.get("/clients/C-014/purchase-orders?status=closed"))
    assert [o["id"] for o in listed] == [order["id"]]
    ok(client.delete(url), 409)

    # A client that does not use purchase orders cannot create one.
    ok(client.patch("/clients/C-014", json={"uses_purchase_orders": False}))
    ok(client.post("/clients/C-014/purchase-orders", json=body | {"po_number": "PO-2"}), 409)


def test_supplier_filings(client: FlaskClient, setup: dict[str, str]) -> None:
    row = {
        "period": "2026-11",
        "supplier_gstin": "33AABCS1234B1Z1",
        "supplier_name": "JHA STEEL TRADERS",
        "invoice_number": "INV-0001",
        "invoice_date": "2026-11-01",
        "taxable_value": "78750.00",
        "cgst": "7087.50",
        "sgst": "7087.50",
        "igst": "0.00",
    }
    loaded = ok(client.post("/clients/C-014/supplier-filings", json=[row]), 201)
    ok(client.post("/clients/C-014/supplier-filings", json=[row]), 409)
    listed = ok(client.get("/clients/C-014/supplier-filings?period=2026-11"))
    assert [f["id"] for f in listed] == [loaded[0]["id"]]
    assert ok(client.get("/clients/C-014/supplier-filings?period=2026-10")) == []
    one = ok(client.get(f"/clients/C-014/supplier-filings/{loaded[0]['id']}"))
    assert one["cgst"] == "7087.50"
    deleted = ok(client.delete("/clients/C-014/supplier-filings?period=2026-11"))
    assert deleted == {"deleted": 1}
