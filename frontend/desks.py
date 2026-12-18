"""Role-specific pages. The chat desk stays in streamlit_app."""

import os

import httpx
import streamlit as st

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")

STATUS_LABELS = {
    "open": "Open",
    "in_progress": "In progress",
    "waiting_for_customer": "Waiting for customer",
    "escalated": "Escalated",
    "resolved": "Resolved",
    "closed": "Closed",
}


def api(method: str, path: str, payload: dict | None = None):
    token = st.session_state.get("token")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        with httpx.Client(timeout=60) as client:
            response = client.request(method, f"{API_BASE_URL}{path}", headers=headers, json=payload)
    except httpx.HTTPError as exc:
        return None, f"The API at {API_BASE_URL} is not reachable ({exc.__class__.__name__})."
    if response.status_code >= 400:
        detail = response.text
        if response.headers.get("content-type", "").startswith("application/json"):
            detail = response.json().get("detail") or detail
        return None, detail or f"Request failed ({response.status_code})."
    if response.status_code == 204 or not response.content:
        return {}, None
    return response.json(), None


def _metrics(pairs: list[tuple[str, object]]) -> None:
    columns = st.columns(len(pairs))
    for column, (label, value) in zip(columns, pairs):
        column.metric(label, "—" if value is None else value)


def _tickets(rows: list[dict]) -> None:
    if not rows:
        st.info("No tickets in this view.")
        return
    st.dataframe(
        [
            {
                "Ticket": row.get("reference"),
                "Subject": row.get("subject"),
                "Status": STATUS_LABELS.get(row.get("status"), row.get("status")),
                "Priority": row.get("priority"),
                "Order": row.get("order_id") or "",
                "Assignee": row.get("assignee") or "Unassigned",
            }
            for row in rows
        ],
        use_container_width=True,
        hide_index=True,
    )


def _rate(value) -> str:
    if value is None:
        return "—"
    return f"{round(value * 100, 1)}%"


def customer_overview() -> None:
    st.markdown("### Customer workspace")
    st.caption("Your orders, tickets, and recent chats.")
    body, error = api("GET", "/api/tickets/overview")
    if error:
        st.error(error)
        return
    _metrics(
        [
            ("Total orders", body.get("orders_total")),
            ("Active orders", body.get("orders_active")),
            ("Pending refunds", body.get("refunds_pending")),
            ("Open tickets", body.get("tickets_open")),
        ]
    )
    st.markdown("**Recent conversations**")
    rows = body.get("recent_conversations") or []
    if not rows:
        st.info("No conversations yet. Open Chat Support to ask about an order.")
        return
    for row in rows:
        if st.button(row.get("title") or "Conversation", key=f"open-{row['id']}"):
            st.session_state.open_conversation = row["id"]
            st.session_state.page = "Chat"
            st.rerun()


def customer_tickets() -> None:
    st.markdown("### My support tickets")
    body, error = api("GET", "/api/tickets")
    if error:
        st.error(error)
        return
    rows = body.get("tickets") or []
    _tickets(rows)
    if not rows:
        return
    choice = st.selectbox("Ticket", [row["reference"] for row in rows], key="customer-ticket")
    selected = next(row for row in rows if row["reference"] == choice)
    detail, detail_error = api("GET", f"/api/tickets/{selected['id']}")
    if detail_error:
        st.error(detail_error)
        return
    st.write(f"**{detail.get('reference')}** · {STATUS_LABELS.get(detail.get('status'), detail.get('status'))}")
    order = detail.get("order")
    if order:
        st.caption(f"{order.get('order_id')} · {order.get('item')} · {order.get('status')}")
    st.markdown("**Status updates**")
    updates = detail.get("updates") or []
    if updates:
        for update in updates:
            st.write(update.get("message"))
    else:
        st.caption("No status updates yet.")


def customer_history() -> None:
    st.markdown("### Conversation history")
    body, error = api("GET", "/api/conversations")
    if error:
        st.error(error)
        return
    rows = body.get("conversations") or []
    if not rows:
        st.info("No conversations yet.")
        return
    for row in rows:
        if st.button(row.get("title") or "Conversation", key=f"hist-{row['id']}"):
            st.session_state.open_conversation = row["id"]
            st.session_state.page = "Chat"
            st.rerun()


def profile() -> None:
    import html

    person = st.session_state.customer
    labels = {"customer": "Customer", "support_agent": "Support agent", "admin": "Administrator"}
    name = html.escape(person.get("full_name") or "Account")
    email = html.escape(person.get("email") or "")
    role = html.escape(labels.get(person.get("role"), "Account"))
    st.html(
        f'<div class="profile-card"><h3>Profile</h3><p><strong>{name}</strong></p>'
        f'<p class="profile-mail">{email}</p><p>{role}</p>'
        f'<p class="profile-note">Your role is assigned by an administrator. This screen cannot change it.</p></div>'
    )


def agent_overview() -> None:
    st.markdown("### Support agent workspace")
    st.caption("Tickets assigned to you, and open tickets that nobody has taken.")
    body, error = api("GET", "/api/agent/summary")
    if error:
        st.error(error)
        return
    _metrics(
        [
            ("Assigned", body.get("assigned")),
            ("Open queue", body.get("open")),
            ("In progress", body.get("pending")),
            ("Escalated", body.get("escalated")),
            ("Resolved", body.get("resolved")),
        ]
    )


def _agent_table(view: str, title: str) -> None:
    st.markdown(f"### {title}")
    body, error = api("GET", f"/api/agent/tickets?view={view}")
    if error:
        st.error(error)
        return
    rows = body.get("tickets") or []
    _tickets(rows)
    if not rows:
        return
    choice = st.selectbox("Open a ticket", [row["reference"] for row in rows])
    selected = next(row for row in rows if row["reference"] == choice)
    if st.button("View ticket", key=f"view-{view}"):
        st.session_state.agent_ticket = selected["id"]
        st.session_state.page = "Ticket"
        st.rerun()


def agent_ticket() -> None:
    ticket_id = st.session_state.get("agent_ticket")
    if not ticket_id:
        st.info("Choose a ticket from the list.")
        return
    body, error = api("GET", f"/api/agent/tickets/{ticket_id}")
    if error:
        st.error(error)
        return
    st.markdown(f"### {body.get('reference')} · {body.get('subject')}")
    customer = body.get("customer") or {}
    left, right = st.columns(2)
    with left:
        st.markdown("**Customer**")
        st.write(customer.get("full_name") or "")
        st.caption(customer.get("email") or "")
        order = body.get("order")
        st.markdown("**Order**")
        if order:
            st.write(f"{order.get('order_id')} · {order.get('item')}")
            st.caption(f"{order.get('status')} · {order.get('amount')}")
        else:
            st.caption("No order is linked to this ticket.")
    with right:
        st.markdown("**Conversation**")
        messages = body.get("messages") or []
        if messages:
            for message in messages:
                who = "Customer" if message.get("role") == "user" else "Assistant"
                st.write(f"**{who}:** {message.get('content')}")
        else:
            st.caption("No chat is linked yet.")
    st.markdown("**Agent trace**")
    trace = body.get("trace") or []
    if trace:
        st.dataframe(trace, use_container_width=True, hide_index=True)
    else:
        st.caption("No agent steps are recorded for this ticket.")
    st.markdown("**Status updates**")
    for update in body.get("updates") or []:
        st.caption(update.get("message"))
    st.markdown("**Internal notes**")
    for note in body.get("notes") or []:
        st.write(f"**{note.get('author')}:** {note.get('body')}")
    note = st.text_area("Add an internal note", key=f"note-{ticket_id}")
    status = st.selectbox(
        "Status",
        list(STATUS_LABELS),
        index=list(STATUS_LABELS).index(body.get("status")) if body.get("status") in STATUS_LABELS else 0,
        format_func=lambda value: STATUS_LABELS[value],
    )
    save, update = st.columns(2)
    if save.button("Save note"):
        _, note_error = api("POST", f"/api/agent/tickets/{ticket_id}/notes", {"body": note})
        if note_error:
            st.error(note_error)
        else:
            st.rerun()
    if update.button("Update status"):
        _, status_error = api("PATCH", f"/api/agent/tickets/{ticket_id}", {"status": status})
        if status_error:
            st.error(status_error)
        else:
            st.rerun()


def agent_activity() -> None:
    st.markdown("### AI agent activity")
    st.caption("Steps recorded for tickets you are allowed to see.")
    body, error = api("GET", "/api/agent/activity")
    if error:
        st.error(error)
        return
    rows = body.get("activity") or []
    if not rows:
        st.info("No agent steps for your tickets yet.")
        return
    st.dataframe(rows, use_container_width=True, hide_index=True)


def admin_overview() -> None:
    st.markdown("### Admin workspace")
    st.caption("Counts from accounts, tickets, and recorded agent steps.")
    body, error = api("GET", "/api/admin/overview")
    if error:
        st.error(error)
        return
    _metrics(
        [
            ("Customers", body.get("customers")),
            ("Support agents", body.get("support_agents")),
            ("Tickets", body.get("tickets_total")),
            ("Resolved", body.get("tickets_resolved")),
            ("Pending", body.get("tickets_pending")),
        ]
    )
    _metrics(
        [
            ("Completed workflows", body.get("workflows_completed")),
            ("Completion share", _rate(body.get("completion_rate"))),
            ("Failed steps", body.get("agent_failures")),
            ("Failure share", _rate(body.get("failure_rate"))),
            ("Avg reply (sec)", body.get("average_reply_seconds")),
        ]
    )


def admin_users() -> None:
    st.markdown("### User management")
    body, error = api("GET", "/api/admin/users")
    if error:
        st.error(error)
        return
    rows = body.get("users") or []
    st.dataframe(
        [
            {
                "Name": row["full_name"],
                "Email": row["email"],
                "Role": row["role"],
                "Active": "Yes" if row["is_active"] else "No",
            }
            for row in rows
        ],
        use_container_width=True,
        hide_index=True,
    )
    choice = st.selectbox("Account", [f"{row['full_name']} · {row['email']}" for row in rows])
    selected = rows[[f"{row['full_name']} · {row['email']}" for row in rows].index(choice)]
    role = st.selectbox("Role", ["customer", "support_agent", "admin"], index=["customer", "support_agent", "admin"].index(selected["role"]))
    active = st.checkbox("Active", value=bool(selected["is_active"]))
    if st.button("Save account"):
        _, save_error = api(
            "PATCH",
            f"/api/admin/users/{selected['id']}",
            {"role": role, "is_active": active},
        )
        if save_error:
            st.error(save_error)
        else:
            st.success("Account updated.")
            st.rerun()


def admin_people(path: str, title: str, key_name: str) -> None:
    st.markdown(f"### {title}")
    body, error = api("GET", path)
    if error:
        st.error(error)
        return
    rows = body.get(key_name) or []
    if not rows:
        st.info("None yet.")
        return
    table = []
    for row in rows:
        item = {"Name": row["full_name"], "Email": row["email"], "Active": "Yes" if row["is_active"] else "No"}
        if row.get("orders") is not None:
            item["Orders"] = row["orders"]
        table.append(item)
    st.dataframe(table, use_container_width=True, hide_index=True)


def admin_tickets() -> None:
    st.markdown("### Ticket management")
    body, error = api("GET", "/api/admin/tickets")
    if error:
        st.error(error)
        return
    rows = body.get("tickets") or []
    _tickets(rows)
    agents, agent_error = api("GET", "/api/admin/support-agents")
    if agent_error:
        st.error(agent_error)
        return
    if not rows:
        return
    choice = st.selectbox("Ticket", [row["reference"] for row in rows])
    selected = next(row for row in rows if row["reference"] == choice)
    detail, detail_error = api("GET", f"/api/admin/tickets/{selected['id']}")
    if detail_error:
        st.error(detail_error)
    else:
        st.caption(detail.get("subject") or "")
        order = detail.get("order")
        if order:
            st.write(f"{order.get('order_id')} · {order.get('item')} · {order.get('status')}")
        trace = detail.get("trace") or []
        if trace:
            st.markdown("**Agent trace**")
            st.dataframe(trace, use_container_width=True, hide_index=True)
        else:
            st.caption("No agent steps are recorded for this ticket.")
    staff = agents.get("agents") or []
    labels = ["Unassigned"] + [person["full_name"] for person in staff]
    assignee = st.selectbox("Assign to", labels)
    current = selected.get("status") if selected.get("status") in STATUS_LABELS else "open"
    status = st.selectbox(
        "Status",
        list(STATUS_LABELS),
        index=list(STATUS_LABELS).index(current),
        format_func=lambda value: STATUS_LABELS[value],
        key=f"admin-status-{selected['id']}",
    )
    if st.button("Save ticket"):
        assignee_id = None
        if assignee != "Unassigned":
            assignee_id = next(person["id"] for person in staff if person["full_name"] == assignee)
        _, save_error = api(
            "PATCH",
            f"/api/admin/tickets/{selected['id']}",
            {"status": status, "assignee_id": assignee_id},
        )
        if save_error:
            st.error(save_error)
        else:
            st.success("Ticket updated.")
            st.rerun()


def admin_policies() -> None:
    st.markdown("### Policy documents")
    st.caption("Re-index loads the bundled policies and any uploaded files into the policy index.")
    body, error = api("GET", "/api/admin/policies")
    if error:
        st.error(error)
        return
    rows = body.get("policies") or []
    st.dataframe(rows, use_container_width=True, hide_index=True)
    if st.button("Re-index policies"):
        result, index_error = api("POST", "/api/admin/policies/reindex")
        if index_error:
            st.error(index_error)
        else:
            st.success(f"Indexed {result.get('chunks')} chunks.")
    filename = st.text_input("New file name", placeholder="holiday_policy.md")
    text = st.text_area("Policy text")
    if st.button("Upload policy"):
        _, upload_error = api("POST", "/api/admin/policies", {"filename": filename, "text": text})
        if upload_error:
            st.error(upload_error)
        else:
            st.success("Policy saved. Re-index to include it in search.")
            st.rerun()


def admin_logs() -> None:
    st.markdown("### Execution logs")
    body, error = api("GET", "/api/admin/logs")
    if error:
        st.error(error)
        return
    rows = body.get("logs") or []
    if not rows:
        st.info("No agent steps have been recorded yet.")
        return
    st.dataframe(rows, use_container_width=True, hide_index=True)


def admin_analytics() -> None:
    st.markdown("### Analytics")
    body, error = api("GET", "/api/admin/analytics")
    if error:
        st.error(error)
        return
    counts = body.get("counts") or {}
    admin_overview_numbers = counts
    _metrics(
        [
            ("Tickets", admin_overview_numbers.get("tickets_total")),
            ("Resolved", admin_overview_numbers.get("tickets_resolved")),
            ("Pending", admin_overview_numbers.get("tickets_pending")),
            ("Completion share", _rate(admin_overview_numbers.get("completion_rate"))),
            ("Failure share", _rate(admin_overview_numbers.get("failure_rate"))),
        ]
    )
    st.markdown("**Ticket status**")
    st.dataframe(body.get("ticket_status") or [], use_container_width=True, hide_index=True)
    st.caption("Shares are counts of recorded rows. They are not a model accuracy score.")


def admin_settings() -> None:
    st.markdown("### System settings")
    body, error = api("GET", "/api/admin/settings")
    if error:
        st.error(error)
        return
    st.write(f"Application: {body.get('app_name')}")
    st.write(f"Chat model mode: {body.get('llm_backend')}")
    st.write(f"Embedding mode: {body.get('embedding_backend')}")
    st.write(f"Refund window: {body.get('refund_window_days')} days")
    st.write(f"Workflow store: {body.get('checkpointer_backend')}")
    st.caption("API keys are not shown here.")


def admin_monitoring() -> None:
    st.markdown("### AI agent monitoring")
    summary, error = api("GET", "/api/admin/summary")
    if error:
        st.error(error)
        return
    activity = summary.get("agent_activity") or []
    if activity:
        st.dataframe(activity, use_container_width=True, hide_index=True)
    else:
        st.info("No agent calls have been recorded yet.")
    st.markdown("**Outcomes**")
    outcomes = summary.get("outcomes") or []
    if outcomes:
        st.dataframe(outcomes, use_container_width=True, hide_index=True)
    else:
        st.caption("No completed workflows yet.")


def render(role: str, page: str) -> None:
    if role == "customer" and page == "Overview":
        customer_overview()
    elif role == "customer" and page == "Tickets":
        customer_tickets()
    elif role == "customer" and page == "History":
        customer_history()
    elif role == "customer" and page == "Profile":
        profile()
    elif role == "support_agent" and page == "Overview":
        agent_overview()
    elif role == "support_agent" and page == "Assigned":
        _agent_table("assigned", "Assigned tickets")
    elif role == "support_agent" and page == "Conversations":
        _agent_table("conversations", "Customer conversations")
    elif role == "support_agent" and page == "Escalations":
        _agent_table("escalated", "Escalated issues")
    elif role == "support_agent" and page == "Ticket":
        agent_ticket()
    elif role == "support_agent" and page == "Activity":
        agent_activity()
    elif role == "support_agent" and page == "Profile":
        profile()
    elif role == "admin" and page == "Overview":
        admin_overview()
    elif role == "admin" and page == "Users":
        admin_users()
    elif role == "admin" and page == "Customers":
        admin_people("/api/admin/customers", "Customers", "customers")
    elif role == "admin" and page == "Agents":
        admin_people("/api/admin/support-agents", "Support agents", "agents")
    elif role == "admin" and page == "Tickets":
        admin_tickets()
    elif role == "admin" and page == "Policies":
        admin_policies()
    elif role == "admin" and page == "Monitoring":
        admin_monitoring()
    elif role == "admin" and page == "Logs":
        admin_logs()
    elif role == "admin" and page == "Analytics":
        admin_analytics()
    elif role == "admin" and page == "Settings":
        admin_settings()
    else:
        st.info("This page is not available for your role.")
