#!/usr/bin/env bash
set -euo pipefail

python3 - <<'PY'
from pathlib import Path

path = Path("/app/shop_core/repository.py")
text = path.read_text(encoding="utf-8")
old = "                if not expected_cart_hash:"
new = "                if q.cart_hash != expected_cart_hash:"
if old not in text:
    raise SystemExit("Expected vulnerable cart_hash check not found")
path.write_text(text.replace(old, new, 1), encoding="utf-8")
PY
