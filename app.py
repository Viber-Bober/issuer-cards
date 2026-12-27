"""Shared paths and the import of the reused modules (parsing, formulas and rules live in vendor/)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
for p in (str(ROOT), str(ROOT / 'vendor')):
    if p not in sys.path:
        sys.path.insert(0, p)
