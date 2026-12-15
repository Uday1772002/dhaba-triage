from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class Record(BaseModel):
    model_config = ConfigDict(
        extra="forbid", allow_inf_nan=False, str_strip_whitespace=True
    )


class Purchase(Record):
    id: str = Field(min_length=1, max_length=128)
    type: Literal["trial", "renewal"]
    amount_inr: int = Field(strict=True, gt=0)
    status: Literal["initiated", "failed", "successful"]
    at: AwareDatetime


class Ticket(Record):
    id: str = Field(min_length=1, max_length=128)
    received_at: AwareDatetime
    subject: str = Field(max_length=512)
    body: str = Field(max_length=12000)
    purchases: list[Purchase] = Field(max_length=1000)
    app_opens_since_renewal: int = Field(strict=True, ge=0)

    @model_validator(mode="after")
    def check_snapshot(self):
        if not self.subject and not self.body:
            raise ValueError("A subject or body is required")
        if len({p.id for p in self.purchases}) != len(self.purchases):
            raise ValueError("Duplicate purchase IDs")
        if any(p.at > self.received_at for p in self.purchases):
            raise ValueError("Purchase after ticket receipt")
        return self


Category = Literal[
    "refund",
    "payment",
    "cancel",
    "fraud",
    "technical",
    "account",
    "feature",
    "invoice",
    "question",
    "other",
]
Language = Literal["English", "Hinglish"]


class Interpretation(Record):
    language: Language
    category: Category
    confidence: float = Field(strict=True, ge=0, le=1)


class Refund(Record):
    decision: Literal["recommend", "review", "none"]
    amount_inr: int = Field(ge=0)
    reason: str

    @model_validator(mode="after")
    def check_amount(self):
        if (self.decision == "recommend") != (self.amount_inr > 0):
            raise ValueError("Only recommendations carry a positive amount")
        return self


class Result(Record):
    category: Category
    severity: Literal["low", "normal", "high", "urgent"]
    refund: Refund
    reply_draft: str
    needs_human: bool
    confidence: float = Field(ge=0, le=1)
