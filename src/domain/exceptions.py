from http import HTTPStatus


class DomainError(Exception):
    code: str = "DOMAIN_ERROR"
    http_status: int = HTTPStatus.UNPROCESSABLE_ENTITY

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class AccountNotFound(DomainError):
    code = "ACCOUNT_NOT_FOUND"
    http_status = HTTPStatus.NOT_FOUND


class InsufficientFunds(DomainError):
    code = "INSUFFICIENT_FUNDS"
    http_status = HTTPStatus.UNPROCESSABLE_ENTITY


class TransactionNotFound(DomainError):
    code = "TRANSACTION_NOT_FOUND"
    http_status = HTTPStatus.NOT_FOUND


class IdempotencyKeyMismatch(DomainError):
    code = "IDEMPOTENCY_KEY_MISMATCH"
    http_status = HTTPStatus.CONFLICT


class ConcurrentModification(DomainError):
    code = "CONCURRENT_MODIFICATION"
    http_status = HTTPStatus.CONFLICT


class InvalidWebhookSignature(DomainError):
    code = "INVALID_WEBHOOK_SIGNATURE"
    http_status = HTTPStatus.UNAUTHORIZED
