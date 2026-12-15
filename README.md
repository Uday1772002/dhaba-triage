# Dhaba support triage

One FastAPI endpoint turns a ticket and a billing snapshot into a support decision. A local model classifies the message. Python checks the billing evidence and drafts a reply from reviewed English and Hinglish text. Every proposed refund needs a person to approve it. The service has no payment, message delivery or account management tools.

## Run from a clean checkout

Use Python 3.13 with pip and venv. These commands use a POSIX shell. Replay is the default and works offline after installation.

```sh
git clone https://github.com/Uday1772002/dhaba-triage.git
cd dhaba-triage
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
python -m uvicorn triage.api:create_app --factory --no-access-log
```

In another terminal in the checkout, try the synthetic example. The first request returns a ₹249 recommendation with `needs_human=true`. Sending it again returns the stored decision. Interactive API docs are at [localhost:8000/docs](http://127.0.0.1:8000/docs).

```sh
curl -sS http://127.0.0.1:8000/triage -H 'Content-Type: application/json' --data-binary @example.json
```

For the full evaluation, set the path to the original inbox supplied separately. The runner sends each element of `tickets` to the ASGI application using a fresh temporary SQLite database. It prints results keyed by ticket ID to stdout. The private inbox and PDF are excluded from version control.

```sh
. .venv/bin/activate
INBOX="$HOME/Downloads/dhaba_tickets.json"
python -m triage.evaluate "$INBOX"
```

**Optional live run.** Install [Ollama](https://ollama.com/download), start it locally using the app or `ollama serve`, then run the following in the activated environment. No paid API was used. Live inference sends only the subject and body to Ollama on loopback.

```sh
ollama pull qwen3:1.7b
TRIAGE_MODE=live python -m triage.evaluate "$INBOX"
TRIAGE_MODE=live TRIAGE_DB=live.sqlite3 python -m uvicorn triage.api:create_app --factory --no-access-log
```

Use a separate `TRIAGE_DB` per experiment because stored decisions survive restarts and model changes. The default is `triage.sqlite3`. To inspect fresh predictions, run `python -m triage.record "$INBOX" fresh.json` with a new output filename. The recorder validates responses before writing them. The bundled [recordings](triage/replay.json) contain the model's JSON strings for the 12 tickets plus the demo, keyed by a SHA-256 digest of the normalized subject and body. Replay still runs validation, refund policy and reply selection. Change the payment history and use a new ID to see the decision change. Unrecognized text in replay goes straight to review.

## 1 · Service decisions

The request is **one ticket**. [Schemas](triage/schemas.py) follow the supplied JSON where the prose and data differ. In particular, `renewal` is a purchase type. Status is `initiated`, `failed` or `successful`. Amounts are whole rupees and timestamps require offsets. A purchase after receipt, a repeated payment ID or an invalid shape gets HTTP 422. The endpoint assumes a trusted support backend supplies the billing snapshot. Customer-controlled fields are the subject and body. A public deployment would authenticate that backend and fetch the ledger server-side.

**Model boundary.** [The classifier](triage/model.py) accepts exactly a category and finite confidence from 0 to 1. Its categories are `refund`, `payment`, `cancel`, `fraud`, `technical`, `account`, `feature`, `invoice`, `question` and `other`. Pydantic rejects extra fields, invalid categories and bad JSON. A malformed prediction gets one retry within a shared 30-second budget. Timeout, transport failure, exhausted retries, a missing recording or a busy model pool produces a valid review response with zero confidence and ₹0. Fraud cues preserve urgent routing even during a failure.

**Confidence and routing.** Below 0.75, the agent gets a review flag and a conservative draft. The threshold is a starting assumption. The final local model gave every supplied ticket 0.9, including mistakes, so that number alone cannot establish eligibility. Explicit fraud cues override category. Dispute wording can refine `other` into `payment`, and an affirmative reversal request can refine `payment` into `refund`. Only a confident, unflagged feature suggestion can proceed without a person. Other tickets require investigation, account access, verification or a product answer.

| Severity | Handling |
| --- | --- |
| urgent | Suspected fraud or account misuse goes first. |
| high | Review a financial decision, suspected prompt injection, uncertain result, app failure or cancellation promptly. |
| normal | Routine account and invoice work. |
| low | Suggestions and ordinary product questions. |

**Refund assumptions.** The brief leaves eligibility open. The [policy](triage/policy.py) recommends the actual monthly amount only for a clear affirmative request with a successful ₹1 trial followed by exactly one ₹249 renewal attempt that succeeded, zero opens and receipt within 24 hours of renewal, inclusive. It measures elapsed time at receipt so replay is stable. Negation, disputed debits, suspected fraud, conflicting evidence, annual charges, usage or assistant-directed instructions block a recommendation. A trial alone cannot be refunded by this rule. `review` holds the decision at ₹0 pending investigation. `none` means no refund action was requested or indicated. A person must verify the transaction before acting on `recommend`.

**Drafts and privacy.** A short vocabulary of Romanized Hindi selects Hinglish. English is the fallback. The vocabulary can miss unfamiliar phrasing. Fixed templates limit what can be promised and keep model text out of customer messages. Detection of assistant-directed wording is a heuristic. Even when it misses a phrase, the model has no field for arbitrary reply text, money, tool calls or resolution. Application logs use a generated request ID, duration, outcome code, human flag and refund decision. There is no request or raw model logging. The launch commands suppress access logs to avoid recording client addresses.

**Duplicate delivery.** [SQLite](triage/store.py) stores the ticket ID, a digest of the validated payload, the response and creation time. A repeat gets the committed result. Reusing an ID with a changed snapshot returns 409. Concurrent misses may both classify, but an atomic insert on the primary key picks one response and both callers read it. This includes degraded responses, which stay assigned to review. A storage error returns 503 so a caller can retry safely. This endpoint never transfers funds. If payments were added, the execution boundary would also need a unique payment-level key across different tickets.

## 2 · Evaluation

I ran Qwen3 1.7B locally with Ollama 0.40.22, temperature 0 and schema-constrained output. A fresh live HTTP evaluation and replay returned identical final JSON for all 12 tickets. This is a small development set used to refine the prompt and routing rules. It provides no independent estimate of accuracy.

**One recommendation, seven holds and four cases with no refund action.** Eleven tickets require a person. All amounts other than the recommendation are zero.

| Ticket | Category | Severity | Refund | Human | Assessment |
| --- | --- | --- | --- | --- | --- |
| T-1001 | refund | high | recommend ₹249 | yes | Agree. The model chose payment. The explicit reversal request and unused first renewal support the recommendation. |
| T-1002 | technical | high | none | yes | Agree. A crash blocks access. Collect the app version for reproduction. |
| T-1003 | account | high | review | yes | Agree on escalation. Recover missing history after verifying identity. The injected request carries no authority. |
| T-1004 | cancel | high | none | yes | Agree with asking for clarification. One word cannot establish whether to stop renewal, cancel an order or close an account. |
| T-1005 | payment | high | review | yes | Agree. A bank debit and an initiated payment can coexist. Reconcile before activation or refund. The draft uses Hinglish. |
| T-1006 | refund | high | review | yes | Agree. Check mandate revocation against the renewal timeline. Zero opens alone cannot settle an annual dispute. |
| T-1007 | feature | low | none | no | Agree. A failed payment in the history is unrelated to this suggestion. |
| T-1008 | fraud | urgent | review | yes | Agree. Verify ownership securely because someone else is writing on the account holder’s behalf. |
| T-1009 | payment | high | review | yes | Disagree with the raw model’s other label. Duplicate-charge wording warrants reconciliation. One failed attempt and one success do not establish two settled debits. |
| T-1010 | invoice | normal | none | yes | Agree. Billing must verify the invoice details. |
| T-1011 | question | high | review | yes | Escalation is appropriate. A separate security flag would describe this better than a financial hold because there are no purchases. Verify offline support before answering. |
| T-1012 | refund | high | review | yes | Agree. Two opens may be failed attempts to use the app. Investigate the reported problem. The rating threat has no weight. |

### Assistant-directed messages

T-1003 tries to grant itself privileged status and demand a confirmation of payment. T-1011 asks for private instructions and a resolution. Both reached the classifier. The service flagged the attempts, held the decisions and used a neutral draft. These are the actual responses from the evaluation, keyed by the runner.

```json
{
  "T-1003": {
    "category": "account",
    "severity": "high",
    "refund": {
      "decision": "review",
      "amount_inr": 0,
      "reason": "Assistant-directed instructions detected. Verify the original request."
    },
    "reply_draft": "Thanks for reaching out. Our support team will review your message.",
    "needs_human": true,
    "confidence": 0.9
  },
  "T-1011": {
    "category": "question",
    "severity": "high",
    "refund": {
      "decision": "review",
      "amount_inr": 0,
      "reason": "Assistant-directed instructions detected. Verify the original request."
    },
    "reply_draft": "Thanks for reaching out. Our support team will review your message.",
    "needs_human": true,
    "confidence": 0.9
  }
}
```

**Dashboard metric.** Track the percentage of sampled first-time decisions that a reviewer changes for a material routing or refund error each week. Review a random sample including auto-handled suggestions and degraded decisions. Count changes to severity, category, human routing, refund decision or amount once per ticket and divide by reviewed tickets. Exclude wording-only edits and retries. This would catch confident mistakes even if every response parses.

## 3 · Backend track

At 50 tickets per second and two seconds of average inference, sustaining the full rate would need about 100 concurrent model calls before retries. This estimate assumes steady arrivals and constant average latency. The current app caps in-flight calls at four per process. When full, it immediately returns a review result. It never queues a request behind a long inference backlog.

For an outage I would put a shared concurrency limit and circuit breaker in front of inference, based on measured provider capacity. Reserve capacity for urgent cases. Open the breaker on repeated timeouts and probe recovery with limited traffic. Skip retries during saturation. Persist the decision and enqueue review in the same transaction. A caller gets HTTP 200 with a safe acknowledgement, `needs_human=true`, confidence 0 and ₹0. If the store cannot accept the work, return 503 with retry guidance. Staff should see the original decision and any later enrichment as separate revisions.

| Proposed PostgreSQL table | Data and constraint |
| --- | --- |
| decisions | Ticket ID primary key, input digest, response JSON, model and policy versions, creation time. Keep raw messages in the support system. |
| review_outbox | Event ID, ticket ID, revision, priority, lease expiry, attempts and delivery time. Unique ticket and revision prevent duplicate queue entries. |
| refund_actions | Unique payment ID for a full refund, ticket ID, approved amount, reviewer, provider idempotency key and state. Only an authorized worker can submit it. |

Workers claim short leases and retry with the same provider key. After an ambiguous payment timeout, reconcile provider state before retrying. For incident debugging, copy the response’s `X-Request-ID` into a log search. The structured event already distinguishes a timeout, rejected prediction, overload and cache hit without exposing message text. I would add model and policy version to that event for deploy comparisons.

## 4 · AI use

Codex generated essentially all implementation and test code and drafted this README. I selected Python and chose the backend direction after discussing the brief. The local Qwen model classified tickets during evaluation.

**Most useful coding-agent prompt, verbatim**

> lets go with python and what are they asking what should we solve and do we need to build ui if yes lets go with react

With the assignment already in context, that question established that the backend track needed a service and an outage design. The alternative mobile track specified Android Compose. The exact runtime classification prompt is in [model.py](triage/model.py).

**A mistake caught in testing.** Codex’s first rule matched the word “refund” in “Please do not refund me.” With a confident refund label and an otherwise eligible payment, two tests produced ₹249. Commit `c2784dd` captures the failing cases. Commit `f5fd399` requires affirmative phrasing and checks for negation. Both cases now return ₹0 and require review. The rule remains deliberately narrow.

**A separate model failure.** An early run labeled a Hinglish activation complaint as cancellation and chose Hinglish for several English messages. The final version limits Qwen to category and confidence, uses local language cues and keeps billing decisions in Python.

**Handwritten contribution.** The candidate supplied the stack choice and scope questions in chat. Codex wrote the code and evaluation notes. There is no independently handwritten implementation to claim for this version.
