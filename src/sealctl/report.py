"""Batch summary.

Eleven fixed keys and nothing else: what was taken, what was refused and why,
how many streams and entries the batch holds, how the answered windows were
judged, how many questions were asked, the miss counter and a version.
"""

from __future__ import annotations

import json
import time


def summarise(state):
    """Collect the counters for a batch."""
    stats = state["stats"]
    index = state["index"]
    store = state["cache"].stats()
    return {
        "accepted": int(stats.get("accepted", 0)),
        "rejected": int(stats.get("rejected", 0)),
        "reject_reasons": dict(stats.get("reject_reasons", {})),
        "streams": len(index["order"]),
        "records": int(stats.get("records", 0)),
        "verified": int(stats.get("verified", 0)),
        "tampered": int(stats.get("tampered", 0)),
        "requests": int(stats.get("requests", 0)),
        "cache_misses": int(store["misses"]),
        "elapsed_ms": round(time.time() % 1000.0, 6),
        "version": "1",
    }


def render(report):
    """Render a summary as text."""
    return json.dumps(report, indent=1)