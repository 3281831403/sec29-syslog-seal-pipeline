"""End to end wiring for one syslog export.

``open_batch`` turns raw lines into the state later calls work against;
``verify`` answers one window; ``summary`` and ``summary_text`` expose the batch
summary.  A refused question never reaches the table, the cache or any
counter, so it cannot warm the store or move the summary.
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
    rejected = sum(reasons.values())
    return {
        "capacity": int(capacity),
        "records": records,
        "index": table,
        "cache": Cache(capacity),
        "odometer": odometer,
        "stats": {
            "seen": len(lines),
            "accepted": len(records),
            "rejected": rejected,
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
    odo = odometer if odometer is not None else state["odometer"]
    result = query_mod.inspect(state["index"], state["cache"], spec, odo)
    if not result["ok"]:
        # A refused question is a pure probe: no accounting in batch stats.
        return result
    stats = state["stats"]
    stats["requests"] += 1
    for row in result["rows"]:
        if row["status"] == "ok":
            stats["verified"] += 1
        else:
            stats["tampered"] += 1
    stats["missing"] += int(result["missing"])
    return result


def summary(state):
    """Return the batch summary for a state."""
    return report_mod.summarise(state)


def summary_text(state):
    """Return the rendered batch summary for a state."""
    return report_mod.render(report_mod.summarise(state))
