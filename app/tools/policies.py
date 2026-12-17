"""Wrap policy retrieval as a logged backend tool."""

from app.rag.retriever import retrieve_policy as retrieve_policy_documents
from app.tools.runtime import invoke_tool


def retrieve_policy(query: str) -> dict:
    return invoke_tool(
        "retrieve_policy",
        "policy",
        lambda: retrieve_policy_documents(query),
        {"query": query[:500]},
    )
