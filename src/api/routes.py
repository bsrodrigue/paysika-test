import json
import uuid
from decimal import Decimal

from flask import Flask, request
from flask_restx import Api, Resource, fields

from src.infrastructure.database import SessionLocal
from src.application.services import deposit, initiate_transfer, commit_transfer, fail_transfer
from src.application.selectors import get_balance, get_transaction_history, get_ledger_derived_balance
from src.infrastructure.payment_provider import verify_webhook_signature
from src.domain.exceptions import DomainError, InvalidWebhookSignature
from src.domain.models import correlation_id_ctx
from src.api import responses

app = Flask(__name__)
api = Api(
    app,
    version="1.0",
    title="Ledger API",
    description="Core financial engine of a digital wallet platform supporting multi-currency ledgers and distributed tracing",
)

ns_accounts = api.namespace("accounts", description="Account balance and transaction history query operations")
ns_transfers = api.namespace("transfers", description="Two-phase money transfers between accounts")
ns_deposits = api.namespace("deposits", description="Direct deposits and funding operations")
ns_payments = api.namespace("payments", description="External payment provider webhook listeners")
ns_fx = api.namespace("fx", description="Foreign exchange converter operations")

transfer_model = api.model("TransferRequest", {
    "sender_id": fields.String(required=True, description="The account ID of the sender"),
    "receiver_id": fields.String(required=True, description="The account ID of the receiver"),
    "amount": fields.Float(required=True, description="Amount to transfer"),
    "currency": fields.String(required=True, default="USD", description="Currency of the transfer"),
})

deposit_model = api.model("DepositRequest", {
    "account_id": fields.String(required=True, description="The account ID to deposit funds to"),
    "amount": fields.Float(required=True, description="Amount to deposit"),
    "currency": fields.String(required=True, default="USD", description="Currency of the deposit"),
})

commit_model = api.model("CommitTransferRequest", {
    "action": fields.String(required=True, enum=["commit", "fail"], description="Action to settle the transfer"),
})

error_details_model = api.model("ErrorDetails", {
    "code": fields.String(description="Domain-specific error code"),
    "message": fields.String(description="Descriptive error explanation"),
    "http_status": fields.Integer(description="HTTP status code equivalent"),
})

error_response_model = api.model("ErrorResponse", {
    "success": fields.Boolean(default=False, description="Always false for error responses"),
    "error": fields.Nested(error_details_model),
})

balance_data_model = api.model("BalanceData", {
    "account_id": fields.String(description="Account identifier"),
    "balance": fields.String(description="The cached balance representation"),
    "derived_balance": fields.String(description="Dynamic ledger-derived balance for validation"),
    "is_consistent": fields.Boolean(description="Indicates if the cache matches the ledger audit"),
})

balance_response_model = api.model("BalanceResponse", {
    "success": fields.Boolean(default=True),
    "data": fields.Nested(balance_data_model),
})

transaction_entry_model = api.model("TransactionEntry", {
    "transaction_id": fields.String(description="Unique ID of the parent transaction"),
    "type": fields.String(description="Type of ledger entry (e.g. TRANSFER, DEBIT, CREDIT)"),
    "amount": fields.Float(description="Net change in account balance"),
    "currency": fields.String(description="Currency code"),
    "status": fields.String(description="Status of the transaction"),
    "created_at": fields.String(description="ISO-formatted timestamp of entry creation"),
})

transactions_data_model = api.model("TransactionsData", {
    "transactions": fields.List(fields.Nested(transaction_entry_model), description="List of entries associated with the account"),
    "limit": fields.Integer(description="Maximum records returned"),
    "offset": fields.Integer(description="Pagination offset"),
})

transactions_response_model = api.model("TransactionsResponse", {
    "success": fields.Boolean(default=True),
    "data": fields.Nested(transactions_data_model),
})

transfer_initiated_data_model = api.model("TransferInitiatedData", {
    "status": fields.String(description="State of transfer (e.g. PENDING)"),
    "transaction_id": fields.String(description="Generated transaction identifier"),
})

transfer_initiated_response_model = api.model("TransferInitiatedResponse", {
    "success": fields.Boolean(default=True),
    "data": fields.Nested(transfer_initiated_data_model),
})

transfer_settled_data_model = api.model("TransferSettledData", {
    "status": fields.String(description="State of transfer (e.g. SUCCESS, FAILED)"),
    "transaction_id": fields.String(description="Parent transaction identifier"),
})

transfer_settled_response_model = api.model("TransferSettledResponse", {
    "success": fields.Boolean(default=True),
    "data": fields.Nested(transfer_settled_data_model),
})

deposit_data_model = api.model("DepositData", {
    "status": fields.String(description="State of deposit (e.g. SUCCESS)"),
    "transaction_id": fields.String(description="Generated transaction identifier"),
})

deposit_response_model = api.model("DepositResponse", {
    "success": fields.Boolean(default=True),
    "data": fields.Nested(deposit_data_model),
})

webhook_data_model = api.model("WebhookData", {
    "status": fields.String(description="Action taken on the webhook event"),
    "transaction_id": fields.String(description="Associated deposit transaction ID if processed", required=False),
    "message": fields.String(description="Description of webhook processing status", required=False),
})

webhook_response_model = api.model("WebhookResponse", {
    "success": fields.Boolean(default=True),
    "data": fields.Nested(webhook_data_model),
})

fx_convert_data_model = api.model("FxConvertData", {
    "from": fields.String(description="Source currency"),
    "to": fields.String(description="Target currency"),
    "amount": fields.Float(description="Initial source amount"),
    "converted_amount": fields.Float(description="Final converted target amount"),
})

fx_convert_response_model = api.model("FxConvertResponse", {
    "success": fields.Boolean(default=True),
    "data": fields.Nested(fx_convert_data_model),
})


@app.before_request
def start_trace():
    corr_id = request.headers.get("X-Correlation-ID")
    if not corr_id:
        corr_id = str(uuid.uuid4())
    correlation_id_ctx.set(corr_id)


@app.after_request
def end_trace(response):
    corr_id = correlation_id_ctx.get()
    if corr_id:
        response.headers["X-Correlation-ID"] = corr_id
    return response


@ns_accounts.route("/<string:account_id>/balance")
@ns_accounts.doc(params={"account_id": "The account identifier to look up"})
class AccountBalance(Resource):
    @ns_accounts.response(200, "Success", balance_response_model)
    @ns_accounts.response(404, "Account Not Found", error_response_model)
    def get(self, account_id):
        db = SessionLocal()
        try:
            balance = get_balance(db, account_id)
            derived = get_ledger_derived_balance(db, account_id)
            return responses.success({
                "account_id": account_id,
                "balance": str(balance),
                "derived_balance": str(derived),
                "is_consistent": balance == derived
            })
        except DomainError as e:
            return responses.from_domain_error(e)
        except Exception:
            return responses.internal_error()
        finally:
            db.close()


@ns_accounts.route("/<string:account_id>/transactions")
@ns_accounts.doc(params={"account_id": "The account identifier to retrieve history for"})
class AccountTransactions(Resource):
    @ns_accounts.doc(params={"limit": "Maximum transactions to fetch", "offset": "Pagination offset"})
    @ns_accounts.response(200, "Success", transactions_response_model)
    @ns_accounts.response(404, "Account Not Found", error_response_model)
    def get(self, account_id):
        limit = int(request.args.get("limit", 50))
        offset = int(request.args.get("offset", 0))
        db = SessionLocal()
        try:
            history = get_transaction_history(db, account_id, limit=limit, offset=offset)
            return responses.success({"transactions": history, "limit": limit, "offset": offset})
        except DomainError as e:
            return responses.from_domain_error(e)
        except Exception:
            return responses.internal_error()
        finally:
            db.close()


@ns_transfers.route("/")
class TransferResource(Resource):
    @ns_transfers.expect(transfer_model, validate=True)
    @ns_transfers.doc(headers={"Idempotency-Key": "Unique request key for safe retries"})
    @ns_transfers.response(202, "Transfer Initiated / Funds Reserved", transfer_initiated_response_model)
    @ns_transfers.response(400, "Validation Error", error_response_model)
    @ns_transfers.response(422, "Insufficient Funds", error_response_model)
    @ns_transfers.response(409, "Idempotency Key Conflict", error_response_model)
    def post(self):
        idempotency_key = request.headers.get("Idempotency-Key")
        if not idempotency_key:
            return responses.validation_error("Idempotency-Key header is required")

        data = request.json
        db = SessionLocal()
        try:
            resp, status = initiate_transfer(
                db,
                idempotency_key,
                data["sender_id"],
                data["receiver_id"],
                Decimal(str(data["amount"])),
                data["currency"],
            )
            return responses.success(resp, http_status=status)
        except DomainError as e:
            return responses.from_domain_error(e)
        except Exception:
            return responses.internal_error()
        finally:
            db.close()


@ns_transfers.route("/<string:transaction_id>")
@ns_transfers.doc(params={"transaction_id": "The transaction identifier to commit or fail"})
class TransferAction(Resource):
    @ns_transfers.expect(commit_model, validate=True)
    @ns_transfers.response(200, "Transfer Settled Successfully", transfer_settled_response_model)
    @ns_transfers.response(400, "Validation Error", error_response_model)
    @ns_transfers.response(404, "Transaction Not Found", error_response_model)
    def patch(self, transaction_id):
        action = request.json.get("action")
        if action not in ("commit", "fail"):
            return responses.validation_error(f"Action '{action}' is not valid. Use 'commit' or 'fail'.")
        db = SessionLocal()
        try:
            if action == "commit":
                resp = commit_transfer(db, transaction_id)
            else:
                resp = fail_transfer(db, transaction_id)
            return responses.success(resp)
        except DomainError as e:
            return responses.from_domain_error(e)
        except Exception:
            return responses.internal_error()
        finally:
            db.close()


@ns_deposits.route("/")
class DepositResource(Resource):
    @ns_deposits.expect(deposit_model, validate=True)
    @ns_deposits.doc(headers={"Idempotency-Key": "Unique request key for safe retries"})
    @ns_deposits.response(200, "Deposit Completed Successfully", deposit_response_model)
    @ns_deposits.response(400, "Validation/Headers Error", error_response_model)
    @ns_deposits.response(404, "Account Not Found", error_response_model)
    def post(self):
        idempotency_key = request.headers.get("Idempotency-Key")
        if not idempotency_key:
            return responses.validation_error("Idempotency-Key header is required")

        data = request.json
        db = SessionLocal()
        try:
            resp, status = deposit(
                db,
                idempotency_key,
                data["account_id"],
                Decimal(str(data["amount"])),
                data["currency"],
            )
            return responses.success(resp, http_status=status)
        except DomainError as e:
            return responses.from_domain_error(e)
        except Exception:
            return responses.internal_error()
        finally:
            db.close()


@ns_payments.route("/webhook")
class PaymentWebhook(Resource):
    @ns_payments.doc(headers={"X-Webhook-Signature": "HMAC signature verified signature"})
    @ns_payments.response(200, "Webhook Processed", webhook_response_model)
    @ns_payments.response(400, "Validation Error", error_response_model)
    @ns_payments.response(401, "Invalid Signature", error_response_model)
    def post(self):
        signature = request.headers.get("X-Webhook-Signature", "")
        raw_body = request.get_data()

        if not verify_webhook_signature(raw_body, signature):
            exc = InvalidWebhookSignature("Invalid or missing webhook signature")
            return responses.from_domain_error(exc)

        try:
            payload = json.loads(raw_body)
        except (json.JSONDecodeError, ValueError):
            return responses.validation_error("Request body must be valid JSON")

        if payload.get("status") != "CONFIRMED":
            return responses.success({"message": "Event ignored"})

        idempotency_key = payload.get("idempotency_key")
        account_id = payload.get("account_id")
        amount = payload.get("amount")
        currency = payload.get("currency")

        if not all([idempotency_key, account_id, amount, currency]):
            return responses.validation_error("Webhook payload is missing required fields: idempotency_key, account_id, amount, currency")

        db = SessionLocal()
        try:
            resp, status = deposit(
                db,
                idempotency_key,
                account_id,
                Decimal(str(amount)),
                currency,
            )
            return responses.success(resp, http_status=status)
        except DomainError as e:
            return responses.from_domain_error(e)
        except Exception:
            return responses.internal_error()
        finally:
            db.close()


@ns_fx.route("/convert")
class FxConvert(Resource):
    @ns_fx.doc(params={
        "from": "Source currency code (e.g. USD)",
        "to": "Target currency code (e.g. EUR)",
        "amount": "The numeric value to convert"
    })
    @ns_fx.response(200, "FX Conversion Completed", fx_convert_response_model)
    @ns_fx.response(400, "Validation Error or Unsupported Currency", error_response_model)
    def get(self):
        from_curr = request.args.get("from")
        to_curr = request.args.get("to")
        amount_str = request.args.get("amount")

        if not all([from_curr, to_curr, amount_str]):
            return responses.validation_error("Parameters 'from', 'to', and 'amount' are required")

        try:
            amount = Decimal(amount_str)
        except ValueError:
            return responses.validation_error("Amount must be a valid number")

        try:
            from src.infrastructure.fx_provider import convert_currency
            converted = convert_currency(amount, from_curr, to_curr)
            return responses.success({
                "from": from_curr.upper(),
                "to": to_curr.upper(),
                "amount": float(amount),
                "converted_amount": float(converted)
            })
        except Exception as e:
            return responses.validation_error(str(e))
