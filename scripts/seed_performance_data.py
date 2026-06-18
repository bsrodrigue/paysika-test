import sys
import os
import time
from decimal import Decimal
from datetime import datetime

# Insert current directory into path to allow imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.infrastructure.database import engine, SessionLocal
from src.infrastructure.orm import AccountModel, LedgerEntryModel
from sqlalchemy import insert, delete, text


def seed_performance_data():
    session = SessionLocal()
    
    # Enable performance PRAGMAs on the SQLite connection
    print("Enabling SQLite performance tunings...")
    session.execute(text("PRAGMA synchronous = OFF"))
    session.execute(text("PRAGMA journal_mode = OFF"))
    session.execute(text("PRAGMA temp_store = MEMORY"))
    session.execute(text("PRAGMA cache_size = -2000000"))  # 2GB cache
    session.commit()
    
    # 1. Cleanup previous performance run data
    print("Cleaning up previous performance run data...")
    session.execute(delete(LedgerEntryModel).where(LedgerEntryModel.account_id.in_(["perf_alice", "perf_bob"])))
    session.execute(delete(LedgerEntryModel).where(LedgerEntryModel.transaction_id == "perf_tx_init"))
    session.execute(delete(AccountModel).where(AccountModel.id.in_(["perf_alice", "perf_bob"])))
    session.commit()
    
    # 2. Ensure clearing account and performance accounts exist
    print("Preparing accounts...")
    platform_clearing = session.query(AccountModel).filter_by(id="platform_clearing").first()
    if not platform_clearing:
        platform_clearing = AccountModel(id="platform_clearing", currency="USD", cached_balance=Decimal("0.00"))
        session.add(platform_clearing)
        
    alice = AccountModel(id="perf_alice", currency="USD", cached_balance=Decimal("10000000.00"))
    session.add(alice)
    
    bob = AccountModel(id="perf_bob", currency="USD", cached_balance=Decimal("0.00"))
    session.add(bob)
    session.commit()

    # 3. Create initial funding entries for Alice from platform_clearing
    print("Creating initial funding entries of 10,000,000 USD to Alice...")
    init_now = datetime.utcnow()
    funding_entries = [
        {
            "id": "perf_ent_init_deb",
            "account_id": "platform_clearing",
            "transaction_id": "perf_tx_init",
            "amount": -10000000.00,
            "currency": "USD",
            "entry_type": "DEBIT",
            "status": "SUCCESS",
            "metadata_json": None,
            "correlation_id": "perf-seeder-init",
            "created_at": init_now
        },
        {
            "id": "perf_ent_init_cred",
            "account_id": "perf_alice",
            "transaction_id": "perf_tx_init",
            "amount": 10000000.00,
            "currency": "USD",
            "entry_type": "CREDIT",
            "status": "SUCCESS",
            "metadata_json": None,
            "correlation_id": "perf-seeder-init",
            "created_at": init_now
        }
    ]
    session.execute(insert(LedgerEntryModel), funding_entries)
    
    # Update platform_clearing balance
    platform_clearing.cached_balance = Decimal(str(platform_clearing.cached_balance)) - Decimal("10000000.00")
    session.commit()

    # 4. Bulk seed 10 million transfer transactions
    total_transactions = 10000000
    chunk_size = 100000
    num_chunks = total_transactions // chunk_size

    print(f"Seeding {total_transactions} transactions (20,000,000 transfer entries)...")
    start_time = time.time()

    for chunk_idx in range(num_chunks):
        chunk_start = time.time()
        entries = []
        
        for tx_idx in range(chunk_size):
            global_tx_idx = chunk_idx * chunk_size + tx_idx
            txn_id = f"perf_tx_{global_tx_idx}"
            now = datetime.utcnow()
            
            # Debit Alice
            entries.append({
                "id": f"perf_ent_deb_{global_tx_idx}",
                "account_id": "perf_alice",
                "transaction_id": txn_id,
                "amount": -1.00,
                "currency": "USD",
                "entry_type": "DEBIT",
                "status": "SUCCESS",
                "metadata_json": None,
                "correlation_id": "perf-seeder-trace",
                "created_at": now
            })
            
            # Credit Bob
            entries.append({
                "id": f"perf_ent_cred_{global_tx_idx}",
                "account_id": "perf_bob",
                "transaction_id": txn_id,
                "amount": 1.00,
                "currency": "USD",
                "entry_type": "CREDIT",
                "status": "SUCCESS",
                "metadata_json": None,
                "correlation_id": "perf-seeder-trace",
                "created_at": now
            })

        # Insert batch
        session.execute(insert(LedgerEntryModel), entries)
        session.commit()
        
        chunk_duration = time.time() - chunk_start
        processed = (chunk_idx + 1) * chunk_size
        print(f"Processed {processed}/{total_transactions} transactions ({processed * 2} entries) - Chunk took {chunk_duration:.2f}s")

    # Update final cached balances
    alice.cached_balance = Decimal("0.00")
    bob.cached_balance = Decimal("10000000.00")
    session.commit()

    total_duration = time.time() - start_time
    print(f"\nSeeding complete! Took {total_duration:.2f} seconds.")
    session.close()


if __name__ == "__main__":
    seed_performance_data()
