from decimal import Decimal
from sqlalchemy.orm import Session
from sqlalchemy import func
from src.infrastructure.orm import AccountModel, LedgerEntryModel
from src.domain.exceptions import AccountNotFound

def get_balance(session: Session, account_id: str) -> Decimal:
    account = session.query(AccountModel).filter_by(id=account_id).first()
    if not account:
        raise AccountNotFound(f"Account '{account_id}' not found")
    return account.cached_balance

def get_ledger_derived_balance(session: Session, account_id: str) -> Decimal:
    result = session.query(func.sum(LedgerEntryModel.amount)).filter(
        LedgerEntryModel.account_id == account_id,
        LedgerEntryModel.status == 'SUCCESS'
    ).scalar()
    return result if result else Decimal('0.00')

def get_transaction_history(session: Session, account_id: str, limit: int = 50, offset: int = 0):
    entries = session.query(LedgerEntryModel).filter(
        LedgerEntryModel.account_id == account_id
    ).order_by(LedgerEntryModel.created_at.desc()).limit(limit).offset(offset).all()
    
    return [
        {
            "transaction_id": e.transaction_id,
            "type": "TRANSFER" if "DEBIT" in e.entry_type or "CREDIT" in e.entry_type else e.entry_type,
            "amount": float(e.amount),
            "currency": e.currency,
            "status": e.status,
            "created_at": e.created_at.isoformat()
        } for e in entries
    ]
