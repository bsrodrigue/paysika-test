import uuid
from datetime import datetime
from sqlalchemy import Column, String, Numeric, DateTime, Integer, ForeignKey, CheckConstraint, event
from sqlalchemy.pool import Pool
from src.infrastructure.database import Base


def generate_uuid():
    return str(uuid.uuid4())


VALID_ENTRY_TYPES = ("DEBIT", "CREDIT")
VALID_STATUSES = ("PENDING", "SUCCESS", "FAILED", "REVERSED")
VALID_CURRENCIES = ("USD", "EUR", "GBP", "XAF", "XOF", "NGN", "KES", "GHS")


class AccountModel(Base):
    __tablename__ = "accounts"

    id = Column(String, primary_key=True, default=generate_uuid)
    currency = Column(String(3), nullable=False)
    cached_balance = Column(Numeric(10, 2), nullable=False, default=0.00)
    created_at = Column(DateTime, default=datetime.utcnow)
    version = Column(Integer, nullable=False, default=1)

    __table_args__ = (
        CheckConstraint(
            "id = 'platform_clearing' OR id LIKE 'fx_pool_%' OR cached_balance >= 0",
            name="ck_account_balance_non_negative",
        ),
        CheckConstraint(
            "currency IN ('USD','EUR','GBP','XAF','XOF','NGN','KES','GHS')",
            name="ck_account_currency_valid",
        ),
    )

    __mapper_args__ = {
        "version_id_col": version
    }


class LedgerEntryModel(Base):
    __tablename__ = "ledger_entries"

    id = Column(String, primary_key=True, default=generate_uuid)
    account_id = Column(String, ForeignKey("accounts.id"), index=True, nullable=False)
    transaction_id = Column(String, index=True, nullable=False)
    amount = Column(Numeric(10, 2), nullable=False)
    currency = Column(String(3), nullable=False)
    entry_type = Column(String, nullable=False)
    status = Column(String, nullable=False)
    metadata_json = Column(String, nullable=True)
    correlation_id = Column(String, index=True, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        CheckConstraint("amount != 0", name="ck_ledger_amount_non_zero"),
        CheckConstraint(
            "entry_type IN ('DEBIT','CREDIT')",
            name="ck_ledger_entry_type_valid",
        ),
        CheckConstraint(
            "status IN ('PENDING','SUCCESS','FAILED','REVERSED')",
            name="ck_ledger_status_valid",
        ),
        CheckConstraint(
            "currency IN ('USD','EUR','GBP','XAF','XOF','NGN','KES','GHS')",
            name="ck_ledger_currency_valid",
        ),
    )


class IdempotencyKeyModel(Base):
    __tablename__ = "idempotency_keys"

    key = Column(String, primary_key=True)
    request_hash = Column(String, nullable=False)
    response_body = Column(String, nullable=True)
    response_status = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


@event.listens_for(Pool, "connect")
def enable_sqlite_foreign_keys(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()
