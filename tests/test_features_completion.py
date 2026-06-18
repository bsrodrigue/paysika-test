import json
import pytest
from decimal import Decimal
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from unittest.mock import patch

from src.infrastructure.orm import Base, AccountModel, LedgerEntryModel
from src.api.routes import app
from src.application.services import register_event_listener, initiate_transfer, commit_transfer, fail_transfer, deposit
from src.application.notifications import NotificationService, EmailProvider, SMSProvider
from src.infrastructure.fx_provider import convert_currency


@pytest.fixture
def client():
    app.config["TESTING"] = True
    app.config["PROPAGATE_EXCEPTIONS"] = True
    with app.test_client() as client:
        yield client


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    
    # Add seed data
    session.add(AccountModel(id="alice_usd", currency="USD", cached_balance=Decimal("100.00")))
    session.add(AccountModel(id="bob_eur", currency="EUR", cached_balance=Decimal("0.00")))
    session.add(AccountModel(id="charlie_usd", currency="USD", cached_balance=Decimal("0.00")))
    session.commit()
    
    yield session
    session.close()


@pytest.fixture
def notifications():
    email = EmailProvider()
    sms = SMSProvider()
    service = NotificationService(email, sms)
    register_event_listener(service.handle_event)
    return service


def test_fx_convert_endpoint(client):
    resp = client.get("/fx/convert?from=USD&to=EUR&amount=100")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["success"] is True
    assert body["data"]["converted_amount"] == 92.00
    assert body["data"]["from"] == "USD"
    assert body["data"]["to"] == "EUR"


def test_fx_convert_endpoint_missing_params(client):
    resp = client.get("/fx/convert?from=USD")
    assert resp.status_code == 400
    body = resp.get_json()
    assert body["success"] is False
    assert body["error"]["code"] == "VALIDATION_ERROR"


def test_cross_currency_transfer_flow(client, db_session):
    with patch("src.api.routes.SessionLocal", return_value=db_session):
        # Phase 1: Initiate transfer of 50 USD to bob_eur (EUR account)
        init_resp = client.post(
            "/transfers/",
            json={"sender_id": "alice_usd", "receiver_id": "bob_eur", "amount": 50.0, "currency": "USD"},
            headers={"Idempotency-Key": "cross-curr-idem-001"},
        )
        assert init_resp.status_code == 202
        txn_id = init_resp.get_json()["data"]["transaction_id"]

        # Alice USD balance debited -50
        alice = db_session.query(AccountModel).filter_by(id="alice_usd").first()
        assert alice.cached_balance == Decimal("50.00")

        # Bob EUR balance not yet credited
        bob = db_session.query(AccountModel).filter_by(id="bob_eur").first()
        assert bob.cached_balance == Decimal("0.00")

        # Phase 2: Commit
        commit_resp = client.patch(f"/transfers/{txn_id}", json={"action": "commit"})
        assert commit_resp.status_code == 200
        assert commit_resp.get_json()["data"]["status"] == "SUCCESS"

        # Query using a fresh session because the api route closed the original one
        from sqlalchemy.orm import sessionmaker
        SessionClass = sessionmaker(bind=db_session.bind)
        fresh_db = SessionClass()
        try:
            bob = fresh_db.query(AccountModel).filter_by(id="bob_eur").first()
            alice = fresh_db.query(AccountModel).filter_by(id="alice_usd").first()
            assert bob.cached_balance == Decimal("46.00")
            assert alice.cached_balance == Decimal("50.00")

            # Check clearing accounts
            fx_usd = fresh_db.query(AccountModel).filter_by(id="fx_pool_USD").first()
            fx_eur = fresh_db.query(AccountModel).filter_by(id="fx_pool_EUR").first()
            assert fx_usd.cached_balance == Decimal("50.00")
            assert fx_eur.cached_balance == Decimal("-46.00")

            # Check double-entry per currency group balances to zero
            entries = fresh_db.query(LedgerEntryModel).filter_by(transaction_id=txn_id).all()
            usd_sum = sum(e.amount for e in entries if e.currency == "USD")
            eur_sum = sum(e.amount for e in entries if e.currency == "EUR")
            assert usd_sum == Decimal("0.00")
            assert eur_sum == Decimal("0.00")
        finally:
            fresh_db.close()


def test_balance_endpoint_derived_and_consistent(client, db_session):
    with patch("src.api.routes.SessionLocal", return_value=db_session):
        # Deposit 20 USD to charlie
        client.post(
            "/deposits/",
            json={"account_id": "charlie_usd", "amount": 20.0, "currency": "USD"},
            headers={"Idempotency-Key": "charlie-dep-1"},
        )
        
        # Get balance and check audit
        resp = client.get("/accounts/charlie_usd/balance")
        assert resp.status_code == 200
        body = resp.get_json()
        assert body["success"] is True
        assert body["data"]["balance"] == "20.00"
        assert body["data"]["derived_balance"] == "20.00"
        assert body["data"]["is_consistent"] is True


def test_trace_id_propagation(client, db_session, notifications):
    trace_id = "test-correlation-uuid-123456"
    
    with patch("src.api.routes.SessionLocal", return_value=db_session):
        # Run a deposit request passing the trace ID
        resp = client.post(
            "/deposits/",
            json={"account_id": "charlie_usd", "amount": 30.0, "currency": "USD"},
            headers={
                "Idempotency-Key": "charlie-dep-trace",
                "X-Correlation-ID": trace_id
            },
        )
        
        assert resp.status_code == 200
        # Verify header is returned in HTTP response
        assert resp.headers.get("X-Correlation-ID") == trace_id

        # Verify it was written to ledger entries in DB
        db_session.expire_all()
        entries = db_session.query(LedgerEntryModel).filter_by(account_id="charlie_usd").all()
        assert len(entries) > 0
        for entry in entries:
            # We filter for the one that matches our transaction
            if entry.amount == Decimal("30.00"):
                assert entry.correlation_id == trace_id

        # Verify it was propagated to notification logs
        notif = [log for log in notifications.logs if log["recipient"] == "charlie_usd@wallet.local"]
        assert len(notif) == 1
        assert notif[0]["correlation_id"] == trace_id
