"""Window screening and row assembly.

A question names exactly the three fields ``stream``, ``from`` and ``to``: a
well formed stream name and two plain integer sequence bounds inside
``1..999999`` with ``from <= to``.  Anything else is refused before it touches
the table, the cache or the odometer, so a rejected question is a pure
non-event.

An accepted window uses the per-stream sequence index (sorted) to locate the
inclusive range with binary search and assembles only the rows inside it.
``missing`` is the exact number of sequence numbers in the interval that the
table does not hold for that stream.

Accounting: every accepted question costs one unit; each assembled row on a
cache miss costs one more unit.  A cache hit answers from the stored result and
therefore costs only the question unit.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right

from . import Odometer
from .ingest import SEQ_MAX, SEQ_MIN, stream_ok

SPEC_FIELDS = frozenset(("stream", "from", "to"))


def screen(spec):
    """Return ``(ok, reason)`` for a question."""
    if not isinstance(spec, dict):
        return False, "shape"
    if frozenset(spec.keys()) != SPEC_FIELDS:
        return False, "fields"
    stream = spec["stream"]
    if not stream_ok(stream):
        return False, "stream"
    low = spec["from"]
    high = spec["to"]
    # bool is a subclass of int but never a plain sequence bound.
    if isinstance(low, bool) or isinstance(high, bool):
        return False, "window"
    if not isinstance(low, int) or not isinstance(high, int):
        return False, "window"
    if low < SEQ_MIN or high > SEQ_MAX or low > high:
        return False, "window"
    return True, ""


def _copy_rows(rows):
    return [{"seq": row["seq"], "status": row["status"], "seal": row["seal"]}
            for row in rows]


def inspect(index, cache, spec, odometer=None):
    """Answer one question; returns ``{"ok", "reason", "rows", "missing"}``."""
    odometer = odometer if odometer is not None else Odometer()
    good, reason = screen(spec)
    if not good:
        return {"ok": False, "reason": reason, "rows": [], "missing": 0}

    stream = spec["stream"]
    low = spec["from"]
    high = spec["to"]
    odometer.tick(1)

    key = (stream, low, high)
    cached = cache.take(key)
    if cached is not None:
        return {
            "ok": True,
            "reason": "",
            "rows": _copy_rows(cached["rows"]),
            "missing": cached["missing"],
        }

    interval_size = high - low + 1
    table = index["streams"].get(stream)
    rows = []
    present = 0
    if table is not None:
        seqs = table["seqs"]
        left = bisect_left(seqs, low)
        right = bisect_right(seqs, high)
        present = right - left
        for position in range(left, right):
            odometer.tick(1)
            rows.append(
                {
                    "seq": seqs[position],
                    "status": table["statuses"][position],
                    "seal": table["seals"][position],
                }
            )
    missing = interval_size - present
    cache.hold(key, {"rows": rows, "missing": missing})
    return {"ok": True, "reason": "", "rows": _copy_rows(rows), "missing": missing}
