from sqlalchemy import inspect

from app.config import get_settings, reset_settings
from app.db.init_db import upgrade_database
from app.db.session import get_engine, reset_database_state


def test_migration_creates_the_support_tables(tmp_path, monkeypatch):
    database = tmp_path / "migrated.db"
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///" + database.resolve().as_posix())
    reset_settings()
    reset_database_state()
    assert get_settings().database_url.startswith("sqlite")
    upgrade_database()
    names = set(inspect(get_engine()).get_table_names())
    expected = {
        "customers",
        "orders",
        "refunds",
        "support_tickets",
        "conversations",
        "messages",
        "pending_actions",
        "agent_execution_logs",
        "workflow_events",
        "auth_sessions",
        "ticket_notes",
        "ticket_status_events",
    }
    assert expected <= names
    refund_columns = {column["name"] for column in inspect(get_engine()).get_columns("refunds")}
    assert "idempotency_key" in refund_columns
    customer_columns = {column["name"] for column in inspect(get_engine()).get_columns("customers")}
    assert {"role", "is_active"} <= customer_columns
    reset_database_state()
    reset_settings()
