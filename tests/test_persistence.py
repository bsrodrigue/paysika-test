import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from decimal import Decimal

from src.infrastructure.orm import Base, AccountModel, LedgerEntryModel
from src.infrastructure.database import get_db

@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()

def test_optimistic_locking():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    
    session1 = Session()
    account = AccountModel(id="acc_1", currency="USD")
    session1.add(account)
    session1.commit()

    # Simulate two concurrent sessions reading the same data
    session2 = Session()
    acc1 = session1.get(AccountModel, "acc_1")
    acc2 = session2.get(AccountModel, "acc_1")

    # Session 1 updates and commits
    acc1.currency = "EUR" 
    session1.commit()

    # Session 2 attempts update on stale version
    acc2.currency = "GBP"
    from sqlalchemy.orm.exc import StaleDataError
    with pytest.raises(StaleDataError):
        session2.commit()

def test_ledger_atomicity_rollback(db_session):
    account = AccountModel(id="acc_1", currency="USD")
    db_session.add(account)
    db_session.commit()

    # Simulate a transaction that fails halfway
    try:
        entry1 = LedgerEntryModel(
            account_id="acc_1",
            transaction_id="txn_1",
            amount=Decimal('-50.00'),
            currency="USD",
            entry_type="DEBIT",
            status="SUCCESS"
        )
        db_session.add(entry1)
        
        # Simulate a crash or validation error before entry2 is added/committed
        raise Exception("Simulated Failure")
        
        entry2 = LedgerEntryModel(
            account_id="acc_2",
            transaction_id="txn_1",
            amount=Decimal('50.00'),
            currency="USD",
            entry_type="CREDIT",
            status="SUCCESS"
        )
        db_session.add(entry2)
        db_session.commit()
    except Exception:
        db_session.rollback()

    # Ensure nothing was written for this transaction
    entries = db_session.query(LedgerEntryModel).filter_by(transaction_id="txn_1").all()
    assert len(entries) == 0
