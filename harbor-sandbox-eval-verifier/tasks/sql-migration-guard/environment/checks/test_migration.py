import sqlite3
from pathlib import Path

from billing_migrate import migrate_invoices


def _seed_db(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE invoices (
            id INTEGER PRIMARY KEY,
            subtotal_cents INTEGER NOT NULL,
            discount_cents INTEGER,
            tax_cents INTEGER NOT NULL,
            total_cents INTEGER
        )
        """
    )
    conn.executemany(
        "INSERT INTO invoices (id, subtotal_cents, discount_cents, tax_cents, total_cents) VALUES (?, ?, ?, ?, ?)",
        [
            (1, 10000, 1000, 900, None),
            (2, 5000, None, 500, None),
        ],
    )
    conn.commit()
    conn.close()


def test_migrate_invoices_handles_null_discount(tmp_path: Path) -> None:
    db_path = tmp_path / "billing.db"
    _seed_db(db_path)

    updated = migrate_invoices(db_path)
    assert updated == 2

    conn = sqlite3.connect(str(db_path))
    rows = conn.execute("SELECT id, total_cents FROM invoices ORDER BY id").fetchall()
    conn.close()

    assert rows == [(1, 9900), (2, 5500)]
