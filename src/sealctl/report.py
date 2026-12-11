"""Batch summary.

Exactly twelve fixed keys and nothing else: what was taken, what was refused
and why, how many streams and entries the batch holds, how the answered
windows were judged (ok rows, tampered rows and missing sequence numbers),
how many questions were accepted, the cache hit/miss counters and the schema
version.  Rendering is canonical and time-free, so two identical batches
produce byte-identical summary text.
"""

from __future__ import annotations

import json

REPORT_KEYS = (
    "accepted",
    "rejected",
    "reject_reasons",
    "streams",
    "records",
    "verified",
    "tampered",
    "missing",
    "requests",
    "cache_hits",
    "cache_misses",
    "version",
)

VERSION = "1"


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
        "missing": int(stats.get("missing", 0)),
        "requests": int(stats.get("requests", 0)),
        "cache_hits": int(store["hits"]),
        "cache_misses": int(store["misses"]),
        "version": VERSION,
    }


def render(report):
    """Render a summary as deterministic JSON text."""
    return json.dumps(report, indent=1, sort_keys=True, ensure_ascii=False)
