"""End-to-end checks for the customer, agent, and admin workflow."""

from sqlalchemy import select

from app.db.models import AgentExecutionLog, Order, PendingAction, SupportTicket
from tests.conftest import auth, customer, login

MAYA = "maya.chen@northstar-goods.example"
AGENT = "aisha.rahman@northstar-goods.example"
ADMIN = "priya.nair@northstar-goods.example"


def _chat(client, token, message, conversation_id=None):
    body = {"message": message}
    if conversation_id:
        body["conversation_id"] = conversation_id
    response = client.post("/api/chat", headers=auth(token), json=body)
    assert response.status_code == 200, response.text
    return response.json()


def _ticket_for(db, conversation_id):
    return db.scalar(
        select(SupportTicket)
        .where(SupportTicket.conversation_id == conversation_id)
        .order_by(SupportTicket.id.desc())
    )


def test_order_status_is_resolved_without_a_ticket(client, db):
    token = login(client, MAYA)
    result = _chat(client, token, "What is the status of ORD-1003?")
    assert result["outcome"] == "completed"
    assert result["order"]["order_id"] == "ORD-1003"
    assert result["order"]["status"] == "shipped"
    assert "Wool Jacket" in result["response"]
    db.expire_all()
    assert _ticket_for(db, result["conversation_id"]) is None
    steps = db.scalars(
        select(AgentExecutionLog).where(AgentExecutionLog.conversation_id == result["conversation_id"])
    ).all()
    assert any(step.agent_name == "supervisor" for step in steps)
    assert any(step.agent_name == "order" and step.status == "success" for step in steps)


def test_refund_checks_policy_and_waits_for_approval(client, db):
    token = login(client, MAYA)
    result = _chat(client, token, "I want a refund for ORD-1001")
    assert result["outcome"] == "awaiting_approval"
    assert result["pending_action"]["status"] == "pending"
    assert result["pending_action"]["action_type"] == "refund"
    assert "eligible" in result["response"].lower()
    assert "policy" in result["response"].lower()
    db.expire_all()
    order = db.scalar(select(Order).where(Order.order_code == "ORD-1001"))
    assert order.status == "delivered"
    assert order.refunds == []


def test_customer_approves_a_cancellation(client, db):
    token = login(client, MAYA)
    result = _chat(client, token, "Cancel order ORD-1002")
    action_id = result["pending_action"]["id"]
    approved = client.post(f"/api/approvals/{action_id}/approve", headers=auth(token))
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["action_result"]["executed"] is True
    assert body["order"]["status"] == "cancelled"
    db.expire_all()
    order = db.scalar(select(Order).where(Order.order_code == "ORD-1002"))
    action = db.get(PendingAction, action_id)
    assert order.status == "cancelled"
    assert action.status == "executed"
    assert action.resolved_at is not None


def test_escalated_ticket_is_assigned_updated_and_visible_to_the_customer(client, db):
    maya = login(client, MAYA)
    admin = login(client, ADMIN)
    agent = login(client, AGENT)
    result = _chat(client, maya, "I need a human support agent for ORD-1003")
    assert result["outcome"] == "escalated"
    db.expire_all()
    ticket = _ticket_for(db, result["conversation_id"])
    assert ticket is not None
    assert ticket.status == "escalated"
    assert ticket.order_code == "ORD-1003"
    assert ticket.customer_id == customer(db, MAYA).id
    assert ticket.assignee_id is None

    agent_row = customer(db, AGENT)
    assigned = client.patch(
        f"/api/admin/tickets/{ticket.id}",
        headers=auth(admin),
        json={"assignee_id": agent_row.id},
    )
    assert assigned.status_code == 200, assigned.text
    queue = client.get("/api/agent/tickets?view=assigned", headers=auth(agent))
    assert any(item["id"] == ticket.id for item in queue.json()["tickets"])

    detail = client.get(f"/api/agent/tickets/{ticket.id}", headers=auth(agent))
    assert detail.status_code == 200
    body = detail.json()
    assert body["order"]["order_id"] == "ORD-1003"
    assert any(message["role"] == "user" for message in body["messages"])
    assert any(step["agent"] == "supervisor" for step in body["trace"])
    assert body["notes"] == []

    note = client.post(
        f"/api/agent/tickets/{ticket.id}/notes",
        headers=auth(agent),
        json={"body": "Warehouse confirmed the jacket is on the truck."},
    )
    assert note.status_code == 200
    updated = client.patch(
        f"/api/agent/tickets/{ticket.id}",
        headers=auth(agent),
        json={"status": "in_progress"},
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "in_progress"

    seen = client.get(f"/api/tickets/{ticket.id}", headers=auth(maya))
    assert seen.status_code == 200
    customer_view = seen.json()
    assert customer_view["status"] == "in_progress"
    assert any(item["status"] == "in_progress" for item in customer_view["updates"])
    assert customer_view["notes"] == []
    assert customer_view["trace"] == []
    assert "Warehouse confirmed" not in seen.text

    admin_view = client.get(f"/api/admin/tickets/{ticket.id}", headers=auth(admin))
    assert admin_view.status_code == 200
    assert any(step["agent"] == "supervisor" for step in admin_view.json()["trace"])
    logs = client.get("/api/admin/logs", headers=auth(admin))
    assert logs.status_code == 200
    assert any(row["conversation_id"] == result["conversation_id"] for row in logs.json()["logs"])


def test_failed_tool_escalates_and_records_the_error(client, db, monkeypatch):
    def broken(order_id, customer_id, session=None):
        return {
            "ok": False,
            "error": "api_failure",
            "message": "The order service did not respond.",
        }

    monkeypatch.setattr("app.agents.order_agent.get_order_details", broken)
    token = login(client, MAYA)
    result = _chat(client, token, "What is the status of ORD-1003?")
    assert result["outcome"] == "failed"
    assert "TCK-" in result["response"]
    db.expire_all()
    ticket = _ticket_for(db, result["conversation_id"])
    assert ticket.status == "escalated"
    assert ticket.order_code == "ORD-1003"
    logs = db.scalars(
        select(AgentExecutionLog).where(AgentExecutionLog.conversation_id == result["conversation_id"])
    ).all()
    assert any(row.status == "error" for row in logs)
    hidden = client.get(f"/api/tickets/{ticket.id}", headers=auth(token))
    assert hidden.json()["trace"] == []


def test_status_transition_and_demo_order_rules(client, db):
    admin = login(client, ADMIN)
    maya = login(client, MAYA)
    closed = db.scalar(select(SupportTicket).where(SupportTicket.subject == "Demo: closed mug note"))
    illegal = client.patch(
        f"/api/admin/tickets/{closed.id}",
        headers=auth(admin),
        json={"status": "open"},
    )
    assert illegal.status_code == 422
    created = client.post(
        "/api/admin/orders",
        headers=auth(admin),
        json={"customer_id": customer(db, MAYA).id, "item_name": "Desk tray", "amount_cents": 2400},
    )
    assert created.status_code == 200, created.text
    code = created.json()["order_id"]
    assert client.get(f"/api/orders/{code}", headers=auth(maya)).status_code == 200
    denied = client.post(
        "/api/admin/orders",
        headers=auth(maya),
        json={"customer_id": customer(db, MAYA).id, "item_name": "Secret", "amount_cents": 100},
    )
    assert denied.status_code == 403
    missing = client.post("/api/orders", headers=auth(maya), json={"item_name": "Anything"})
    assert missing.status_code == 405
