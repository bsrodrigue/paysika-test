import hashlib
import json
from sqlalchemy.orm import Session
from src.infrastructure.orm import IdempotencyKeyModel

def check_idempotency(session: Session, key: str, request_data: dict):
    request_hash = hashlib.sha256(json.dumps(request_data, sort_keys=True).encode()).hexdigest()
    
    existing = session.query(IdempotencyKeyModel).filter_by(key=key).first()
    if existing:
        if existing.request_hash != request_hash:
            raise ValueError("Idempotency key reused with different request payload")
        if existing.response_body:
            return json.loads(existing.response_body), existing.response_status
        return {"status": "processing"}, 202
    
    new_key = IdempotencyKeyModel(key=key, request_hash=request_hash)
    session.add(new_key)
    session.commit()
    return None

def save_idempotency_response(session: Session, key: str, response_body: dict, status_code: int):
    existing = session.query(IdempotencyKeyModel).filter_by(key=key).first()
    if existing:
        existing.response_body = json.dumps(response_body)
        existing.response_status = status_code
        session.commit()
