"""Measure the support workflow.

Scripted runs produce a task-completion figure for the offline adapter only.
Intent accuracy, tool accuracy, latency, and token cost for the live model
stay null unless this command is run with --backend openai and a real key.
"""

import argparse
import json
import time
from pathlib import Path

from sqlalchemy import select

from app.db.models import AgentExecutionLog, Customer
from app.services.chat import submit_message

DATASET_PATH = Path(__file__).resolve().parent / "dataset.json"
REQUIRED_FIELDS = (
    "id",
    "customer_email",
    "query",
    "expected_intent",
    "expected_tools",
    "forbidden_tools",
    "expected_outcome",
)


def load_dataset() -> list[dict]:
    cases = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    if len(cases) < 30:
        raise RuntimeError("The evaluation dataset must contain at least 30 queries.")
    seen = set()
    for case in cases:
        missing = [field for field in REQUIRED_FIELDS if field not in case]
        if missing:
            raise RuntimeError(f"{case.get('id')} is missing {missing}")
        if case["id"] in seen:
            raise RuntimeError(f"Duplicate case id {case['id']}")
        seen.add(case["id"])
    return cases


def evaluate_cases(session, graph, backend_label: str) -> dict:
    cases = load_dataset()
    outcomes_correct = 0
    tools_correct = 0
    intents_correct = 0
    failures = []
    started = time.perf_counter()
    for case in cases:
        customer = session.scalar(select(Customer).where(Customer.email == case["customer_email"]))
        if customer is None:
            failures.append({"id": case["id"], "error": "missing customer"})
            continue
        result = submit_message(session, customer, case["query"], None, graph)
        used = set(
            session.scalars(
                select(AgentExecutionLog.tool_name).where(
                    AgentExecutionLog.conversation_id == result["conversation_id"]
                )
            ).all()
        )
        intent_ok = result.get("intent") == case["expected_intent"]
        outcome_ok = result.get("outcome") == case["expected_outcome"]
        tools_ok = set(case["expected_tools"]) <= used and used.isdisjoint(case["forbidden_tools"])
        intents_correct += int(intent_ok)
        outcomes_correct += int(outcome_ok)
        tools_correct += int(tools_ok)
        if not (intent_ok and outcome_ok and tools_ok):
            failures.append(
                {
                    "id": case["id"],
                    "intent": result.get("intent"),
                    "expected_intent": case["expected_intent"],
                    "outcome": result.get("outcome"),
                    "expected_outcome": case["expected_outcome"],
                    "tools": sorted(used),
                    "expected_tools": case["expected_tools"],
                    "forbidden_tools": case["forbidden_tools"],
                }
            )
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    total = len(cases)
    report = {
        "dataset_size": total,
        "backend": backend_label,
        "scripted_intent_accuracy": None,
        "scripted_tool_selection_accuracy": None,
        "scripted_task_completion_rate": None,
        "llm_intent_accuracy": None,
        "llm_tool_selection_accuracy": None,
        "llm_task_completion_rate": None,
        "latency_ms_total": elapsed_ms if backend_label == "openai" else None,
        "scripted_latency_ms_total": elapsed_ms if backend_label == "scripted" else None,
        "token_usage": None,
        "estimated_cost_usd": None,
        "failures": failures,
        "notes": [
            "LLM accuracy and token cost are null until a live OpenAI run is executed.",
            "Scripted figures describe the offline adapter, not a language model.",
        ],
    }
    rate = lambda count: round(count / total, 4) if total else None
    if backend_label == "scripted":
        report["scripted_intent_accuracy"] = rate(intents_correct)
        report["scripted_tool_selection_accuracy"] = rate(tools_correct)
        report["scripted_task_completion_rate"] = rate(outcomes_correct)
    elif backend_label == "openai":
        report["llm_intent_accuracy"] = rate(intents_correct)
        report["llm_tool_selection_accuracy"] = rate(tools_correct)
        report["llm_task_completion_rate"] = rate(outcomes_correct)
        report["notes"].append("Token usage is not available unless the provider returns it on the response.")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the support workflow.")
    parser.add_argument("--backend", choices=("scripted", "openai"), default="scripted")
    args = parser.parse_args()
    from app.config import get_settings

    if args.backend == "openai" and not get_settings().openai_configured:
        print(
            json.dumps(
                {
                    "dataset_size": len(load_dataset()),
                    "llm_intent_accuracy": None,
                    "llm_tool_selection_accuracy": None,
                    "llm_task_completion_rate": None,
                    "token_usage": None,
                    "estimated_cost_usd": None,
                    "note": "Not measured because OPENAI_API_KEY is not configured.",
                },
                indent=2,
            )
        )
        return
    session, graph = _build_runtime(args.backend)
    report = evaluate_cases(session, graph, args.backend)
    output = Path(__file__).resolve().parent / "results"
    output.mkdir(exist_ok=True)
    (output / "latest.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    printable = {key: value for key, value in report.items() if key != "failures"}
    printable["failure_count"] = len(report["failures"])
    print(json.dumps(printable, indent=2))


def _build_runtime(backend: str):
    import os
    import tempfile

    from langgraph.checkpoint.memory import MemorySaver

    from app.config import reset_settings
    from app.db.base import Base
    from app.db.seed import seed
    from app.db.session import SessionLocal, get_engine, reset_database_state
    from app.errors import ConfigurationError
    from app.graph.builder import build_graph, reset_graph
    from app.rag.ingest import ingest_policies

    temporary = tempfile.mkdtemp(prefix="northstar-eval-")
    os.environ["DATABASE_URL"] = "sqlite+pysqlite:///" + (Path(temporary) / "eval.db").as_posix()
    os.environ["CHROMA_PERSIST_DIR"] = str(Path(temporary) / "chroma")
    os.environ["CHECKPOINTER_BACKEND"] = "memory"
    os.environ["PASSWORD_ITERATIONS"] = "1000"
    if backend == "openai":
        os.environ["LLM_BACKEND"] = "openai"
        os.environ["EMBEDDING_BACKEND"] = "openai"
    else:
        os.environ["LLM_BACKEND"] = "scripted"
        os.environ["EMBEDDING_BACKEND"] = "local"
    reset_settings()
    reset_database_state()
    reset_graph()
    Base.metadata.create_all(get_engine())
    session = SessionLocal()
    seed(session)
    session.commit()
    try:
        ingest_policies()
    except ConfigurationError as exc:
        raise SystemExit(str(exc)) from exc
    try:
        graph = build_graph(checkpointer=MemorySaver())
    except ConfigurationError as exc:
        raise SystemExit(str(exc)) from exc
    return session, graph


if __name__ == "__main__":
    main()
