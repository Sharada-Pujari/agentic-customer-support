"""Start the API and the Streamlit desk on one public port.

A free web host assigns a single port. The API listens on 8000 inside the
machine. Streamlit listens on the host port and calls that API locally.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path


def _demo_defaults() -> None:
    """Offline settings used when a host assigns PORT and nothing else is set."""
    if not os.environ.get("PORT"):
        return
    os.environ.setdefault("LLM_BACKEND", "scripted")
    os.environ.setdefault("EMBEDDING_BACKEND", "local")
    os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///./data/demo.db")
    os.environ.setdefault("CHECKPOINTER_BACKEND", "sqlite")
    os.environ.setdefault("CHECKPOINT_SQLITE_PATH", "./data/checkpoints.sqlite")
    os.environ.setdefault("CHROMA_PERSIST_DIR", "./data/chroma")
    os.environ.setdefault("INGEST_ON_STARTUP", "true")


def _stop(processes: tuple[subprocess.Popen[bytes], ...]) -> None:
    for process in processes:
        if process.poll() is None:
            process.terminate()


def main() -> None:
    _demo_defaults()
    public_port = os.environ.get("PORT", "8501")
    os.environ["API_BASE_URL"] = "http://127.0.0.1:8000"
    Path("data").mkdir(parents=True, exist_ok=True)

    api_env = os.environ.copy()
    api_env["PORT"] = "8000"
    api = subprocess.Popen([sys.executable, "-m", "app.entrypoint"], env=api_env)
    ui = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            "frontend/streamlit_app.py",
            "--server.port",
            public_port,
            "--server.address",
            "0.0.0.0",
            "--server.headless",
            "true",
            "--server.runOnSave",
            "false",
            "--server.fileWatcherType",
            "none",
            "--server.enableCORS",
            "false",
            "--server.enableXsrfProtection",
            "false",
            "--browser.gatherUsageStats",
            "false",
        ],
        env=os.environ.copy(),
    )
    children = (api, ui)

    def handle_stop(_signum: int, _frame: object) -> None:
        _stop(children)
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, handle_stop)
    signal.signal(signal.SIGINT, handle_stop)
    try:
        while True:
            if api.poll() is not None:
                _stop(children)
                raise SystemExit(api.returncode or 1)
            if ui.poll() is not None:
                _stop(children)
                raise SystemExit(ui.returncode or 1)
            time.sleep(1)
    finally:
        _stop(children)


if __name__ == "__main__":
    main()
