import asyncio
from datetime import datetime, timezone

import httpx
import pytest

from triage.model import classify
from triage.schemas import Ticket

TICKET = Ticket(
    id="demo",
    received_at=datetime.now(timezone.utc),
    subject="Hello",
    body="",
    purchases=[],
    app_opens_since_renewal=0,
)
GOOD = '{"category":"payment","language":"English","confidence":0.9}'


@pytest.mark.parametrize(
    "invalid",
    [
        "Sure, here is my answer",
        '{"category":',
        GOOD.replace("payment", "made_up"),
        GOOD.replace("0.9", "1.1"),
        GOOD.replace("0.9", '"0.9"'),
        GOOD.replace("0.9", "NaN"),
        GOOD.replace("}", ', "refund": 249}'),
    ],
)
def test_invalid_response_is_retried_once(invalid):
    calls = []

    async def provider(ticket, attempt):
        calls.append(attempt)
        return [invalid, GOOD][attempt]

    result, status = asyncio.run(classify(TICKET, provider, 1))
    assert calls == [0, 1]
    assert status == "retry_ok"
    assert result.category == "payment"


def test_total_deadline():
    async def provider(ticket, attempt):
        await asyncio.sleep(1)

    assert asyncio.run(classify(TICKET, provider, 0.01)) == (None, "timeout")


def test_unreachable_provider():
    async def provider(ticket, attempt):
        raise httpx.ConnectError("private details")

    assert asyncio.run(classify(TICKET, provider, 1)) == (None, "unavailable")
