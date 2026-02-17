"""Shared database configuration for agent persistence."""

from pathlib import Path

from agno.db.sqlite import SqliteDb

DB_PATH = Path("results") / "agent_memory.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

# Single SQLite database for session history + memories.
AGENT_DB = SqliteDb(db_file=str(DB_PATH))
