"""Direct API checks for the three application roles."""

from sqlalchemy import select

from app.db.models import Conversation, Customer, PendingAction, SupportTicket
from app.services.security import utcnow
from tests.conftest import auth, customer, login

MAYA = "maya.chen@northstar-goods.example"
LUIS = "luis.ortega@northstar-goods.example"
AGENT = "aisha.rahman@northstar-goods.example"
ADMIN = "priya.nair@northstar-goods.example"


def test_login_returns_a_distinct_role_for_each_account(client):
    roles = {}
    for email in (MAYA, AGENT, ADMIN):
        token = login(client, email)
        body = client.get("/api/auth/me", headers=auth(token))
        assert body.status_code == 200
        roles[email] = body.json()["customer"]["role"]
    assert roles == {MAYA: "customer", AGENT: "support_agent", ADMIN: "admin"}


def test_customer_data_stays_on_the_owning_account(client, db):
    maya = login(client, MAYA)
    luis = login(client, LUIS)
    overview = client.get("/api/tickets/overview", headers=auth(maya))
    assert overview.status_code == 200
    assert overview.json()["orders_total"] == 5
    own = client.get("/api/orders/ORD-1001", headers=auth(maya))
    foreign = client.get("/api/orders/ORD-2001", headers=auth(maya))
    assert own.status_code == 200
    assert foreign.status_code == 403
    tickets = client.get("/api/tickets", headers=auth(maya)).json()["tickets"]
    subjects = {item["subject"] for item in tickets}
    assert "Demo: headphones arrived dented" in subjects
    assert "Demo: watch delivery question" not in subjects
    luis_ticket = db.scalar(select(SupportTicket).where(SupportTicket.subject == "Demo: watch delivery question"))
    hidden = client.get(f"/api/tickets/{luis_ticket.id}", headers=auth(maya))
    assert hidden.status_code == 404
    denied_agent = client.get("/api/agent/tickets", headers=auth(maya))
    denied_admin = client.get("/api/admin/users", headers=auth(luis))
    assert denied_agent.status_code == 403
    assert denied_admin.status_code == 403


def test_support_agent_sees_only_permitted_tickets(client, db):
    token = login(client, AGENT)
    assigned = client.get("/api/agent/tickets?view=assigned", headers=auth(token))
    assert assigned.status_code == 200
    subjects = {item["subject"] for item in assigned.json()["tickets"]}
    assert "Demo: watch delivery question" in subjects
    assert "Demo: kettle cancel needs a person" in subjects
    assert "Demo: closed mug note" not in subjects
    closed = db.scalar(select(SupportTicket).where(SupportTicket.subject == "Demo: closed mug note"))
    assert client.get(f"/api/agent/tickets/{closed.id}", headers=auth(token)).status_code == 404
    open_ticket = db.scalar(select(SupportTicket).where(SupportTicket.subject == "Demo: headphones arrived dented"))
    detail = client.get(f"/api/agent/tickets/{open_ticket.id}", headers=auth(token))
    assert detail.status_code == 200
    assert detail.json()["customer"]["email"] == MAYA
    assert "password" not in detail.text
    note = client.post(
        f"/api/agent/tickets/{open_ticket.id}/notes",
        headers=auth(token),
        json={"body": "Asked Maya for a photo of the box."},
    )
    assert note.status_code == 200
    escalated = client.patch(
        f"/api/agent/tickets/{open_ticket.id}",
        headers=auth(token),
        json={"status": "escalated"},
    )
    assert escalated.status_code == 200
    assert escalated.json()["status"] == "escalated"
    blocked = client.patch(
        f"/api/agent/tickets/{open_ticket.id}",
        headers=auth(token),
        json={"assignee_id": 1},
    )
    assert blocked.status_code == 403
    assert client.get("/api/orders", headers=auth(token)).status_code == 403
    assert client.post("/api/chat", headers=auth(token), json={"message": "hello"}).status_code == 403
    assert client.get("/api/admin/summary", headers=auth(token)).status_code == 403


def test_admin_cannot_approve_a_customer_action_or_change_own_role(client, db):
    maya = customer(db, MAYA)
    now = utcnow()
    conversation = Conversation(
        id="rbac-conv",
        customer_id=maya.id,
        title="Refund",
        created_at=now,
        updated_at=now,
    )
    db.add(conversation)
    db.flush()
    action = PendingAction(
        conversation_id=conversation.id,
        customer_id=maya.id,
        action_type="refund",
        order_code="ORD-1001",
        reason="Damaged",
        summary="Refund ORD-1001",
        idempotency_key="rbac-approval",
        status="pending",
        created_at=now,
    )
    db.add(action)
    db.commit()
    admin = login(client, ADMIN)
    agent = login(client, AGENT)
    approve = client.post(f"/api/approvals/{action.id}/approve", headers=auth(admin))
    agent_approve = client.post(f"/api/approvals/{action.id}/approve", headers=auth(agent))
    assert approve.status_code == 403
    assert agent_approve.status_code == 403
    db.refresh(action)
    assert action.status == "pending"

    admin_row = db.scalar(select(Customer).where(Customer.email == ADMIN))
    own_role = client.patch(f"/api/admin/users/{admin_row.id}", headers=auth(admin), json={"role": "customer"})
    assert own_role.status_code == 403
    agent_row = db.scalar(select(Customer).where(Customer.email == AGENT))
    deactivated = client.patch(
        f"/api/admin/users/{agent_row.id}",
        headers=auth(admin),
        json={"is_active": False},
    )
    assert deactivated.status_code == 200
    assert client.post("/api/auth/login", json={"email": AGENT, "password": "DemoPass!123"}).status_code == 401
    restored = client.patch(
        f"/api/admin/users/{agent_row.id}",
        headers=auth(admin),
        json={"is_active": True},
    )
    assert restored.status_code == 200
    users = client.get("/api/admin/users", headers=auth(admin))
    assert users.status_code == 200
    assert {item["role"] for item in users.json()["users"]} >= {"customer", "support_agent", "admin"}
    settings = client.get("/api/admin/settings", headers=auth(admin))
    assert settings.status_code == 200
    assert "api_key" not in settings.text.lower()
    assert "openai_api_key" not in settings.text
