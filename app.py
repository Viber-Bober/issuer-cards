"""Shared paths and the import of the reused modules (parsing, formulas and rules live in vendor/)."""
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
for p in (str(ROOT), str(ROOT / 'vendor')):
    if p not in sys.path:
        sys.path.insert(0, p)


def now():
    """The owner's time: Prague, whatever zone the clock of this machine is set to."""
    return datetime.now(ZoneInfo('Europe/Prague'))
