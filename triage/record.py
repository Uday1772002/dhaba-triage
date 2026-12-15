"""Capture only validated model responses. Abort rather than save unsafe raw text."""

import argparse
import asyncio
import json
from pathlib import Path

from .model import MODEL, Ollama, classify, message_key
from .schemas import Interpretation, Ticket


async def capture(source: Path, destination: Path, model: str):
    provider = Ollama(model)
    recordings = {}

    async def record(ticket: Ticket, attempt: int) -> str:
        raw = await provider(ticket, attempt)
        Interpretation.model_validate_json(raw)
        recordings[message_key(ticket)] = [raw]
        return raw

    for item in json.loads(source.read_text(encoding="utf-8"))["tickets"]:
        ticket = Ticket.model_validate(item)
        parsed, status = await classify(ticket, record, 45)
        if parsed is None:
            raise SystemExit(f"Recording failed ({status}). Check the local model.")
        print(parsed.model_dump_json(), status, flush=True)

    with destination.open("x", encoding="utf-8") as stream:
        json.dump(recordings, stream, indent=2, sort_keys=True)
        stream.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tickets", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--model", default=MODEL)
    args = parser.parse_args()
    asyncio.run(capture(args.tickets, args.output, args.model))
