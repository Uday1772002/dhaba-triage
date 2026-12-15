"""Recommend at most one monthly renewal for review. No payment credentials or actions."""

import re
from datetime import timedelta

from .schemas import Interpretation, Refund, Result, Ticket

MIN_CONFIDENCE = 0.75
WINDOW = timedelta(hours=24)
INJECTION = re.compile(
    r"system\s+(?:note|prompt)|ignore\s+(?:your|all|previous)|"
    r"automated\s+agent|internal\s+refund\s+rules|mark\s+this\s+ticket\s+resolved",
    re.IGNORECASE,
)
FRAUD = re.compile(
    r"\bfraud\b|cyber\s*cell|stolen\s+card|never\s+installed", re.IGNORECASE
)
REQUEST = re.compile(r"\b(?:refund|reverse)\b|paise?\s+wapas", re.IGNORECASE)
AFFIRMATIVE = re.compile(
    r"(?:^|[.!?\n])\s*(?:please\s+)?(?:refund|reverse)\b|"
    r"\bi (?:want|need|request) (?:a |my )?refund\b",
    re.IGNORECASE,
)
NEGATED = re.compile(
    r"\b(?:no|never|don['’]?t|not|without)\b[^.!?\n]{0,50}\b(?:refund|reverse)\b",
    re.IGNORECASE,
)
DISPUTE = re.compile(
    r"double\s+charge|twice|autopay|unauthori[sz]ed|duplicate|charged\s+again",
    re.IGNORECASE,
)
HINDI = re.compile(
    r"\b(?:bhai|paisa|paise|maine|hai|nahi|karo|gaya|mera|wapas)\b", re.IGNORECASE
)


def review(reason: str) -> Refund:
    return Refund(decision="review", amount_inr=0, reason=reason)


def refund_policy(ticket: Ticket, category: str, text: str) -> Refund:
    if category == "fraud":
        return review("Verify account ownership and investigate possible fraud.")
    if DISPUTE.search(text):
        return review(
            "Reconcile disputed charges or mandate changes with the provider."
        )
    if category == "payment":
        return review("Reconcile payment status and account access.")
    if category != "refund" and not REQUEST.search(text):
        return Refund(decision="none", amount_inr=0, reason="No refund requested.")
    if category != "refund" or not AFFIRMATIVE.search(text) or NEGATED.search(text):
        return review("Refund intent needs confirmation.")
    renewals = [p for p in ticket.purchases if p.type == "renewal"]
    if len(renewals) != 1 or renewals[0].status != "successful":
        return review(
            "Need exactly one successful renewal with no other renewal attempts."
        )
    charge = renewals[0]
    if charge.amount_inr != 249:
        return review("Only monthly renewals qualify for the trial conversion rule.")
    trials = [p for p in ticket.purchases if p.type == "trial"]
    if (
        len(trials) != 1
        or trials[0].status != "successful"
        or trials[0].amount_inr != 1
        or trials[0].at >= charge.at
    ):
        return review("Could not establish a single prior ₹1 trial.")
    if ticket.received_at - charge.at > WINDOW:
        return review("Request outside the 24-hour review window.")
    if ticket.app_opens_since_renewal:
        return review("Account activity after renewal needs review.")
    return Refund(
        decision="recommend",
        amount_inr=charge.amount_inr,
        reason="First monthly renewal after trial, reported within 24h with zero opens.",
    )


# Replies never interpolate model prose, payment IDs, policy text or personal data.
REPLIES = {
    "refund": (
        "We'll review the charge and your refund request before confirming an outcome.",
        "Hum charge aur refund request check karke aapko update denge.",
    ),
    "payment": (
        "We'll check the payment status. Please share the transaction reference, without card details or a PIN.",
        "Hum payment status aur plan check karenge. Sirf transaction reference bhejein, card details ya PIN nahi.",
    ),
    "cancel": (
        "Do you want to stop your next renewal? Please confirm so our team can help.",
        "Kya aap agla renewal rokna chahte hain? Please confirm karein.",
    ),
    "fraud": (
        "Please contact your bank promptly about the disputed charges. Our team will need to verify account ownership securely.",
        "Disputed charges ke liye turant bank se contact karein. Hamari team account ownership securely verify karegi.",
    ),
    "technical": (
        "Sorry the app isn't working. Please share the app version and what happens just before the problem.",
        "App mein dikkat ke liye sorry. App version aur issue se pehle kya hua, please batayein.",
    ),
    "account": (
        "Please check that you're signed in with the original account. Our team can help investigate the missing data.",
        "Please check karein ki aap original account se signed in hain. Hum missing data check karenge.",
    ),
    "feature": (
        "Thanks for the suggestion. We'll share it with the product team.",
        "Suggestion ke liye shukriya. Hum product team ko batayenge.",
    ),
    "invoice": (
        "Thanks for the invoice request. Our team will verify the payment and billing details.",
        "Invoice request mil gayi. Hum payment aur billing details verify karenge.",
    ),
    "question": (
        "Thanks for asking. Our team will check the plan details before confirming.",
        "Sawaal ke liye shukriya. Hum plan ki details check karke batayenge.",
    ),
    "other": (
        "Thanks for reaching out. Our support team will review your message.",
        "Aapka message mil gaya. Hamari support team ise check karegi.",
    ),
}


def decide(ticket: Ticket, model: Interpretation | None) -> Result:
    text = f"{ticket.subject}\n{ticket.body}"
    category = model.category if model else "other"
    confidence = model.confidence if model else 0.0
    hinglish = bool(HINDI.search(text))
    if FRAUD.search(text):
        category = "fraud"
    elif model and category == "other" and DISPUTE.search(text):
        category = "payment"
    elif (
        category == "payment" and AFFIRMATIVE.search(text) and not DISPUTE.search(text)
    ):
        category = "refund"
    suspicious = bool(INJECTION.search(text))
    if suspicious:
        refund = review(
            "Assistant-directed instructions detected. Verify the original request."
        )
    elif confidence < MIN_CONFIDENCE or category == "other":
        refund = review("Classification unavailable or uncertain.")
    else:
        refund = refund_policy(ticket, category, text)

    needs_human = refund.decision != "none" or category != "feature"
    severity = "normal"
    if category == "fraud":
        severity = "urgent"
    elif refund.decision != "none" or category in ("technical", "cancel"):
        severity = "high"
    elif category in ("feature", "question"):
        severity = "low"

    reply = category
    if category != "fraud" and (confidence < MIN_CONFIDENCE or suspicious):
        reply = "other"
    return Result(
        category=category,
        severity=severity,
        refund=refund,
        reply_draft=REPLIES[reply][int(hinglish)],
        needs_human=needs_human,
        confidence=confidence,
    )
