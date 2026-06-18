import pytest
from decimal import Decimal
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.exc import IntegrityError

from src.infrastructure.orm import Base, AccountModel, LedgerEntryModel


@pytest.fixture
def constrained_session():
    engine = create_engine("sqlite:///:memory:")
    with engine.connect() as conn:
        conn.execute(text("PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    session.execute(text("PRAGMA foreign_keys=ON"))
    yield session
    session.close()


def test_cached_balance_cannot_go_negative(constrained_session):
    account = AccountModel(id="acc_1", currency="USD", cached_balance=Decimal("0.00"))
    constrained_session.add(account)
    constrained_session.commit()

    account.cached_balance = Decimal("-10.00")
    with pytest.raises((IntegrityError, Exception)):
        constrained_session.commit()


def test_ledger_amount_cannot_be_zero(constrained_session):
    account = AccountModel(id="acc_2", currency="USD")
    constrained_session.add(account)
    constrained_session.commit()

    entry = LedgerEntryModel(
        account_id="acc_2",
        transaction_id="txn_1",
        amount=Decimal("0.00"),
        currency="USD",
        entry_type="CREDIT",
        status="SUCCESS",
    )
    constrained_session.add(entry)
    with pytest.raises((IntegrityError, Exception)):
        constrained_session.commit()


def test_ledger_entry_type_must_be_valid(constrained_session):
    account = AccountModel(id="acc_3", currency="USD")
    constrained_session.add(account)
    constrained_session.commit()

    entry = LedgerEntryModel(
        account_id="acc_3",
        transaction_id="txn_2",
        amount=Decimal("50.00"),
        currency="USD",
        entry_type="INVALID_TYPE",
        status="SUCCESS",
    )
    constrained_session.add(entry)
    with pytest.raises((IntegrityError, Exception)):
        constrained_session.commit()


def test_ledger_status_must_be_valid(constrained_session):
    account = AccountModel(id="acc_4", currency="USD")
    constrained_session.add(account)
    constrained_session.commit()

    entry = LedgerEntryModel(
        account_id="acc_4",
        transaction_id="txn_3",
        amount=Decimal("50.00"),
        currency="USD",
        entry_type="CREDIT",
        status="UNKNOWN_STATUS",
    )
    constrained_session.add(entry)
    with pytest.raises((IntegrityError, Exception)):
        constrained_session.commit()


def test_ledger_currency_must_be_valid(constrained_session):
    account = AccountModel(id="acc_5", currency="USD")
    constrained_session.add(account)
    constrained_session.commit()

    entry = LedgerEntryModel(
        account_id="acc_5",
        transaction_id="txn_4",
        amount=Decimal("50.00"),
        currency="ZZZ",
        entry_type="CREDIT",
        status="SUCCESS",
    )
    constrained_session.add(entry)
    with pytest.raises((IntegrityError, Exception)):
        constrained_session.commit()


def test_ledger_entry_requires_valid_account(constrained_session):
    entry = LedgerEntryModel(
        account_id="nonexistent_account",
        transaction_id="txn_5",
        amount=Decimal("50.00"),
        currency="USD",
        entry_type="CREDIT",
        status="SUCCESS",
    )
    constrained_session.add(entry)
    with pytest.raises((IntegrityError, Exception)):
        constrained_session.commit()
