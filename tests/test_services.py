import pytest
from decimal import Decimal
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.infrastructure.orm import Base, AccountModel
from src.application.services import initiate_transfer, commit_transfer, fail_transfer, deposit
from src.application.selectors import get_balance, get_transaction_history
from src.domain.exceptions import AccountNotFound, InsufficientFunds

@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()

def test_deposit_and_balance(db_session):
    account = AccountModel(id="user_1", currency="USD")
    db_session.add(account)
    db_session.commit()

    resp, status = deposit(db_session, "idem_1", "user_1", Decimal("100.00"), "USD")
    assert status == 200
    
    balance = get_balance(db_session, "user_1")
    assert balance == Decimal("100.00")

def test_two_phase_transfer_success(db_session):
    alice = AccountModel(id="alice", currency="USD", cached_balance=Decimal("100.00"))
    bob = AccountModel(id="bob", currency="USD", cached_balance=Decimal("0.00"))
    db_session.add_all([alice, bob])
    db_session.commit()

    # Phase 1: Reserve
    resp, status = initiate_transfer(db_session, "idem_tx_1", "alice", "bob", Decimal("50.00"), "USD")
    assert status == 202
    txn_id = resp["transaction_id"]

    assert get_balance(db_session, "alice") == Decimal("50.00")

    # Phase 2: Commit
    commit_resp = commit_transfer(db_session, txn_id)
    assert commit_resp["status"] == "SUCCESS"

    assert get_balance(db_session, "bob") == Decimal("50.00")

def test_two_phase_transfer_failure(db_session):
    alice = AccountModel(id="alice", currency="USD", cached_balance=Decimal("100.00"))
    bob = AccountModel(id="bob", currency="USD", cached_balance=Decimal("0.00"))
    db_session.add_all([alice, bob])
    db_session.commit()

    resp, status = initiate_transfer(db_session, "idem_tx_2", "alice", "bob", Decimal("50.00"), "USD")
    txn_id = resp["transaction_id"]
    
    # Funds reserved
    assert get_balance(db_session, "alice") == Decimal("50.00")

    # Risk fails transfer
    fail_resp = fail_transfer(db_session, txn_id)
    assert fail_resp["status"] == "FAILED"

    # Funds released back to alice
    assert get_balance(db_session, "alice") == Decimal("100.00")

def test_idempotent_deposit(db_session):
    account = AccountModel(id="user_2", currency="USD")
    db_session.add(account)
    db_session.commit()

    resp1, status1 = deposit(db_session, "idem_deposit", "user_2", Decimal("50.00"), "USD")
    resp2, status2 = deposit(db_session, "idem_deposit", "user_2", Decimal("50.00"), "USD")
    
    assert resp1 == resp2
    assert status1 == status2
    assert get_balance(db_session, "user_2") == Decimal("50.00")


def test_ledger_derived_balance(db_session):
    from src.application.selectors import get_ledger_derived_balance
    account = AccountModel(id="acc_derived", currency="USD")
    db_session.add(account)
    db_session.commit()

    resp, _ = deposit(db_session, "idem_derived", "acc_derived", Decimal("80.00"), "USD")
    balance = get_ledger_derived_balance(db_session, "acc_derived")
    assert balance == Decimal("80.00")


def test_initiate_transfer_sender_not_found(db_session):
    with pytest.raises(AccountNotFound):
        initiate_transfer(db_session, "idem_nf", "ghost", "nobody", Decimal("10.00"), "USD")


def test_initiate_transfer_insufficient_funds(db_session):
    alice = AccountModel(id="alice_funds", currency="USD", cached_balance=Decimal("5.00"))
    db_session.add(alice)
    db_session.commit()
    with pytest.raises(InsufficientFunds):
        initiate_transfer(db_session, "idem_insuf", "alice_funds", "anyone", Decimal("100.00"), "USD")
