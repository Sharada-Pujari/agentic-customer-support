"""Create the schema and load demo data."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.config import get_settings
from app.db.seed import seed
from app.db.session import SessionLocal, get_engine


def wait_for_database(attempts: int = 30) -> None:
    import time

    last_error: Exception | None = None
    for _ in range(attempts):
        try:
            with get_engine().connect() as connection:
                connection.execute(text("SELECT 1"))
            return
        except Exception as exc:  # database may still be starting
            last_error = exc
            time.sleep(1)
    raise RuntimeError(f"Database is not available: {last_error}")


def upgrade_database() -> None:
    config_path = Path(__file__).resolve().parents[2] / "alembic.ini"
    alembic_config = Config(str(config_path))
    alembic_config.set_main_option("sqlalchemy.url", get_settings().database_url)
    command.upgrade(alembic_config, "head")


def seed_if_empty() -> None:
    session = SessionLocal()
    try:
        seed(session)
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
