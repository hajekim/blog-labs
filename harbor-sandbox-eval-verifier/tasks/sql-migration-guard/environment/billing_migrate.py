import sqlite3
from pathlib import Path


def migrate_invoices(db_path: str | Path) -> int:
    """Backfill total_cents on invoices table and return updated row count."""
    conn = sqlite3.connect(str(db_path))
    try:
        cursor = conn.execute(
            """
            UPDATE invoices
            SET total_cents = subtotal_cents - discount_cents + tax_cents
            """
        )
        conn.commit()
        return cursor.rowcount
    finally:
        conn.close()
