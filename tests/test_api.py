from sqlalchemy import select

from app.db.models import Order
from tests.conftest import auth, login


def test_health_and_login(client):
    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["database"] == "ok"
    assert body["llm_backend"] == "scripted"
    bad = client.post("/api/auth/login", json={"email": "maya.chen@northstar-goods.example", "password": "wrong"})
    assert bad.status_code == 401
    token = login(client)
    me = client.get("/api/auth/me", headers=auth(token))
    assert me.json()["customer"]["full_name"] == "Maya Chen"
    assert me.json()["customer"]["role"] == "customer"


def test_chat_order_and_approval_endpoints(client, db):
    token = login(client)
    chat = client.post(
        "/api/chat",
        headers=auth(token),
        json={"message": "I want a refund for ORD-1001"},
    )
    assert chat.status_code == 200, chat.text
    pending = chat.json()["pending_action"]
    assert pending["action_type"] == "refund"
    empty = client.post("/api/chat", headers=auth(token), json={"message": "   "})
    assert empty.status_code == 422
    approved = client.post(f"/api/approvals/{pending['id']}/approve", headers=auth(token))
    assert approved.status_code == 200, approved.text
    assert approved.json()["action_result"]["executed"] is True
    assert approved.json()["order"]["order_id"] == "ORD-1001"
    assert approved.json()["order"]["status"] == "refund_requested"
    order = db.scalar(select(Order).where(Order.order_code == "ORD-1001"))
    db.refresh(order)
    assert order.status == "refund_requested"
    history = client.get(f"/api/conversations/{chat.json()['conversation_id']}", headers=auth(token))
    assert history.status_code == 200
    assert len(history.json()["messages"]) >= 2


def test_order_api_authorization_and_validation(client):
    token = login(client)
    own = client.get("/api/orders/ORD-1002", headers=auth(token))
    other = client.get("/api/orders/ORD-2001", headers=auth(token))
    invalid = client.get("/api/orders/not-an-order", headers=auth(token))
    assert own.status_code == 200
    assert own.json()["item"] == "Stoneware Kettle"
    assert other.status_code == 403
    assert "Field Watch" not in other.text
    assert invalid.status_code == 422


def test_admin_summary_is_limited_to_admins(client):
    customer_token = login(client)
    admin_token = login(client, "priya.nair@northstar-goods.example")
    denied = client.get("/api/admin/summary", headers=auth(customer_token))
    allowed = client.get("/api/admin/summary", headers=auth(admin_token))
    assert denied.status_code == 403
    assert allowed.status_code == 200
    assert "tickets" in allowed.json()


def test_ticket_endpoint_and_missing_conversation(client):
    token = login(client)
    created = client.post("/api/tickets", headers=auth(token), json={"query": "The box was dented."})
    missing = client.post(
        "/api/tickets",
        headers=auth(token),
        json={"query": "The box was dented.", "conversation_id": "missing"},
    )
    assert created.status_code == 200
    assert created.json()["reference"].startswith("TCK-")
    assert missing.status_code == 404


def test_live_model_without_a_key_is_a_configuration_error(monkeypatch):
    monkeypatch.setenv("LLM_BACKEND", "openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    from app.config import reset_settings
    from app.errors import ConfigurationError
    from app.llm.client import build_supervisor

    reset_settings()
    try:
        try:
            build_supervisor()
            raised = False
        except ConfigurationError as exc:
            raised = True
            assert "OPENAI_API_KEY" in str(exc)
        assert raised is True
    finally:
        monkeypatch.setenv("LLM_BACKEND", "scripted")
        reset_settings()
