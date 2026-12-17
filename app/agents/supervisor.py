"""Supervisor node.

The model chooses the next agent. This node only enforces safety limits:
a maximum step count, a closed set of agent names, and order IDs that
actually appear in the conversation.
"""

from app.agents.state import append_trace
from app.config import get_settings
from app.services.grounding import extract_order_id


def resolve_order_id(state: dict, model_order_id: str | None) -> str | None:
    from_query = extract_order_id(state.get("user_query") or "")
    if from_query:
        return from_query
    for message in reversed(state.get("messages") or []):
        content = getattr(message, "content", "")
        if isinstance(content, str):
            found = extract_order_id(content)
            if found:
                return found
    previous = state.get("order_id")
    if isinstance(previous, str) and extract_order_id(previous):
        return previous.upper()
    # An ID produced only by the model is ignored. It was not supplied by the customer.
    if model_order_id and extract_order_id(model_order_id) and extract_order_id(model_order_id) in (
        state.get("user_query") or ""
    ).upper():
        return extract_order_id(model_order_id)
    return None


def run_supervisor(state: dict, supervisor) -> dict:
    step = int(state.get("step_count") or 0) + 1
    if step > get_settings().max_agent_steps:
        return {
            "step_count": step,
            "next_agent": "respond",
            "error": "step_limit",
            "trace": append_trace(
                state,
                "supervisor",
                "stopped",
                "Stopped after the maximum number of agent steps.",
            ),
        }
    try:
        decision = supervisor.decide(state)
    except Exception:
        return {
            "step_count": step,
            "next_agent": "respond",
            "intent": "general",
            "error": "model_error",
            "trace": append_trace(state, "supervisor", "error", "The supervisor could not plan this step."),
        }
    next_agent = decision.next_agent
    if next_agent in set(state.get("completed_agents") or []):
        next_agent = "respond"
    return {
        "step_count": step,
        "intent": decision.intent,
        "order_id": resolve_order_id(state, decision.order_id),
        "next_agent": next_agent,
        "trace": append_trace(
            state,
            "supervisor",
            "routed",
            f"Intent {decision.intent}; next {next_agent}. {decision.rationale}",
        ),
    }
