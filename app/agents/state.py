"""Shared agent state and small helpers."""

from datetime import datetime, timezone
from typing import Annotated, Any, Literal

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field
from typing_extensions import TypedDict


class SupportState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    customer_id: int
    conversation_id: str
    user_query: str
    intent: str
    order_id: str | None
    next_agent: str
    completed_agents: list[str]
    order_result: dict | None
    policy_result: dict | None
    eligibility_result: dict | None
    pending_action: dict | None
    approval_decision: str | None
    action_result: dict | None
    ticket_result: dict | None
    final_response: str | None
    sources: list
    trace: list
    step_count: int
    error: str | None
    workflow_outcome: str | None


class SupervisorDecision(BaseModel):
    intent: Literal[
        "order_status",
        "delivery_status",
        "list_orders",
        "policy_question",
        "refund",
        "cancellation",
        "create_ticket",
        "clarify",
        "general",
    ]
    order_id: str | None = None
    next_agent: Literal["order", "policy", "refund", "ticket", "respond"]
    rationale: str = Field(default="", max_length=400)


def trace_entry(agent: str, status: str, summary: str) -> dict[str, Any]:
    return {
        "agent": agent,
        "status": status,
        "summary": summary,
        "at": datetime.now(timezone.utc).isoformat(),
    }


def append_trace(state: dict, agent: str, status: str, summary: str) -> list:
    trace = list(state.get("trace") or [])
    trace.append(trace_entry(agent, status, summary))
    return trace


def mark_completed(state: dict, agent: str) -> list[str]:
    completed = list(state.get("completed_agents") or [])
    if agent not in completed:
        completed.append(agent)
    return completed
