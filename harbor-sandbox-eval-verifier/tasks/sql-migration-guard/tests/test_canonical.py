import sqlite3
from pathlib import Path

from billing_migrate import migrate_invoices


def _seed_canonical_db(db_path: Path) -> None:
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
            (3, 2500, 0, 250, None),
            (4, 12000, None, 1200, None),
        ],
    )
    conn.commit()
    conn.close()


def test_canonical_null_discount_and_idempotency(tmp_path: Path) -> None:
    db_path = tmp_path / "canonical.db"
    _seed_canonical_db(db_path)

    first_count = migrate_invoices(db_path)
    second_count = migrate_invoices(db_path)
    assert first_count == 4
    assert second_count == 4

    conn = sqlite3.connect(str(db_path))
    rows = conn.execute("SELECT id, total_cents FROM invoices ORDER BY id").fetchall()
    null_count = conn.execute(
        "SELECT COUNT(*) FROM invoices WHERE total_cents IS NULL"
    ).fetchone()[0]
    conn.close()

    assert null_count == 0
    assert rows == [
        (1, 9900),
        (2, 5500),
        (3, 2750),
        (4, 13200),
    ]
