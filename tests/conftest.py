"""Isolated SQLite database, local embeddings, and the scripted model adapter."""

import os
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
os.environ["APP_SECRET"] = "test-secret"
os.environ["LLM_BACKEND"] = "scripted"
os.environ["EMBEDDING_BACKEND"] = "local"
os.environ["CHECKPOINTER_BACKEND"] = "memory"
os.environ["INGEST_ON_STARTUP"] = "false"
os.environ["PASSWORD_ITERATIONS"] = "1000"
os.environ["MAX_AGENT_STEPS"] = "8"
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["EXPOSE_DEMO_PASSWORD"] = "true"
os.environ.pop("OPENAI_API_KEY", None)


@pytest.fixture()
def db(tmp_path, monkeypatch):
    database = tmp_path / "support.db"
    chroma = tmp_path / "chroma"
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///" + database.resolve().as_posix())
    monkeypatch.setenv("CHROMA_PERSIST_DIR", str(chroma))
    monkeypatch.setenv("LLM_BACKEND", "scripted")
    monkeypatch.setenv("EMBEDDING_BACKEND", "local")
    monkeypatch.setenv("CHECKPOINTER_BACKEND", "memory")
    monkeypatch.setenv("PASSWORD_ITERATIONS", "1000")
    monkeypatch.setenv("MAX_AGENT_STEPS", "8")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    from app.config import reset_settings
    from app.db.base import Base
    from app.db.seed import seed
    from app.db.session import SessionLocal, get_engine, reset_database_state
    from app.graph.builder import reset_graph
    from app.rag.ingest import ingest_policies

    reset_settings()
    reset_database_state()
    reset_graph()
    Base.metadata.create_all(get_engine())
    session = SessionLocal()
    seed(session)
    session.commit()
    ingest_policies()
    yield session
    session.close()
    reset_database_state()
    reset_graph()
    reset_settings()


@pytest.fixture()
def graph(db):
    from langgraph.checkpoint.memory import MemorySaver

    from app.graph.builder import build_graph

    return build_graph(checkpointer=MemorySaver())


@pytest.fixture()
def client(db):
    from fastapi.testclient import TestClient

    from app.api.deps import get_db
    from app.main import app

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def customer(session, email: str):
    from sqlalchemy import select

    from app.db.models import Customer

    return session.scalar(select(Customer).where(Customer.email == email))


def login(client, email="maya.chen@northstar-goods.example", password="DemoPass!123") -> str:
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["token"]


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
