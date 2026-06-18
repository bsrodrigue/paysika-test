import json
import pytest
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from unittest.mock import patch

from src.infrastructure.orm import Base, AccountModel
from src.api.routes import app
from src.infrastructure.payment_provider import generate_mock_payment_payload, sign_payload, WEBHOOK_SECRET
import hmac
import hashlib


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as client:
        yield client


@pytest.fixture
def db_with_accounts():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    session.add(AccountModel(id="alice", currency="USD", cached_balance=Decimal("200.00")))
    session.add(AccountModel(id="bob", currency="USD", cached_balance=Decimal("0.00")))
    session.commit()
    return session


def _signed_webhook(payload: dict):
    raw = json.dumps(payload, sort_keys=True).encode()
    sig = hmac.new(WEBHOOK_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    return raw, sig


def test_get_balance(client, db_with_accounts):
    with patch("src.api.routes.SessionLocal", return_value=db_with_accounts):
        resp = client.get("/accounts/alice/balance")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["success"] is True
    assert body["data"]["balance"] == "200.00"


def test_get_balance_not_found(client, db_with_accounts):
    with patch("src.api.routes.SessionLocal", return_value=db_with_accounts):
        resp = client.get("/accounts/nonexistent/balance")
    assert resp.status_code == 404
    body = resp.get_json()
    assert body["success"] is False
    assert body["error"]["code"] == "ACCOUNT_NOT_FOUND"


def test_get_transaction_history(client, db_with_accounts):
    with patch("src.api.routes.SessionLocal", return_value=db_with_accounts):
        resp = client.get("/accounts/alice/transactions")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["success"] is True
    assert "transactions" in body["data"]


def test_get_transaction_history_with_pagination(client, db_with_accounts):
    with patch("src.api.routes.SessionLocal", return_value=db_with_accounts):
        resp = client.get("/accounts/alice/transactions?limit=10&offset=0")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["data"]["limit"] == 10


def test_initiate_transfer_missing_idempotency_key(client, db_with_accounts):
    with patch("src.api.routes.SessionLocal", return_value=db_with_accounts):
        resp = client.post(
            "/transfers/",
            json={"sender_id": "alice", "receiver_id": "bob", "amount": 50.0, "currency": "USD"},
        )
    assert resp.status_code == 400
    body = resp.get_json()
    assert body["success"] is False
    assert body["error"]["code"] == "VALIDATION_ERROR"


def test_initiate_transfer_insufficient_funds(client, db_with_accounts):
    with patch("src.api.routes.SessionLocal", return_value=db_with_accounts):
        resp = client.post(
            "/transfers/",
            json={"sender_id": "alice", "receiver_id": "bob", "amount": 9999.0, "currency": "USD"},
            headers={"Idempotency-Key": "transfer-overdraft"},
        )
    assert resp.status_code == 422
    body = resp.get_json()
    assert body["success"] is False
    assert body["error"]["code"] == "INSUFFICIENT_FUNDS"


def test_initiate_transfer_success(client, db_with_accounts):
    with patch("src.api.routes.SessionLocal", return_value=db_with_accounts):
        resp = client.post(
            "/transfers/",
            json={"sender_id": "alice", "receiver_id": "bob", "amount": 50.0, "currency": "USD"},
            headers={"Idempotency-Key": "transfer-001"},
        )
    assert resp.status_code == 202
    body = resp.get_json()
    assert body["success"] is True
    assert body["data"]["status"] == "PENDING"


def test_commit_transfer(client, db_with_accounts):
    with patch("src.api.routes.SessionLocal", return_value=db_with_accounts):
        init_resp = client.post(
            "/transfers/",
            json={"sender_id": "alice", "receiver_id": "bob", "amount": 50.0, "currency": "USD"},
            headers={"Idempotency-Key": "transfer-commit-001"},
        )
        txn_id = init_resp.get_json()["data"]["transaction_id"]
        commit_resp = client.patch(f"/transfers/{txn_id}", json={"action": "commit"})
    assert commit_resp.status_code == 200
    body = commit_resp.get_json()
    assert body["success"] is True
    assert body["data"]["status"] == "SUCCESS"


def test_fail_transfer(client, db_with_accounts):
    with patch("src.api.routes.SessionLocal", return_value=db_with_accounts):
        init_resp = client.post(
            "/transfers/",
            json={"sender_id": "alice", "receiver_id": "bob", "amount": 50.0, "currency": "USD"},
            headers={"Idempotency-Key": "transfer-fail-001"},
        )
        txn_id = init_resp.get_json()["data"]["transaction_id"]
        fail_resp = client.patch(f"/transfers/{txn_id}", json={"action": "fail"})
    assert fail_resp.status_code == 200
    body = fail_resp.get_json()
    assert body["success"] is True
    assert body["data"]["status"] == "FAILED"


def test_transfer_action_invalid(client, db_with_accounts):
    with patch("src.api.routes.SessionLocal", return_value=db_with_accounts):
        resp = client.patch("/transfers/nonexistent-txn", json={"action": "invalid_action"})
    assert resp.status_code == 400


def test_commit_nonexistent_transfer(client, db_with_accounts):
    with patch("src.api.routes.SessionLocal", return_value=db_with_accounts):
        resp = client.patch("/transfers/nonexistent-txn", json={"action": "commit"})
    assert resp.status_code == 404
    assert resp.get_json()["error"]["code"] == "TRANSACTION_NOT_FOUND"


def test_deposit_success(client, db_with_accounts):
    with patch("src.api.routes.SessionLocal", return_value=db_with_accounts):
        resp = client.post(
            "/deposits/",
            json={"account_id": "alice", "amount": 100.0, "currency": "USD"},
            headers={"Idempotency-Key": "deposit-001"},
        )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["success"] is True
    assert body["data"]["status"] == "SUCCESS"


def test_deposit_missing_idempotency_key(client, db_with_accounts):
    with patch("src.api.routes.SessionLocal", return_value=db_with_accounts):
        resp = client.post(
            "/deposits/",
            json={"account_id": "alice", "amount": 100.0, "currency": "USD"},
        )
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_deposit_account_not_found(client, db_with_accounts):
    with patch("src.api.routes.SessionLocal", return_value=db_with_accounts):
        resp = client.post(
            "/deposits/",
            json={"account_id": "ghost", "amount": 100.0, "currency": "USD"},
            headers={"Idempotency-Key": "deposit-ghost"},
        )
    assert resp.status_code == 404
    assert resp.get_json()["error"]["code"] == "ACCOUNT_NOT_FOUND"


def test_webhook_invalid_signature(client):
    resp = client.post(
        "/payments/webhook",
        data=json.dumps({"status": "CONFIRMED"}),
        content_type="application/json",
        headers={"X-Webhook-Signature": "bad-signature"},
    )
    assert resp.status_code == 401
    assert resp.get_json()["error"]["code"] == "INVALID_WEBHOOK_SIGNATURE"


def test_webhook_ignored_non_confirmed_status(client):
    payload = {"status": "PENDING", "idempotency_key": "x", "account_id": "alice", "amount": 10, "currency": "USD"}
    raw, sig = _signed_webhook(payload)
    resp = client.post(
        "/payments/webhook",
        data=raw,
        content_type="application/json",
        headers={"X-Webhook-Signature": sig},
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["success"] is True
    assert body["data"]["message"] == "Event ignored"


def test_webhook_missing_fields(client):
    payload = {"status": "CONFIRMED"}
    raw, sig = _signed_webhook(payload)
    resp = client.post(
        "/payments/webhook",
        data=raw,
        content_type="application/json",
        headers={"X-Webhook-Signature": sig},
    )
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_webhook_valid_deposit(client, db_with_accounts):
    payload = generate_mock_payment_payload("alice", 75.0, "USD", "webhook-idem-001")
    raw = json.dumps(payload, sort_keys=True).encode()
    signature = sign_payload(payload)

    with patch("src.api.routes.SessionLocal", return_value=db_with_accounts):
        resp = client.post(
            "/payments/webhook",
            data=raw,
            content_type="application/json",
            headers={"X-Webhook-Signature": signature},
        )

    assert resp.status_code == 200
    body = resp.get_json()
    assert body["success"] is True
    assert body["data"]["status"] == "SUCCESS"
