"""Northstar Goods support desk.

The page talks only to the API. It never decides that a refund or cancellation
succeeded; it shows the outcome returned after the backend confirms it.
"""

import os

import httpx
import streamlit as st

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")

st.set_page_config(page_title="Northstar Support", page_icon="N", layout="wide")
st.markdown(
    """
    <style>
      .stApp { background: #f4f1ea; color: #1f2a24; }
      [data-testid="stSidebar"] { background: #1f2a24; }
      [data-testid="stSidebar"] * { color: #f4f1ea; }
      .block-container { padding-top: 1.4rem; }
      .northstar-card {
        background: #fffdf8;
        border: 1px solid #ddd4c4;
        border-radius: 14px;
        padding: 0.9rem 1rem;
        margin-bottom: 0.7rem;
      }
      .eyebrow { letter-spacing: 0.08em; text-transform: uppercase; font-size: 0.75rem; color: #6d6256; }
    </style>
    """,
    unsafe_allow_html=True,
)


def request(method: str, path: str, token: str | None = None, payload: dict | None = None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        with httpx.Client(timeout=60) as client:
            response = client.request(method, f"{API_BASE_URL}{path}", headers=headers, json=payload)
    except httpx.HTTPError as exc:
        return None, f"The API at {API_BASE_URL} is not reachable ({exc.__class__.__name__})."
    if response.status_code >= 400:
        detail = response.json().get("detail") if response.headers.get("content-type", "").startswith("application/json") else response.text
        return None, detail or f"Request failed ({response.status_code})."
    return response.json(), None


def login_screen() -> None:
    st.title("Northstar Goods support")
    st.caption("A multi-agent desk for orders, policy, and approved refunds or cancellations.")
    accounts, error = request("GET", "/api/auth/demo-accounts")
    if error:
        st.error(error)
        st.info("Start the API first, then refresh this page.")
        return
    options = {item["email"]: item for item in accounts.get("accounts", [])}
    if not options:
        st.warning("No demo customers are seeded yet.")
        return
    email = st.selectbox("Demo customer", list(options))
    password = st.text_input("Password", value=accounts.get("password_hint") or "", type="password")
    selected = options[email]
    st.write(f"{selected['full_name']} {'· administrator' if selected['is_admin'] else '· customer'}")
    if st.button("Sign in", type="primary"):
        body, login_error = request("POST", "/api/auth/login", payload={"email": email, "password": password})
        if login_error:
            st.error(login_error)
            return
        st.session_state.token = body["token"]
        st.session_state.customer = body["customer"]
        st.session_state.conversation_id = None
        st.session_state.messages = []
        st.rerun()


def load_messages(conversation_id: str) -> None:
    body, error = request("GET", f"/api/conversations/{conversation_id}", token=st.session_state.token)
    if error:
        st.error(error)
        return
    st.session_state.messages = body.get("messages", [])
    st.session_state.conversation_id = conversation_id


def sidebar() -> str:
    customer = st.session_state.customer
    st.sidebar.markdown(f"**{customer['full_name']}**")
    st.sidebar.caption(customer["email"])
    health, health_error = request("GET", "/health")
    if health_error:
        st.sidebar.error("API health check failed.")
    else:
        model = "ready" if health.get("llm_configured") else "not configured"
        st.sidebar.caption(f"Model: {health.get('llm_backend')} ({model})")
    if st.sidebar.button("New conversation"):
        st.session_state.conversation_id = None
        st.session_state.messages = []
        st.rerun()
    conversations, error = request("GET", "/api/conversations", token=st.session_state.token)
    if error:
        st.sidebar.error(error)
    else:
        for item in conversations.get("conversations", []):
            if st.sidebar.button(item["title"] or "Conversation", key=f"conv-{item['id']}"):
                load_messages(item["id"])
                st.rerun()
    if st.sidebar.button("Sign out"):
        for key in ("token", "customer", "conversation_id", "messages", "latest"):
            st.session_state.pop(key, None)
        st.rerun()
    pages = ["Support", "Orders"]
    if customer.get("is_admin"):
        pages.append("Admin")
    return st.sidebar.radio("View", pages)


def render_messages() -> None:
    if not st.session_state.messages:
        st.markdown('<div class="northstar-card">Ask about an order, a policy, a refund, or a cancellation. Use an order ID such as ORD-1001.</div>', unsafe_allow_html=True)
        return
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.write(message["content"])


def support_page() -> None:
    st.markdown('<p class="eyebrow">Customer desk</p>', unsafe_allow_html=True)
    st.subheader("Conversation")
    left, right = st.columns([1.5, 1])
    with left:
        render_messages()
        pending = (st.session_state.get("latest") or {}).get("pending_action")
        if pending and pending.get("status") == "pending":
            st.warning(pending.get("summary") or "Approval is required.")
            approve, reject = st.columns(2)
            if approve.button("Approve action", type="primary"):
                decide(pending["id"], "approve")
            if reject.button("Reject action"):
                decide(pending["id"], "reject")
        prompt = st.chat_input("Write a message")
        if prompt:
            send_message(prompt)
    with right:
        latest = st.session_state.get("latest") or {}
        st.markdown("**Order**")
        order = latest.get("order")
        if order:
            st.write(f"**{order.get('order_id')}** · {order.get('item')}")
            st.write(f"{order.get('status')} · {order.get('amount')}")
            if order.get("delivery_state"):
                st.write(order["delivery_state"])
            if order.get("tracking_number"):
                st.write(f"Tracking {order['tracking_number']} · {order.get('carrier') or 'carrier'}")
        else:
            st.caption("Order details appear here after a lookup.")
        st.markdown("**Policy sources**")
        sources = latest.get("sources") or []
        if not sources:
            st.caption("No policy passage was used.")
        for source in sources:
            with st.expander(source.get("source", "policy")):
                st.write(source.get("text"))
        result = latest.get("action_result")
        st.markdown("**Action result**")
        if result:
            st.write(result.get("message") or "The backend returned a result.")
            if result.get("reference"):
                st.write(f"Reference: {result['reference']}")
            if result.get("payment_processing") == "simulated":
                st.caption("Simulated backend. No payment was processed.")
        else:
            st.caption("No refund or cancellation has been confirmed.")
        with st.expander("Agent trace"):
            trace = latest.get("trace") or []
            if not trace:
                st.caption("The trace appears after a message.")
            for entry in trace:
                st.write(f"{entry.get('agent')} · {entry.get('status')}")
                st.caption(entry.get("summary"))


def send_message(prompt: str) -> None:
    with st.spinner("Working through the agents..."):
        body, error = request(
            "POST",
            "/api/chat",
            token=st.session_state.token,
            payload={"message": prompt, "conversation_id": st.session_state.conversation_id},
        )
    if error:
        st.error(error)
        return
    st.session_state.conversation_id = body["conversation_id"]
    st.session_state.latest = body
    load_messages(body["conversation_id"])
    st.rerun()


def decide(action_id: int, decision: str) -> None:
    with st.spinner("Recording your decision..."):
        body, error = request("POST", f"/api/approvals/{action_id}/{decision}", token=st.session_state.token)
    if error:
        st.error(error)
        return
    st.session_state.latest = body
    load_messages(body["conversation_id"])
    st.rerun()


def orders_page() -> None:
    st.subheader("Your orders")
    body, error = request("GET", "/api/orders", token=st.session_state.token)
    if error:
        st.error(error)
        return
    orders = body.get("orders", [])
    if not orders:
        st.info("No orders are on this account.")
        return
    for order in orders:
        st.write(f"**{order['order_id']}** · {order['item']}")
        st.write(
            f"{order['status']} · {order['amount']} · {order.get('delivery_state') or ''} · {order.get('destination') or ''}"
        )
        st.divider()


def admin_page() -> None:
    st.subheader("Operations")
    body, error = request("GET", "/api/admin/summary", token=st.session_state.token)
    if error:
        st.error(error)
        return
    tickets = body.get("tickets", {})
    columns = st.columns(4)
    columns[0].metric("Open tickets", tickets.get("open", 0))
    columns[1].metric("Refund records", body.get("refunds", 0))
    columns[2].metric("Cancellations", body.get("cancellations", 0))
    columns[3].metric("Waiting approvals", body.get("pending_actions", 0))
    st.markdown("**Agent activity**")
    activity = body.get("agent_activity") or []
    if activity:
        st.dataframe(activity, use_container_width=True, hide_index=True)
    else:
        st.caption("No agent calls have been recorded yet.")
    st.markdown("**Task outcomes**")
    outcomes = body.get("outcomes") or []
    if outcomes:
        st.dataframe(outcomes, use_container_width=True, hide_index=True)
    else:
        st.caption("No completed workflows yet.")
    st.markdown("**Tools**")
    tools = body.get("tool_activity") or []
    if tools:
        st.dataframe(tools, use_container_width=True, hide_index=True)


if "token" not in st.session_state:
    login_screen()
else:
    page = sidebar()
    if page == "Orders":
        orders_page()
    elif page == "Admin":
        admin_page()
    else:
        support_page()
