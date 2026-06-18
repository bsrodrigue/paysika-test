from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from src.domain.models import correlation_id_ctx


@dataclass(frozen=True)
class FundsReserved:
    transaction_id: str
    sender_id: str
    amount: Decimal
    currency: str
    occurred_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    correlation_id: str = field(default_factory=lambda: correlation_id_ctx.get())


@dataclass(frozen=True)
class TransferCompleted:
    transaction_id: str
    sender_id: str
    receiver_id: str
    amount: Decimal
    currency: str
    occurred_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    correlation_id: str = field(default_factory=lambda: correlation_id_ctx.get())


@dataclass(frozen=True)
class TransferFailed:
    transaction_id: str
    sender_id: str
    reason: str
    occurred_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    correlation_id: str = field(default_factory=lambda: correlation_id_ctx.get())


@dataclass(frozen=True)
class DepositCompleted:
    transaction_id: str
    account_id: str
    amount: Decimal
    currency: str
    provider: str
    occurred_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    correlation_id: str = field(default_factory=lambda: correlation_id_ctx.get())
