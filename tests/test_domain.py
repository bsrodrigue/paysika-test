import pytest
from datetime import datetime
from decimal import Decimal
import uuid

from src.domain.models import Money, LedgerEntry, Account, TransactionAggregate


def test_money_addition():
    m1 = Money(Decimal("10.00"), "USD")
    m2 = Money(Decimal("20.00"), "USD")
    result = m1 + m2
    assert result.amount == Decimal("30.00")
    assert result.currency == "USD"


def test_money_currency_mismatch():
    m1 = Money(Decimal("10.00"), "USD")
    m2 = Money(Decimal("20.00"), "EUR")
    with pytest.raises(ValueError):
        _ = m1 + m2


def test_transaction_aggregate_validation_success():
    entry1 = LedgerEntry(
        id=str(uuid.uuid4()),
        account_id="alice",
        transaction_id="txn_1",
        amount=Money(Decimal("-50.00"), "USD"),
        entry_type="DEBIT",
        status="SUCCESS",
        created_at=datetime.utcnow(),
    )
    entry2 = LedgerEntry(
        id=str(uuid.uuid4()),
        account_id="bob",
        transaction_id="txn_1",
        amount=Money(Decimal("50.00"), "USD"),
        entry_type="CREDIT",
        status="SUCCESS",
        created_at=datetime.utcnow(),
    )
    agg = TransactionAggregate(transaction_id="txn_1", entries=[entry1, entry2])
    agg.validate()


def test_transaction_aggregate_validation_fails():
    entry1 = LedgerEntry(
        id=str(uuid.uuid4()),
        account_id="alice",
        transaction_id="txn_1",
        amount=Money(Decimal("-50.00"), "USD"),
        entry_type="DEBIT",
        status="SUCCESS",
        created_at=datetime.utcnow(),
    )
    entry2 = LedgerEntry(
        id=str(uuid.uuid4()),
        account_id="bob",
        transaction_id="txn_1",
        amount=Money(Decimal("40.00"), "USD"),
        entry_type="CREDIT",
        status="SUCCESS",
        created_at=datetime.utcnow(),
    )
    agg = TransactionAggregate(transaction_id="txn_1", entries=[entry1, entry2])
    with pytest.raises(ValueError):
        agg.validate()


def test_balance_computed_correctly_from_ledger():
    def compute_balance(entries, account_id):
        total = Decimal("0.00")
        for e in entries:
            if e.account_id == account_id and e.status == "SUCCESS":
                total += e.amount.amount
        return total

    entries = [
        LedgerEntry(
            "1",
            "alice",
            "t1",
            Money(Decimal("100.00"), "USD"),
            "CREDIT",
            "SUCCESS",
            datetime.utcnow(),
        ),
        LedgerEntry(
            "2",
            "alice",
            "t2",
            Money(Decimal("-50.00"), "USD"),
            "DEBIT",
            "SUCCESS",
            datetime.utcnow(),
        ),
        LedgerEntry(
            "3",
            "alice",
            "t3",
            Money(Decimal("-20.00"), "USD"),
            "DEBIT",
            "SUCCESS",
            datetime.utcnow(),
        ),
        LedgerEntry(
            "4",
            "alice",
            "t4",
            Money(Decimal("-10.00"), "USD"),
            "DEBIT",
            "PENDING",
            datetime.utcnow(),
        ),
    ]

    balance = compute_balance(entries, "alice")
    assert balance == Decimal("30.00")


def test_money_non_decimal_raises():
    with pytest.raises(ValueError):
        Money(amount=100, currency="USD")


def test_money_subtraction():
    m1 = Money(Decimal("50.00"), "USD")
    m2 = Money(Decimal("20.00"), "USD")
    result = m1 - m2
    assert result.amount == Decimal("30.00")


def test_money_subtraction_currency_mismatch():
    m1 = Money(Decimal("50.00"), "USD")
    m2 = Money(Decimal("20.00"), "EUR")
    with pytest.raises(ValueError):
        _ = m1 - m2


def test_transaction_aggregate_empty_is_valid():
    agg = TransactionAggregate(transaction_id="txn_empty", entries=[])
    agg.validate()
