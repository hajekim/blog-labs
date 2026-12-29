"""Ensure deterministic Phase 1 local fixtures exist on fresh clones before running pytest."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def pytest_sessionstart() -> None:
    manifest = REPO_ROOT / "generated" / "okf_manifest.json"
    csv_dir = REPO_ROOT / "generated" / "csv"
    if not csv_dir.is_dir():
        subprocess.run(
            [sys.executable, str(REPO_ROOT / "phase1_data" / "generate_data.py"), "--out-dir", str(REPO_ROOT / "generated")],
            check=True,
            cwd=str(REPO_ROOT),
        )
    if not manifest.is_file():
        subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "phase1_data" / "validate_okf.py"),
                str(REPO_ROOT / "okf_bundle"),
                "--require-all-tiers",
                "--manifest-out",
                str(manifest),
            ],
            check=True,
            cwd=str(REPO_ROOT),
        )
