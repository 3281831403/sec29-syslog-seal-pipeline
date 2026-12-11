"""End to end wiring for one syslog export.

``open_batch`` turns raw lines into the state later calls work against;
``verify`` answers one window; ``summary`` and ``summary_text`` expose the batch
summary.  A refused question never reaches the table, so it cannot warm the
store.
"""

from __future__ import annotations

from . import Odometer
from .cache import Cache, DEFAULT_CAPACITY
from . import index as index_mod
from . import ingest as ingest_mod
from . import query as query_mod
from . import report as report_mod


def open_batch(lines, capacity=DEFAULT_CAPACITY, odometer=None):
    """Build the state for a batch of raw lines."""
    odometer = odometer if odometer is not None else Odometer()
    records, reasons = ingest_mod.parse(lines, odometer)
    table = index_mod.build(records, odometer)
    return {
        "capacity": int(capacity),
        "records": records,
        "index": table,
        "cache": Cache(DEFAULT_CAPACITY),
        "odometer": odometer,
        "stats": {
            "seen": len(lines),
            "accepted": len(lines),
            "rejected": 0,
            "reject_reasons": reasons,
            "records": len(records),
            "requests": 0,
            "verified": 0,
            "tampered": 0,
            "missing": 0,
        },
    }


def verify(state, spec, odometer=None):
    """Answer one window; ``{"ok": bool, "reason": str, "rows": [...], "missing": int}``."""
    odometer = state["odometer"]
    result = query_mod.inspect(state["index"], state["cache"], spec, odometer)
    stats = state["stats"]
    stats["requests"] += 1
    if result["ok"]:
        for row in result["rows"]:
            if row["status"] == "ok":
                stats["verified"] += 1
            else:
                stats["tampered"] += 1
    return result


def summary(state):
    """Return the batch summary for a state."""
    return report_mod.summarise(state)


def summary_text(state):
    """Return the rendered batch summary for a state."""
    return report_mod.render(report_mod.summarise(state))