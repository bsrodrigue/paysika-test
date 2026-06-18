import contextvars
from decimal import Decimal
from dataclasses import dataclass
from typing import List
from datetime import datetime

correlation_id_ctx = contextvars.ContextVar("correlation_id", default=None)

@dataclass(frozen=True)
class Money:
    amount: Decimal
    currency: str

    def __post_init__(self):
        if not isinstance(self.amount, Decimal):
            raise ValueError("Amount must be a Decimal")

    def __add__(self, other):
        if self.currency != other.currency:
            raise ValueError("Currency mismatch")
        return Money(self.amount + other.amount, self.currency)

    def __sub__(self, other):
        if self.currency != other.currency:
            raise ValueError("Currency mismatch")
        return Money(self.amount - other.amount, self.currency)

@dataclass
class LedgerEntry:
    id: str
    account_id: str
    transaction_id: str
    amount: Money
    entry_type: str
    status: str
    created_at: datetime

@dataclass
class Account:
    id: str
    currency: str

@dataclass
class TransactionAggregate:
    transaction_id: str
    entries: List[LedgerEntry]

    def validate(self):
        totals = {}
        for entry in self.entries:
            currency = entry.amount.currency
            if currency not in totals:
                totals[currency] = Decimal('0.00')
            totals[currency] += entry.amount.amount
        
        for currency, total in totals.items():
            if total != Decimal('0.00'):
                raise ValueError("Ledger entries do not balance to zero")
