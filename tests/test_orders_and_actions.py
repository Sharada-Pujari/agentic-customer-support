from sqlalchemy import func, select

from app.db.context import reset_current_session, set_current_session
from app.db.models import Order, Refund
from app.services.support import (
    cancel_order,
    check_cancellation_eligibility,
    check_refund_eligibility,
    create_refund_request,
    get_customer_orders,
    get_order_details,
)
from tests.conftest import customer


def test_order_lookup_returns_only_the_owner_record(db):
    maya = customer(db, "maya.chen@northstar-goods.example")
    result = get_order_details(db, "ORD-1001", maya.id)
    assert result["ok"] is True
    assert result["data"]["item"] == "Harbor Headphones"
    assert result["data"]["status"] == "delivered"


def test_delivery_status_includes_tracking_for_a_shipped_order(db):
    maya = customer(db, "maya.chen@northstar-goods.example")
    result = get_order_details(db, "ord-1003", maya.id)
    assert result["data"]["status"] == "shipped"
    assert result["data"]["tracking_number"] == "NSF1003"


def test_customer_order_list_hides_other_accounts(db):
    maya = customer(db, "maya.chen@northstar-goods.example")
    result = get_customer_orders(db, maya.id)
    codes = {order["order_id"] for order in result["data"]["orders"]}
    assert "ORD-1001" in codes
    assert "ORD-2001" not in codes


def test_unknown_customer_cannot_read_an_order(db):
    maya = customer(db, "maya.chen@northstar-goods.example")
    result = get_order_details(db, "ORD-2001", maya.id)
    assert result["ok"] is False
    assert result["error"] == "unauthorized"
    assert "Field Watch" not in result["message"]
    assert "amount" not in result


def test_invalid_and_missing_order_ids(db):
    maya = customer(db, "maya.chen@northstar-goods.example")
    invalid = get_order_details(db, "DROP TABLE", maya.id)
    missing = get_order_details(db, "ORD-9999", maya.id)
    assert invalid["error"] == "invalid_input"
    assert missing["error"] == "not_found"


def test_refund_and_cancellation_eligibility(db):
    maya = customer(db, "maya.chen@northstar-goods.example")
    assert check_refund_eligibility(db, "ORD-1001", maya.id)["eligible"] is True
    old = check_refund_eligibility(db, "ORD-1004", maya.id)
    assert old["eligible"] is False
    assert any("window" in reason.lower() for reason in old["reasons"])
    shipped = check_cancellation_eligibility(db, "ORD-1003", maya.id)
    assert shipped["eligible"] is False
    placed = check_cancellation_eligibility(db, "ORD-1002", maya.id)
    assert placed["eligible"] is True


def test_duplicate_refund_request_does_not_insert_a_second_row(db):
    maya = customer(db, "maya.chen@northstar-goods.example")
    first = create_refund_request(db, "ORD-1001", "The headphones arrived scuffed.", "same-key", maya.id)
    second = create_refund_request(db, "ORD-1001", "The headphones arrived scuffed.", "same-key", maya.id)
    db.commit()
    count = db.scalar(select(func.count()).select_from(Refund).where(Refund.idempotency_key == "same-key"))
    assert first["executed"] is True
    assert second["duplicate"] is True
    assert first["reference"] == second["reference"]
    assert count == 1


def test_duplicate_cancel_does_not_change_the_order_twice(db):
    maya = customer(db, "maya.chen@northstar-goods.example")
    first = cancel_order(db, "ORD-1002", "cancel-key", maya.id)
    second = cancel_order(db, "ORD-1002", "cancel-key", maya.id)
    order = db.scalar(select(Order).where(Order.order_code == "ORD-1002"))
    assert first["duplicate"] is False
    assert second["duplicate"] is True
    assert order.status == "cancelled"


def test_tool_failure_is_reported_without_claiming_success(db):
    from app.tools.orders import get_order_details as tool_lookup

    maya = customer(db, "maya.chen@northstar-goods.example")
    token = set_current_session(db)

    def explode():
        raise RuntimeError("database offline")

    import app.tools.orders as order_tools

    original = order_tools.support_service.get_order_details
    order_tools.support_service.get_order_details = lambda *args, **kwargs: explode()
    try:
        result = tool_lookup("ORD-1001", maya.id, session=db)
    finally:
        order_tools.support_service.get_order_details = original
        reset_current_session(token)
    assert result["ok"] is False
    assert result["error"] == "api_failure"
    assert "success" not in result["message"].lower()
