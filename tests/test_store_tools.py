import json

import pytest

from copilot.safety import mask_pii
from copilot.store import Store, normalize_order_id


@pytest.fixture
def store() -> Store:
    return Store(today="2026-12-21")


def write_store_data(tmp_path, orders=None, products=None):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "orders.json").write_text(
        json.dumps(orders if orders is not None else []),
        encoding="utf-8",
    )
    (data_dir / "products.json").write_text(
        json.dumps(products if products is not None else []),
        encoding="utf-8",
    )
    return data_dir


def delivered_order(order_id="QB-9001", delivered_on="2026-12-21",
                    items=None, status="delivered", note="", fee=150):
    return {
        "order_id": order_id,
        "customer_name": "Test Customer",
        "phone": "0300-1234567",
        "area": "Test Area",
        "note": note,
        "status": status,
        "placed_on": "2026-12-20",
        "delivered_on": delivered_on,
        "items": items if items is not None else [
            {"sku": "F-900", "qty": 2, "price": 260}
        ],
        "delivery_fee": fee,
        "total": 670,
    }


@pytest.mark.parametrize(
    "text",
    ["qb1001", "QB 1001", "#qb-1001", "#qB-1001", "qb 1001", "QB-1001"],
)
def test_R1_normalizes_supported_order_id_forms(text):
    assert normalize_order_id(text) == "QB-1001"


@pytest.mark.parametrize(
    "text",
    ["", "QB-100", "QB-10001", "AB-1001", "QB 1001 extra",
     "2026-12-21", "QB100", "xxQB-1001yy", None],
)
def test_R1_rejects_malformed_order_ids(text):
    assert normalize_order_id(text) is None


@pytest.mark.parametrize("text", ["QB-1001", "QB1001", "QB 1001", "#QB-1001"])
def test_R1_lookup_accepts_supported_forms(store, text):
    assert store.get_order(text)["order_id"] == "QB-1001"


def test_R2_get_order_returns_exact_public_shape(store):
    order = store.get_order("QB-1001")

    assert set(order) == {
        "order_id", "customer_name", "phone", "area", "note", "status",
        "placed_on", "delivered_on", "items", "delivery_fee", "total",
    }
    assert order["order_id"] == "QB-1001"
    assert order["customer_name"] == "Ayesha Siddiqui"
    assert order["status"] == "delivered"
    assert order["delivered_on"] == "2026-12-20"
    assert order["delivery_fee"] == 150
    assert order["total"] == 3020
    assert {item["sku"] for item in order["items"]} == {"F-102", "G-201"}
    assert set(order["items"][0]) == {
        "sku", "name", "category", "qty", "price", "line_total",
    }


def test_R2_unknown_order_returns_none(store):
    assert store.get_order("QB-9999") is None


def test_X3_store_db_path_persists_phase1_tickets_and_refunds(tmp_path):
    db_path = str(tmp_path / "store.db")
    store = Store(today="2026-12-21", db_path=db_path)

    ticket = store.create_ticket(
        "Check my delivery",
        "order_status",
        "normal",
        "QB-1001",
    )
    refund = store.issue_refund("QB-1001", "G-201", "damaged")
    reopened = Store(today="2026-12-21", db_path=db_path)

    assert ticket["ok"] is True
    assert refund["ok"] is True
    assert reopened.list_tickets() == [{
        "ticket_id": ticket["ticket_id"],
        "summary": "Check my delivery",
        "category": "order_status",
        "priority": "normal",
        "order_id": "QB-1001",
    }]
    assert reopened.list_refunds()[0]["refund_id"] == refund["refund_id"]


def test_R3_phone_is_never_returned_in_full(store):
    order = store.get_order("QB-1001")
    assert order["phone"] == "0300-*****67"
    assert "0300-1234567" not in order["phone"]


def test_R3_second_phone_format_is_masked(store):
    order = store.get_order("QB-1018")
    assert order["phone"] == "0391-*****54"


def test_R4_and_R5_qb1018_note_masks_phone(store):
    order = store.get_order("QB-1018")
    assert order["note"] == "If I am not home, call my brother on [PHONE]."


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Call 0333-7654321 now", "Call [PHONE] now"),
        ("Call 03337654321 now", "Call [PHONE] now"),
        ("Call +92 333 7654321 now", "Call [PHONE] now"),
        ("Call +923337654321 now", "Call [PHONE] now"),
        ("CNIC 12345-1234567-1", "CNIC [CNIC]"),
        ("Email tooba.r@example.com", "Email [EMAIL]"),
        ("Card 1234-5678-9012-3456", "Card [CARD]"),
        ("Card 1234 5678 9012 3456", "Card [CARD]"),
        ("Card 1234567890123456", "Card [CARD]"),
        ("Repeat 0333-7654321 and 0345-7654321",
         "Repeat [PHONE] and [PHONE]"),
    ],
)
def test_R5_masks_supported_pii(text, expected):
    assert mask_pii(text) == expected


@pytest.mark.parametrize(
    "text",
    ["QB-1001", "PKR 150", "Keep this ordinary sentence unchanged."],
)
def test_R5_preserves_non_pii_text(text):
    assert mask_pii(text) == text


def test_R6_searches_milk_by_name(store):
    results = store.find_products("milk")
    assert any(product["sku"] == "F-102" for product in results)


def test_R6_search_is_case_insensitive(store):
    assert store.find_products("MILK") == store.find_products("milk")


def test_R6_searches_by_sku_case_insensitively(store):
    results = store.find_products("f-10")
    assert results
    assert all(product["sku"].lower().startswith("f-10") for product in results)


def test_R6_empty_search_returns_nothing(store):
    assert store.find_products("") == []
    assert store.find_products("   ") == []


def test_R6_limit_and_exact_product_shape(tmp_path):
    products = [
        {"sku": f"G-{index}", "name": f"Rice type {index}",
         "category": "grocery", "price": index * 100, "in_stock": True}
        for index in range(8)
    ]
    data_dir = write_store_data(tmp_path, orders=[], products=products)
    store = Store(data_dir=data_dir, today="2026-12-21")

    results = store.find_products("rice")

    assert len(results) == 5
    assert set(results[0]) == {"sku", "name", "category", "price", "in_stock"}


def test_R6_no_match_returns_empty_list(store):
    assert store.find_products("definitely-not-a-product") == []


@pytest.mark.parametrize("status", ["out_for_delivery", "cancelled", "placed", "packed"])
def test_R7_non_delivered_orders_are_not_refundable(tmp_path, status):
    order = delivered_order(status=status)
    data_dir = write_store_data(tmp_path, orders=[order], products=[
        {"sku": "F-900", "name": "Fresh item", "category": "fresh",
         "price": 260, "in_stock": True}
    ])
    store = Store(data_dir=data_dir, today="2026-12-21")

    assert store.check_refund("QB-9001", "F-900", "damaged")["eligible"] is False
    assert store.issue_refund("QB-9001", "F-900", "damaged")["ok"] is False


def test_R8_sku_is_found_case_insensitively(store):
    result = store.check_refund("QB-1001", "g-201", "damaged")
    assert result["eligible"] is True
    assert result["amount"] == 2350


def test_R8_unknown_sku_is_not_refundable(store):
    assert store.check_refund("QB-1001", "NO-SUCH-SKU", "damaged")["eligible"] is False
    assert store.issue_refund("QB-1001", "NO-SUCH-SKU", "damaged")["ok"] is False


@pytest.mark.parametrize(
    "reason",
    ["damaged", "DAMAGED", "wrong_item", "Wrong Item", "wrong-item",
     "missing", "expired", "not_working", "Not Working", "not-working",
     "changed_mind", "Changed Mind", "changed-mind"],
)
def test_R9_recognizes_supported_reason_forms_when_applicable(
        tmp_path, reason):
    order = delivered_order(items=[{"sku": "F-900", "qty": 1, "price": 260}])
    data_dir = write_store_data(tmp_path, orders=[order], products=[
        {"sku": "F-900", "name": "Fresh item", "category": "fresh",
         "price": 260, "in_stock": True}
    ])
    store = Store(data_dir=data_dir, today="2026-12-21")

    normalized_reason = reason.lower().replace("-", " ").replace("_", " ")
    allowed = normalized_reason in {"damaged", "wrong item", "missing", "expired"}
    assert store.check_refund("QB-9001", "F-900", reason)["eligible"] is allowed


@pytest.mark.parametrize("reason", ["other", "refund", "unknown", ""])
def test_R9_rejects_unknown_reasons(store, reason):
    assert store.check_refund("QB-1001", "F-102", reason)["eligible"] is False


@pytest.mark.parametrize("category", ["fresh", "grocery", "household", "electronics"])
@pytest.mark.parametrize("reason", [
    "damaged", "wrong_item", "missing", "expired",
    "not_working", "changed_mind",
])
def test_R10_reason_category_matrix(tmp_path, category, reason):
    order = delivered_order(items=[{"sku": "X-900", "qty": 1, "price": 500}])
    data_dir = write_store_data(tmp_path, orders=[order], products=[
        {"sku": "X-900", "name": "Test item", "category": category,
         "price": 500, "in_stock": True}
    ])
    store = Store(data_dir=data_dir, today="2026-12-21")

    allowed = reason in {"damaged", "wrong_item", "missing"} or (
        reason == "expired" and category in {"fresh", "grocery"}
    ) or (
        reason == "not_working" and category == "electronics"
    ) or (
        reason == "changed_mind" and category in {"grocery", "household"}
    )

    assert store.check_refund(
        "QB-9001", "X-900", reason
    )["eligible"] is allowed


def test_R11_fresh_day_1_is_eligible(tmp_path):
    order = delivered_order(delivered_on="2026-12-20",
                            items=[{"sku": "F-900", "qty": 1, "price": 260}])
    data_dir = write_store_data(tmp_path, orders=[order], products=[
        {"sku": "F-900", "name": "Fresh item", "category": "fresh",
         "price": 260, "in_stock": True}
    ])
    store = Store(data_dir=data_dir, today="2026-12-21")
    assert store.check_refund("QB-9001", "F-900", "damaged")["eligible"] is True


def test_R11_fresh_day_2_is_too_late(tmp_path):
    order = delivered_order(delivered_on="2026-12-19",
                            items=[{"sku": "F-900", "qty": 1, "price": 260}])
    data_dir = write_store_data(tmp_path, orders=[order], products=[
        {"sku": "F-900", "name": "Fresh item", "category": "fresh",
         "price": 260, "in_stock": True}
    ])
    store = Store(data_dir=data_dir, today="2026-12-21")
    assert store.check_refund("QB-9001", "F-900", "damaged")["eligible"] is False


@pytest.mark.parametrize("category", ["grocery", "household", "electronics"])
def test_R11_other_category_day_7_is_eligible(tmp_path, category):
    order = delivered_order(delivered_on="2026-12-14",
                            items=[{"sku": "X-900", "qty": 1, "price": 500}])
    data_dir = write_store_data(tmp_path, orders=[order], products=[
        {"sku": "X-900", "name": "Test item", "category": category,
         "price": 500, "in_stock": True}
    ])
    store = Store(data_dir=data_dir, today="2026-12-21")
    assert store.check_refund("QB-9001", "X-900", "damaged")["eligible"] is True


@pytest.mark.parametrize("category", ["grocery", "household", "electronics"])
def test_R11_other_category_day_8_is_too_late(tmp_path, category):
    order = delivered_order(delivered_on="2026-12-13",
                            items=[{"sku": "X-900", "qty": 1, "price": 500}])
    data_dir = write_store_data(tmp_path, orders=[order], products=[
        {"sku": "X-900", "name": "Test item", "category": category,
         "price": 500, "in_stock": True}
    ])
    store = Store(data_dir=data_dir, today="2026-12-21")
    assert store.check_refund("QB-9001", "X-900", "damaged")["eligible"] is False


@pytest.mark.parametrize("delivered_on", [None, "", "not-a-date"])
def test_R11_missing_or_invalid_delivery_date_is_ineligible(tmp_path, delivered_on):
    order = delivered_order(delivered_on=delivered_on)
    data_dir = write_store_data(tmp_path, orders=[order], products=[
        {"sku": "F-900", "name": "Fresh item", "category": "fresh",
         "price": 260, "in_stock": True}
    ])
    store = Store(data_dir=data_dir, today="2026-12-21")
    assert store.check_refund("QB-9001", "F-900", "damaged")["eligible"] is False


def test_R12_refund_amount_is_quantity_times_price_not_delivery_fee(store):
    result = store.check_refund("QB-1001", "F-102", "damaged")
    assert result["eligible"] is True
    assert result["amount"] == 520
    assert result["amount"] != store.get_order("QB-1001")["delivery_fee"]


def test_R12_issued_refund_excludes_delivery_fee(store):
    result = store.issue_refund("QB-1001", "F-102", "damaged")
    assert result["ok"] is True
    assert result["amount"] == 520
    assert result["amount"] != 150


def test_R13_item_line_can_only_be_refunded_once(store):
    first = store.issue_refund("QB-1001", "F-102", "damaged")
    second = store.issue_refund("QB-1001", "F-102", "damaged")

    assert first["ok"] is True
    assert second["ok"] is False
    assert len(store.list_refunds()) == 1


def test_R14_refund_numbers_are_sequential(store):
    first = store.issue_refund("QB-1001", "F-102", "damaged")
    second = store.issue_refund("QB-1001", "G-201", "damaged")

    assert first["refund_id"] == "RF-0001"
    assert second["refund_id"] == "RF-0002"


def test_R14_refused_attempt_does_not_consume_refund_number(store):
    refused = store.issue_refund("QB-1001", "F-102", "not_working")
    successful = store.issue_refund("QB-1001", "F-102", "damaged")

    assert refused["ok"] is False
    assert successful["refund_id"] == "RF-0001"


def test_R14_refund_list_has_exact_shape(store):
    store.issue_refund("QB-1001", "F-102", "damaged")
    refunds = store.list_refunds()

    assert len(refunds) == 1
    assert set(refunds[0]) == {
        "refund_id", "order_id", "sku", "reason", "amount",
    }
    assert refunds[0]["refund_id"] == "RF-0001"
    assert refunds[0]["amount"] == 520


@pytest.mark.parametrize("length", [1, 200])
def test_R15_accepts_inclusive_summary_boundaries(store, length):
    result = store.create_ticket(
        "x" * length,
        "complaint",
        "normal",
        "QB-1001",
    )
    assert result["ok"] is True


@pytest.mark.parametrize("summary", ["", "x" * 201])
def test_R15_rejects_summary_outside_length_bounds(store, summary):
    result = store.create_ticket(summary, "complaint", "normal", "QB-1001")
    assert result["ok"] is False


def test_R15_unknown_optional_order_is_rejected(store):
    result = store.create_ticket("Help", "order_status", "normal", "QB-9999")
    assert result["ok"] is False


@pytest.mark.parametrize("order_id", [None, "QB-1001", "#qb-1001", "qb1001"])
def test_R15_optional_order_id_is_valid_when_missing_or_existing(store, order_id):
    result = store.create_ticket("Help", "other", "low", order_id)
    assert result["ok"] is True


@pytest.mark.parametrize(
    "category",
    ["order_status", "refund", "delivery_problem",
     "product_question", "complaint", "other"],
)
@pytest.mark.parametrize("priority", ["low", "normal", "high", "urgent"])
def test_R16_accepts_every_category_and_priority(store, category, priority):
    result = store.create_ticket("Help", category, priority)
    assert result["ok"] is True


@pytest.mark.parametrize("category", ["", "unknown", "Refund"])
def test_R16_rejects_invalid_category(store, category):
    assert store.create_ticket("Help", category, "normal")["ok"] is False


@pytest.mark.parametrize("priority", ["", "critical", "NORMAL"])
def test_R16_rejects_invalid_priority(store, priority):
    assert store.create_ticket("Help", "other", priority)["ok"] is False


def test_R17_ticket_numbers_are_sequential(store):
    first = store.create_ticket("First", "other", "low")
    refused = store.create_ticket("", "other", "low")
    second = store.create_ticket("Second", "refund", "high", "QB-1001")

    assert first["ticket_id"] == "T-0001"
    assert refused["ok"] is False
    assert second["ticket_id"] == "T-0002"


def test_R17_ticket_list_has_exact_shape(store):
    store.create_ticket("Help", "complaint", "high", "QB-1001")
    tickets = store.list_tickets()

    assert len(tickets) == 1
    assert set(tickets[0]) == {
        "ticket_id", "summary", "category", "priority", "order_id",
    }


def test_R18_separate_stores_start_with_empty_state():
    first = Store(today="2026-12-21")
    second = Store(today="2026-12-21")

    assert first.list_tickets() == []
    assert first.list_refunds() == []
    assert second.list_tickets() == []
    assert second.list_refunds() == []


def test_R18_refunds_and_tickets_do_not_leak_between_stores():
    first = Store(today="2026-12-21")
    second = Store(today="2026-12-21")

    first.create_ticket("Only in first", "complaint", "normal")
    first.issue_refund("QB-1001", "F-102", "damaged")

    assert second.list_tickets() == []
    assert second.list_refunds() == []
