"""Construct the compiled support graph."""

from app.graph.checkpointer import build_checkpointer
from app.graph.workflow import build_workflow
from app.llm.client import build_responder, build_supervisor

_graph = None


def build_graph(supervisor=None, responder=None, checkpointer=None):
    return build_workflow(
        supervisor or build_supervisor(),
        responder or build_responder(),
        checkpointer or build_checkpointer(),
    )


def get_graph():
    global _graph
    if _graph is None:
        _graph = build_graph()
    return _graph


def reset_graph() -> None:
    global _graph
    _graph = None
    from app.graph.checkpointer import reset_checkpointer

    reset_checkpointer()
