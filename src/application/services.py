import uuid
import json
from decimal import Decimal
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError
from src.infrastructure.orm import AccountModel, LedgerEntryModel
from src.application.idempotency import check_idempotency, save_idempotency_response
from src.domain.events import DepositCompleted, FundsReserved, TransferCompleted, TransferFailed
from src.domain.exceptions import AccountNotFound, InsufficientFunds, TransactionNotFound, ConcurrentModification
from src.domain.models import correlation_id_ctx
from src.infrastructure.fx_provider import get_exchange_rate, convert_currency

_event_log: list = []
_event_listeners: list = []


def register_event_listener(listener):
    if listener not in _event_listeners:
        _event_listeners.append(listener)


def dispatch_event(event):
    _event_log.append(event)
    for listener in _event_listeners:
        try:
            listener(event)
        except Exception:
            pass


def deposit(
    session: Session,
    idempotency_key: str,
    account_id: str,
    amount: Decimal,
    currency: str,
):
    response = check_idempotency(
        session,
        idempotency_key,
        {
            "action": "deposit",
            "account_id": account_id,
            "amount": float(amount),
            "currency": currency,
        },
    )
    if response:
        return response

    try:
        platform_account_id = "platform_clearing"
        platform_account = (
            session.query(AccountModel).filter_by(id=platform_account_id).first()
        )
        if not platform_account:
            platform_account = AccountModel(id=platform_account_id, currency=currency)
            session.add(platform_account)

        user_account = session.query(AccountModel).filter_by(id=account_id).first()
        if not user_account:
            raise AccountNotFound(f"Account '{account_id}' not found")

        txn_id = str(uuid.uuid4())
        corr_id = correlation_id_ctx.get()

        credit = LedgerEntryModel(
            account_id=account_id,
            transaction_id=txn_id,
            amount=amount,
            currency=currency,
            entry_type="CREDIT",
            status="SUCCESS",
            correlation_id=corr_id,
        )
        debit = LedgerEntryModel(
            account_id=platform_account_id,
            transaction_id=txn_id,
            amount=-amount,
            currency=currency,
            entry_type="DEBIT",
            status="SUCCESS",
            correlation_id=corr_id,
        )

        user_account.cached_balance = Decimal(str(user_account.cached_balance)) + amount
        platform_account.cached_balance = (
            Decimal(str(platform_account.cached_balance)) - amount
        )

        session.add_all([credit, debit])
        session.commit()

        dispatch_event(DepositCompleted(
            transaction_id=txn_id,
            account_id=account_id,
            amount=amount,
            currency=currency,
            provider="mock_provider",
        ))

        resp = {"status": "SUCCESS", "transaction_id": txn_id}
        save_idempotency_response(session, idempotency_key, resp, 200)
        return resp, 200
    except Exception as e:
        session.rollback()
        raise e


def initiate_transfer(
    session: Session,
    idempotency_key: str,
    sender_id: str,
    receiver_id: str,
    amount: Decimal,
    currency: str,
):
    payload = {
        "action": "transfer",
        "sender": sender_id,
        "receiver": receiver_id,
        "amount": float(amount),
        "currency": currency,
    }
    response = check_idempotency(session, idempotency_key, payload)
    if response:
        return response

    try:
        sender_account = session.query(AccountModel).filter_by(id=sender_id).first()
        if not sender_account:
            raise AccountNotFound(f"Account '{sender_id}' not found")

        if Decimal(str(sender_account.cached_balance)) < amount:
            raise InsufficientFunds(f"Account '{sender_id}' has insufficient funds")
            
        receiver_account = session.query(AccountModel).filter_by(id=receiver_id).first()
        if not receiver_account:
            raise AccountNotFound(f"Account '{receiver_id}' not found")

        txn_id = str(uuid.uuid4())
        corr_id = correlation_id_ctx.get()

        sender_currency = sender_account.currency
        receiver_currency = receiver_account.currency

        if sender_currency != receiver_currency:
            rate = get_exchange_rate(sender_currency, receiver_currency)
            converted = convert_currency(amount, sender_currency, receiver_currency)
            meta = {
                "receiver_id": receiver_id,
                "exchange_rate": str(rate),
                "converted_amount": str(converted),
                "target_currency": receiver_currency,
            }
        else:
            meta = {"receiver_id": receiver_id}

        debit = LedgerEntryModel(
            account_id=sender_id,
            transaction_id=txn_id,
            amount=-amount,
            currency=currency,
            entry_type="DEBIT",
            status="PENDING",
            metadata_json=json.dumps(meta),
            correlation_id=corr_id,
        )

        sender_account.cached_balance = (
            Decimal(str(sender_account.cached_balance)) - amount
        )

        session.add(debit)
        session.commit()

        dispatch_event(FundsReserved(
            transaction_id=txn_id,
            sender_id=sender_id,
            amount=amount,
            currency=currency,
        ))

        resp = {"status": "PENDING", "transaction_id": txn_id}
        save_idempotency_response(session, idempotency_key, resp, 202)
        return resp, 202
    except StaleDataError:
        session.rollback()
        raise ConcurrentModification("Concurrent modification detected, please retry")
    except Exception as e:
        session.rollback()
        raise e


def commit_transfer(session: Session, transaction_id: str):
    try:
        pending_debit = (
            session.query(LedgerEntryModel)
            .filter_by(
                transaction_id=transaction_id, entry_type="DEBIT", status="PENDING"
            )
            .first()
        )

        if not pending_debit:
            raise TransactionNotFound(f"No pending transfer found for transaction '{transaction_id}'")

        meta = json.loads(pending_debit.metadata_json)
        receiver_id = meta["receiver_id"]

        receiver_account = session.query(AccountModel).filter_by(id=receiver_id).first()
        if not receiver_account:
            raise AccountNotFound(f"Receiver account '{receiver_id}' not found")

        pending_debit.status = "SUCCESS"
        corr_id = correlation_id_ctx.get()

        if "exchange_rate" in meta:
            sender_currency = pending_debit.currency
            receiver_currency = meta["target_currency"]
            converted_amount = Decimal(meta["converted_amount"])

            fx_pool_sender_id = f"fx_pool_{sender_currency}"
            fx_pool_receiver_id = f"fx_pool_{receiver_currency}"

            fx_pool_sender = session.query(AccountModel).filter_by(id=fx_pool_sender_id).first()
            if not fx_pool_sender:
                fx_pool_sender = AccountModel(id=fx_pool_sender_id, currency=sender_currency, cached_balance=Decimal("0.00"))
                session.add(fx_pool_sender)

            fx_pool_receiver = session.query(AccountModel).filter_by(id=fx_pool_receiver_id).first()
            if not fx_pool_receiver:
                fx_pool_receiver = AccountModel(id=fx_pool_receiver_id, currency=receiver_currency, cached_balance=Decimal("0.00"))
                session.add(fx_pool_receiver)

            credit_fx_sender = LedgerEntryModel(
                account_id=fx_pool_sender_id,
                transaction_id=transaction_id,
                amount=-pending_debit.amount,
                currency=sender_currency,
                entry_type="CREDIT",
                status="SUCCESS",
                correlation_id=corr_id,
            )

            debit_fx_receiver = LedgerEntryModel(
                account_id=fx_pool_receiver_id,
                transaction_id=transaction_id,
                amount=-converted_amount,
                currency=receiver_currency,
                entry_type="DEBIT",
                status="SUCCESS",
                correlation_id=corr_id,
            )

            credit_receiver = LedgerEntryModel(
                account_id=receiver_id,
                transaction_id=transaction_id,
                amount=converted_amount,
                currency=receiver_currency,
                entry_type="CREDIT",
                status="SUCCESS",
                correlation_id=corr_id,
            )

            fx_pool_sender.cached_balance = (
                Decimal(str(fx_pool_sender.cached_balance)) - pending_debit.amount
            )
            fx_pool_receiver.cached_balance = (
                Decimal(str(fx_pool_receiver.cached_balance)) - converted_amount
            )
            receiver_account.cached_balance = (
                Decimal(str(receiver_account.cached_balance)) + converted_amount
            )

            session.add_all([credit_fx_sender, debit_fx_receiver, credit_receiver])
        else:
            credit = LedgerEntryModel(
                account_id=receiver_id,
                transaction_id=transaction_id,
                amount=-pending_debit.amount,
                currency=pending_debit.currency,
                entry_type="CREDIT",
                status="SUCCESS",
                correlation_id=corr_id,
            )

            receiver_account.cached_balance = (
                Decimal(str(receiver_account.cached_balance)) - pending_debit.amount
            )
            session.add(credit)

        session.commit()

        dispatch_event(TransferCompleted(
            transaction_id=transaction_id,
            sender_id=pending_debit.account_id,
            receiver_id=receiver_id,
            amount=Decimal(str(-pending_debit.amount)),
            currency=pending_debit.currency,
        ))

        return {"status": "SUCCESS", "transaction_id": transaction_id}
    except StaleDataError:
        session.rollback()
        raise ConcurrentModification("Concurrent modification detected, please retry")
    except Exception as e:
        session.rollback()
        raise e


def fail_transfer(session: Session, transaction_id: str):
    try:
        pending_debit = (
            session.query(LedgerEntryModel)
            .filter_by(
                transaction_id=transaction_id, entry_type="DEBIT", status="PENDING"
            )
            .first()
        )

        if not pending_debit:
            raise TransactionNotFound(f"No pending transfer found for transaction '{transaction_id}'")

        pending_debit.status = "FAILED"

        sender_account = (
            session.query(AccountModel).filter_by(id=pending_debit.account_id).first()
        )
        sender_account.cached_balance = (
            Decimal(str(sender_account.cached_balance)) - pending_debit.amount
        )

        session.commit()

        dispatch_event(TransferFailed(
            transaction_id=transaction_id,
            sender_id=pending_debit.account_id,
            reason="Risk service rejected",
        ))

        return {"status": "FAILED", "transaction_id": transaction_id}
    except StaleDataError:
        session.rollback()
        raise ConcurrentModification("Concurrent modification detected, please retry")
    except Exception as e:
        session.rollback()
        raise e
