"""Response agent. Publishes only text that survives the grounding check."""

from langchain_core.messages import AIMessage

from app.agents.state import append_trace
from app.services.grounding import build_verified_summary, derive_outcome, enforce_grounding


def run_response_agent(state: dict, responder) -> dict:
    used_fallback = False
    try:
        draft = responder.write(state)
    except Exception:
        draft = build_verified_summary(state)
        used_fallback = True
    text = enforce_grounding(draft, state)
    outcome = derive_outcome(state)
    summary = "Wrote a grounded reply."
    if used_fallback:
        summary = "The response model failed, so the verified tool summary was used."
    return {
        "final_response": text,
        "workflow_outcome": outcome,
        "messages": [AIMessage(content=text)],
        "trace": append_trace(state, "response", "success", summary),
    }
