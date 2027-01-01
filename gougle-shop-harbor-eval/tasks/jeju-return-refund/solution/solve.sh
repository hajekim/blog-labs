#!/usr/bin/env bash
set -euo pipefail

python3 - <<'PY'
from pathlib import Path

path = Path("/app/shop_core/pricing.py")
text = path.read_text(encoding="utf-8")
old = "    remote_extra = 0"
new = '    remote_extra = REMOTE_SURCHARGE_KRW if is_remote_postal_code(str(order.get("postal_code", ""))) else 0'
if old not in text:
    raise SystemExit("Expected vulnerable remote_extra line not found")
path.write_text(text.replace(old, new, 1), encoding="utf-8")
PY
