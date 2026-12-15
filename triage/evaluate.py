"""Run a supplied inbox through the HTTP interface with an isolated decision store."""

import argparse
import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from .api import create_app


async def evaluate(source: Path):
    tickets = json.loads(source.read_text(encoding="utf-8"))["tickets"]
    results = {}
    with TemporaryDirectory() as tmp:
        app = create_app(Path(tmp) / "evaluation.sqlite3")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            for ticket in tickets:
                response = await client.post("/triage", json=ticket)
                response.raise_for_status()
                results[ticket["id"]] = response.json()
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tickets", type=Path)
    args = parser.parse_args()
    print(json.dumps(asyncio.run(evaluate(args.tickets)), indent=2, ensure_ascii=False))
