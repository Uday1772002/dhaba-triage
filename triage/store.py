import hashlib
import sqlite3
from contextlib import closing
from pathlib import Path

from .schemas import Result, Ticket


class Conflict(Exception):
    """The ticket ID already belongs to a different billing or message snapshot."""


def fingerprint(ticket: Ticket) -> str:
    return hashlib.sha256(ticket.model_dump_json().encode()).hexdigest()


class Store:
    def __init__(self, path: Path):
        self.path = path
        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""
                CREATE TABLE IF NOT EXISTS decisions (
                    ticket_id TEXT PRIMARY KEY,
                    fingerprint TEXT NOT NULL,
                    response TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)

    def get_or_save(
        self, ticket: Ticket, candidate: Result | None = None
    ) -> Result | None:
        digest = fingerprint(ticket)
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            # The first committed response wins, even across workers. No model I/O
            # or external side effect takes place inside this transaction.
            if candidate is not None:
                db.execute(
                    """
                    INSERT INTO decisions (ticket_id, fingerprint, response)
                    VALUES (?, ?, ?) ON CONFLICT(ticket_id) DO NOTHING
                """,
                    (ticket.id, digest, candidate.model_dump_json()),
                )
            row = db.execute(
                "SELECT fingerprint, response FROM decisions WHERE ticket_id = ?",
                (ticket.id,),
            ).fetchone()
        if row is None:
            return None
        if row[0] != digest:
            raise Conflict
        return Result.model_validate_json(row[1])
