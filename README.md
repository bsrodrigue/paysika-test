# Production Ledger Infrastructure System Design

This documentation outlines the architecture, design choices, and operational details of the digital wallet core financial ledger engine.

---

## 1. Architectural Foundation: Append-Only Immutable Ledger

Typical software applications manipulate account balances by executing direct updates like `UPDATE accounts SET balance = balance - amount`. In financial systems, direct balance modification is dangerous because it destroys history, limits auditability, and introduces database locks.

### The Double-Entry Constraint
This system models balance as a derived view. The primary source of truth is an append-only log of immutable ledger entries. Every financial transaction generates at least two ledger entries: a DEBIT (negative amount) and a CREDIT (positive amount). 

The sum of all ledger entry amounts for any transaction must equal zero. This invariant represents the conservation of value: money is neither created nor destroyed, only moved between accounts.

---

## 2. Domain-Driven Design (DDD) Modelling

To protect core financial rules, the codebase strictly segregates domain business constraints from persistence and communication layers.

### Value Object: Money
Money is represented as a structured object, not a floating-point number. Floats are subject to decimal rounding errors that are unacceptable in financial accounting.
- **Precision**: Modeled using python's arbitrary-precision `Decimal` type.
- **Safety**: The `Money` object holds a currency code (e.g. USD, EUR). Operations like addition and subtraction validate currency matching at runtime and raise errors on mismatch, preventing cross-currency leakage.

### Aggregates and Invariant Enforcement
The `TransactionAggregate` groups all ledger entries for a single transaction. Before database commit, the aggregate invokes `validate()`, checking that entries balance to zero grouped by currency.

---

## 3. High Performance Reads: Balance Projections

Calculating account balance by running `SELECT SUM(amount) FROM ledger_entries` on every request introduces a performance bottleneck when accounts accumulate millions of entries.

### CQRS and Projections
The system segregates Writes (Commands) from Reads (Queries):
- **Command Path**: When a transaction is committed, the service layer updates a `cached_balance` column on the parent account.
- **Query Path**: Reads query the `cached_balance` projection, achieving sub-millisecond lookup times (O(1)).
- **Ledger Auditing**: The ledger remains the source of truth. The `GET /accounts/{id}/balance` endpoint returns both the `cached_balance` (projection) and a freshly aggregated `derived_balance` (sum of ledger entries) alongside a consistency flag (`is_consistent`), allowing automated drift detection.

---

## 4. Concurrency Safety: Optimistic Locking

To prevent race conditions where a user executes multiple transfers simultaneously to spend more funds than available (double-spending), the system uses Optimistic Locking.

The `AccountModel` contains an integer `version` managed by the database. When a transfer is initiated, the current version of the sender's account is read. The database update statement is run with a filter condition `WHERE id = :id AND version = :version`. 
If another concurrent process has updated the account first, the version check fails, no rows are updated, and SQLAlchemy raises a `StaleDataError`. The transaction rolls back safely, preventing overdraft.

---

## 5. Settlement Lifecycle: Two-Phase Commit

To coordinate transfers with external risk engines or third-party networks, transfers are split into a two-phase process:

1. **Phase 1: Initiate (Reserve)**:
   The sender's funds are checked for availability. A `DEBIT` entry is appended to the ledger marked as `PENDING`. The sender's cached balance is immediately reduced to reserve the funds.
2. **Phase 2: Settle (Commit / Fail)**:
   Once the transaction is reviewed, the client issues a commit or fail action:
   - **Commit**: The pending debit's status becomes `SUCCESS`, and a matching `CREDIT` entry is created to credit the receiver's account.
   - **Fail**: The pending debit's status is updated to `FAILED`, and the reserved amount is credited back to the sender's cached balance.

---

## 6. Distributed Tracing Middleware

Distributed tracing ensures full auditability of requests as they flow from the HTTP boundary through background processors and database write operations.

### Context Propagation
The API registers Flask lifecycle hooks (`before_request` and `after_request`) that intercept and populate an `X-Correlation-ID` header.
- **Context Handling**: A thread-safe `contextvars.ContextVar` tracks the active trace UUID.
- **Database Tracking**: The database ORM models store the `correlation_id` directly in each `ledger_entries` row, providing a permanent trace linking database state changes back to specific HTTP requests.
- **Event and Notification Tracing**: Domain events and notification alerts inherit the active context tracing ID automatically, logging trace traces for cross-system auditing.

---

## 7. Multi-Currency & Cross-Currency Transfers

Digital wallets must support conversions across distinct currency accounts.

### FX Provider
A mock exchange rate service (`fx_provider.py`) maps static conversion pairs (e.g. USD, EUR, GBP, XAF, XOF, NGN, KES, GHS). The converting path can be queried via `GET /fx/convert`.

### Cross-Currency Ledger Integration
During cross-currency transfers, the transaction balances to zero for each currency group through internal clearing accounts named `fx_pool_<currency>`.
For a USD to EUR transfer:
1. Sender USD: Debit `-100.00 USD` (SUCCESS)
2. Clearing USD: Credit `+100.00 USD` (SUCCESS)
3. Clearing EUR: Debit `-92.00 EUR` (SUCCESS)
4. Receiver EUR: Credit `+92.00 EUR` (SUCCESS)

The sum of USD entries is `-100.00 + 100.00 = 0`. The sum of EUR entries is `-92.00 + 92.00 = 0`. This preserves the ledger double-entry invariant per currency group.

---

## 8. Decoupled Notifications

A Pub-Sub dispatcher model handles side-effects like Email and SMS alerts.

- **Event Emitters**: The service layer dispatches structured domain events (`DepositCompleted`, `TransferCompleted`, `TransferFailed`) to a registry of event listeners.
- **Notification Services**: The `NotificationService` handles events by generating corresponding notifications, forwarding them to mock email or SMS providers, and retaining logs tagged with the transaction correlation ID.

---

## 9. Idempotency Key Checks

To ensure retry safety across distributed networks, write routes (`/transfers/`, `/deposits/`) enforce an `Idempotency-Key` header.
- The payload signature and key are stored in `idempotency_keys` table.
- Duplicate requests return the cached response (JSON payload and HTTP status code) directly without executing any new database mutations.

---

## Project Structure

```
src/
├── api/                  # HTTP Route Controllers & Swagger Specifications
│   ├── responses.py      # Standard JSON response envelopes
│   └── routes.py         # Flask-RESTX controllers & middlewares
├── application/          # Service Layer Orchestration
│   ├── idempotency.py    # Idempotent payload handlers
│   ├── notifications.py  # Notification dispatchers
│   ├── selectors.py      # Projection query paths
│   └── services.py       # Core transaction commands & logic
├── domain/               # Pure Core Domain Layer
│   ├── events.py         # Financial event records
│   ├── exceptions.py     # Domain-specific business exceptions
│   └── models.py         # Entities, value objects & aggregates
└── infrastructure/       # Database & Gateway Implementations
    ├── database.py       # Database connection pool setup
    ├── fx_provider.py    # Exchange rate conversion algorithms
    ├── orm.py            # SQLAlchemy database tables & constraint schemas
    └── payment_provider.py # Webhook signature verifiers
```

---

## Local Setup & Testing

### Installation
1. Create and activate virtual environment:
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   ```
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Run migrations to initialize the database:
   ```bash
   alembic upgrade head
   ```

### Execution
Run the Flask application:
```bash
python3 main.py
```
Examine the Swagger documentation by navigating to `http://localhost:5000/` in your browser.

### Test Suites
Run the test suite containing domain, database constraint, API, and trace propagation checks:
```bash
pytest -v
```
To run tests with coverage details:
```bash
pytest --cov=src -v
```
