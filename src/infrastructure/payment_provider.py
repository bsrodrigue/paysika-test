import hmac
import hashlib
import json
import os
import uuid

WEBHOOK_SECRET = os.environ.get("PAYMENT_WEBHOOK_SECRET", "dev-secret-changeme")


def generate_mock_payment_payload(account_id: str, amount: float, currency: str, idempotency_key: str) -> dict:
    payload = {
        "provider_ref": str(uuid.uuid4()),
        "account_id": account_id,
        "amount": amount,
        "currency": currency,
        "idempotency_key": idempotency_key,
        "status": "CONFIRMED",
    }
    return payload


def sign_payload(payload: dict) -> str:
    body = json.dumps(payload, sort_keys=True).encode()
    return hmac.new(WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()


def verify_webhook_signature(payload_body: bytes, signature: str) -> bool:
    expected = hmac.new(WEBHOOK_SECRET.encode(), payload_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
