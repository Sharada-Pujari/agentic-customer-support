"""Policy agent. Returns retrieved passages and refuses to fill gaps."""

from app.agents.state import append_trace, mark_completed
from app.errors import ConfigurationError
from app.tools.policies import retrieve_policy


def run_policy_agent(state: dict) -> dict:
    try:
        result = retrieve_policy(state.get("user_query") or "")
    except ConfigurationError as exc:
        result = {
            "ok": False,
            "verified": False,
            "error": "not_configured",
            "chunks": [],
            "message": str(exc),
        }
    summary = result.get("message") or "Policy retrieval finished."
    status = "success" if result.get("verified") else "ungrounded"
    return {
        "policy_result": result,
        "sources": result.get("chunks") or [],
        "completed_agents": mark_completed(state, "policy"),
        "trace": append_trace(state, "policy", status, summary),
    }
