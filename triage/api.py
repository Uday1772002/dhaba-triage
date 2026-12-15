import asyncio
import json
import logging
import os
import sqlite3
import time
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .model import MODEL, Ollama, Provider, Replay, classify
from .policy import decide
from .schemas import Result, Ticket
from .store import Conflict, Store

log = logging.getLogger("uvicorn.error")


def create_app(
    database: Path | None = None,
    provider: Provider | None = None,
    *,
    budget: float = 30,
    capacity: int = 4,
) -> FastAPI:
    if provider is None:
        mode = os.getenv("TRIAGE_MODE", "replay")
        if mode == "replay":
            provider = Replay()
        elif mode == "live":
            provider = Ollama(os.getenv("OLLAMA_MODEL", MODEL))
        else:
            raise ValueError("TRIAGE_MODE must be live or replay")
    store = Store(database or Path(os.getenv("TRIAGE_DB", "triage.sqlite3")))
    slots = asyncio.Semaphore(capacity)
    app = FastAPI(title="Dhaba triage")

    @app.exception_handler(RequestValidationError)
    async def invalid_ticket(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422, content={"detail": "Invalid ticket snapshot"}
        )

    @app.post("/triage")
    async def triage(ticket: Ticket, response: Response) -> Result:
        started = time.monotonic()
        request_id = uuid4().hex
        response.headers["X-Request-ID"] = request_id
        outcome = "cached"
        try:
            result = await asyncio.to_thread(store.get_or_save, ticket)
            if result is None:
                if slots.locked():
                    model, outcome = None, "overloaded"
                else:
                    async with slots:
                        model, outcome = await classify(ticket, provider, budget)
                result = await asyncio.to_thread(
                    store.get_or_save, ticket, decide(ticket, model)
                )
        except Conflict:
            raise HTTPException(
                409, "Ticket ID already used for different input"
            ) from None
        except sqlite3.Error:
            raise HTTPException(
                503, "Decision store unavailable. Retry later."
            ) from None

        log.info(
            json.dumps(
                {
                    "event": "triage",
                    "request_id": request_id,
                    "outcome": outcome,
                    "elapsed_ms": round((time.monotonic() - started) * 1000),
                    "human": result.needs_human,
                    "refund": result.refund.decision,
                }
            )
        )
        return result

    return app
