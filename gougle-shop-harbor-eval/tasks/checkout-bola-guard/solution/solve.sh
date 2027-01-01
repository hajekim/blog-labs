#!/usr/bin/env bash
set -euo pipefail

python3 - <<'PY'
from pathlib import Path

path = Path("/app/shop_core/repository.py")
text = path.read_text(encoding="utf-8")
old = '''                dup = self._conn.execute(
                    "SELECT payload_json FROM orders WHERE idempotency_key = ?",
                    (idempotency_key.strip(),),
                ).fetchone()'''
new = '''                dup = self._conn.execute(
                    "SELECT payload_json FROM orders WHERE customer_id = ? AND idempotency_key = ?",
                    (customer_id, idempotency_key.strip()),
                ).fetchone()'''
if old not in text:
    raise SystemExit("Expected vulnerable SQL snippet not found")
path.write_text(text.replace(old, new, 1), encoding="utf-8")
PY
