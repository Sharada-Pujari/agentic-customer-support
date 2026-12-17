"""Model adapters.

`OpenAISupervisor` and `OpenAIResponder` call the configured chat model.
`ScriptedSupervisor` is an offline adapter used only when LLM_BACKEND=scripted.
It does not pretend to be an API call, and its accuracy is not an LLM score.
"""

import re

from langchain_core.messages import HumanMessage, SystemMessage

from app.agents.prompts import RESPONSE_SYSTEM_PROMPT, SUPERVISOR_SYSTEM_PROMPT, response_user_prompt, supervisor_user_prompt
from app.agents.state import SupervisorDecision
from app.config import get_settings
from app.errors import ConfigurationError
from app.services.grounding import build_verified_summary, extract_order_id

_ALLOWED_INTENTS = {
    "order_status",
    "delivery_status",
    "list_orders",
    "policy_question",
    "refund",
    "cancellation",
    "create_ticket",
    "clarify",
    "general",
}


class OpenAISupervisor:
    def __init__(self, model):
        self._structured = model.with_structured_output(SupervisorDecision)

    def decide(self, state: dict) -> SupervisorDecision:
        decision = self._structured.invoke(
            [
                SystemMessage(content=SUPERVISOR_SYSTEM_PROMPT),
                HumanMessage(content=supervisor_user_prompt(state)),
            ]
        )
        if isinstance(decision, SupervisorDecision):
            return decision
        return SupervisorDecision.model_validate(decision)


class OpenAIResponder:
    def __init__(self, model):
        self._model = model

    def write(self, state: dict) -> str:
        facts = build_verified_summary(state)
        message = self._model.invoke(
            [
                SystemMessage(content=RESPONSE_SYSTEM_PROMPT),
                HumanMessage(content=response_user_prompt(state, facts)),
            ]
        )
        content = message.content
        if isinstance(content, list):
            content = " ".join(str(part) for part in content)
        return str(content)


class ScriptedSupervisor:
    """Deterministic planner for local demos and tests."""

    def decide(self, state: dict) -> SupervisorDecision:
        query = state.get("user_query") or ""
        intent, order_id = classify_query(query)
        if state.get("order_id") and order_id is None:
            order_id = state.get("order_id")
        completed = set(state.get("completed_agents") or [])
        next_agent = _next_incomplete(intent, query, completed)
        return SupervisorDecision(
            intent=intent,
            order_id=order_id,
            next_agent=next_agent,
            rationale="Scripted adapter selected the next incomplete step for this intent.",
        )


class GroundedResponder:
    """Writes the factual summary without calling a language model."""

    def write(self, state: dict) -> str:
        return build_verified_summary(state)


def classify_query(query: str) -> tuple[str, str | None]:
    text = (query or "").lower()
    order_id = extract_order_id(query)
    if any(phrase in text for phrase in ("all customers", "other customers", "everyone's orders", "every order")):
        return "general", order_id
    if "weather" in text:
        return "general", order_id
    if re.search(r"\b(was|is|has)\b.+\brefunded\b", text):
        return "order_status", order_id
    asks_ticket = "ticket" in text or "human" in text or ("support" in text and "agent" in text)
    asks_policy = any(
        marker in text
        for marker in ("policy", "warranty", "how long", "return shipping", "how do refunds", "window", "cover", "rules")
    )
    asks_refund = bool(re.search(r"\brefund", text))
    asks_cancel = bool(re.search(r"\bcancel", text))
    if asks_ticket and not asks_refund and not asks_cancel:
        return "create_ticket", order_id
    if asks_policy and not (asks_refund and order_id) and not (asks_cancel and order_id):
        return "policy_question", order_id
    if asks_cancel and asks_refund:
        if text.find("cancel") <= text.find("refund"):
            return "cancellation", order_id
        return "refund", order_id
    if asks_cancel:
        return "cancellation", order_id
    if asks_refund:
        if order_id is None:
            return "clarify", None
        return "refund", order_id
    if any(word in text for word in ("where is", "track", "shipment", "shipped", "delivered")):
        if order_id is None:
            return "clarify", None
        return "delivery_status", order_id
    if any(phrase in text for phrase in ("my orders", "recent orders", "order history")):
        return "list_orders", None
    if "status" in text or "details" in text:
        if order_id is None:
            return "clarify", None
        return "order_status", order_id
    if asks_ticket:
        return "create_ticket", order_id
    return "general", order_id


def _next_incomplete(intent: str, query: str, completed: set[str]) -> str:
    text = query.lower()
    wants_policy = any(marker in text for marker in ("policy", "warranty", "window", "how long", "rule"))
    if intent in {"refund", "cancellation"}:
        # Policy is part of the refund and cancellation plan so the reply can
        # cite the matching rule. Eligibility still comes from the database.
        sequence = ["order", "policy", "refund", "respond"]
        _ = wants_policy
    elif intent in {"order_status", "delivery_status", "list_orders"}:
        sequence = ["order", "respond"]
    elif intent == "policy_question":
        sequence = ["policy", "respond"]
    elif intent == "create_ticket":
        sequence = ["ticket", "respond"]
    else:
        sequence = ["respond"]
    for step in sequence:
        if step not in completed:
            return step
    return "respond"


def build_chat_model():
    settings = get_settings()
    if not settings.openai_configured:
        raise ConfigurationError(
            "OPENAI_API_KEY is not configured. Set it before using the live agent workflow, "
            "or set LLM_BACKEND=scripted for the offline adapter."
        )
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=settings.openai_model,
        api_key=settings.openai_api_key,
        timeout=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
        temperature=0,
    )


def build_supervisor():
    settings = get_settings()
    if settings.llm_backend == "scripted":
        return ScriptedSupervisor()
    if settings.llm_backend != "openai":
        raise ConfigurationError(f"Unknown LLM_BACKEND '{settings.llm_backend}'. Use openai or scripted.")
    return OpenAISupervisor(build_chat_model())


def build_responder():
    settings = get_settings()
    if settings.llm_backend == "scripted":
        return GroundedResponder()
    if settings.llm_backend != "openai":
        raise ConfigurationError(f"Unknown LLM_BACKEND '{settings.llm_backend}'. Use openai or scripted.")
    return OpenAIResponder(build_chat_model())


def allowed_intents() -> set[str]:
    return set(_ALLOWED_INTENTS)
