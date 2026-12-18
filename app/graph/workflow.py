"""LangGraph workflow with a persistent human approval interrupt.

The approval node pauses with interrupt(). It continues only when the API
resumes the thread with a structured decision. That decision includes the
authenticated customer id. Text in the customer message is never treated as
approval, even if it says the refund was approved.
"""

from langchain_core.messages import HumanMessage
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.agents.order_agent import run_order_agent
from app.agents.policy_agent import run_policy_agent
from app.agents.refund_agent import run_refund_agent
from app.agents.response_agent import run_response_agent
from app.agents.state import SupportState, append_trace
from app.agents.supervisor import run_supervisor
from app.db.context import get_current_session
from app.services.audit import write_tool_log
from app.services.support import apply_approval_decision
from app.tools.orders import create_support_ticket


def prepare_turn(state: SupportState) -> dict:
    """Clear one-turn fields without deleting checkpointed conversation messages."""
    return {
        "order_result": None,
        "policy_result": None,
        "eligibility_result": None,
        "pending_action": None,
        "approval_decision": None,
        "action_result": None,
        "ticket_result": None,
        "final_response": None,
        "sources": [],
        "trace": [],
        "step_count": 0,
        "completed_agents": [],
        "error": None,
        "workflow_outcome": None,
        "next_agent": None,
    }


def route_from_supervisor(state: SupportState) -> str:
    nxt = state.get("next_agent") or "respond"
    if nxt not in {"order", "policy", "refund", "ticket", "respond"}:
        return "respond"
    return nxt


def route_after_refund(state: SupportState) -> str:
    pending = state.get("pending_action") or {}
    if pending.get("status") == "pending" and pending.get("id"):
        return "approval"
    return "supervisor"


def route_after_approval(state: SupportState) -> str:
    if state.get("approval_decision") == "approved":
        return "execute"
    return "respond"


def build_workflow(supervisor, responder, checkpointer):
    def supervisor_node(state: SupportState) -> dict:
        return run_supervisor(state, supervisor)

    def approval_node(state: SupportState) -> dict:
        pending = state.get("pending_action") or {}
        # interrupt() pauses the graph. On resume it returns the API payload,
        # not anything the language model wrote.
        resume_value = interrupt(
            {
                "pending_action_id": pending.get("id"),
                "action_type": pending.get("action_type"),
                "order_id": pending.get("order_id"),
                "summary": pending.get("summary"),
            }
        )
        decision = "invalid"
        note = "A structured approval event is required."
        if isinstance(resume_value, dict):
            same_customer = resume_value.get("customer_id") == state.get("customer_id")
            same_action = str(resume_value.get("pending_action_id")) == str(pending.get("id"))
            choice = resume_value.get("decision")
            if same_customer and same_action and choice in {"approved", "rejected"}:
                decision = choice
                note = f"Recorded an approval decision of {decision}."
            elif not same_customer:
                note = "The approval event does not match the authenticated customer."
            elif not same_action:
                note = "The approval event does not match the pending action."
            else:
                note = "The approval event is missing a valid decision."
        updates: dict = {
            "approval_decision": decision,
            "trace": append_trace(state, "approval", decision, note),
        }
        if decision == "invalid":
            updates["error"] = note
        if decision == "rejected":
            result = apply_approval_decision(
                get_current_session(),
                action_id=pending["id"],
                customer_id=state["customer_id"],
                decision="rejected",
            )
            updates["action_result"] = result
        return updates

    def execute_node(state: SupportState) -> dict:
        pending = state.get("pending_action") or {}
        session = get_current_session()
        result = apply_approval_decision(
            session,
            action_id=pending["id"],
            customer_id=state["customer_id"],
            decision="approved",
        )
        tool_name = "cancel_order" if pending.get("action_type") == "cancel" else "create_refund_request"
        write_tool_log(
            agent_name="refund",
            tool_name=tool_name,
            status="success" if result.get("ok") and result.get("executed") else "error",
            payload={
                "order_id": pending.get("order_id"),
                "authenticated_customer_id": state.get("customer_id"),
                "idempotency_key": pending.get("idempotency_key"),
            },
            result=result,
            latency_ms=0,
            error_message=None if result.get("ok") else result.get("message"),
            session=session,
        )
        status = "success" if result.get("ok") and result.get("executed") else "error"
        return {
            "action_result": result,
            "trace": append_trace(state, "refund", status, result.get("message") or "The action finished."),
        }

    def ticket_node(state: SupportState) -> dict:
        result = create_support_ticket(
            state["customer_id"],
            state.get("user_query") or "",
            state.get("conversation_id"),
            order_code=state.get("order_id"),
            status="escalated",
            priority="high",
        )
        summary = result.get("message") or "Ticket creation finished."
        return {
            "ticket_result": result,
            "completed_agents": list(set(state.get("completed_agents") or []) | {"ticket"}),
            "trace": append_trace(state, "ticket", "success" if result.get("ok") else "error", summary),
        }

    def response_node(state: SupportState) -> dict:
        return run_response_agent(state, responder)

    graph = StateGraph(SupportState)
    graph.add_node("prepare", prepare_turn)
    graph.add_node("supervisor", supervisor_node)
    graph.add_node("order", run_order_agent)
    graph.add_node("policy", run_policy_agent)
    graph.add_node("refund", run_refund_agent)
    graph.add_node("ticket", ticket_node)
    graph.add_node("approval", approval_node)
    graph.add_node("execute", execute_node)
    graph.add_node("respond", response_node)

    graph.add_edge(START, "prepare")
    graph.add_edge("prepare", "supervisor")
    graph.add_conditional_edges(
        "supervisor",
        route_from_supervisor,
        {
            "order": "order",
            "policy": "policy",
            "refund": "refund",
            "ticket": "ticket",
            "respond": "respond",
        },
    )
    graph.add_edge("order", "supervisor")
    graph.add_edge("policy", "supervisor")
    graph.add_conditional_edges(
        "refund",
        route_after_refund,
        {"approval": "approval", "supervisor": "supervisor"},
    )
    graph.add_edge("ticket", "supervisor")
    graph.add_conditional_edges(
        "approval",
        route_after_approval,
        {"execute": "execute", "respond": "respond"},
    )
    graph.add_edge("execute", "respond")
    graph.add_edge("respond", END)
    return graph.compile(checkpointer=checkpointer)


def new_turn_input(customer_id: int, conversation_id: str, message: str) -> dict:
    return {
        "messages": [HumanMessage(content=message)],
        "customer_id": customer_id,
        "conversation_id": conversation_id,
        "user_query": message,
    }
