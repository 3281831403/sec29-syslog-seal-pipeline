"""Window screening and row assembly.

A question names a stream and both ends of an inclusive sequence range.
Screening checks that the three names are present, that the stream is well
formed and that the range does not run backwards.

An accepted window walks the sealed table from the start and keeps the entries
inside the range, then reports how many rows it found.

Every accepted question costs one unit per entry in the stream.
"""

from __future__ import annotations

from . import Odometer
from .ingest import stream_ok

SEQ_MIN, SEQ_MAX = 1, 999999


def screen(spec):
    """Return ``(ok, reason)`` for a question."""
    if not isinstance(spec, dict):
        return False, "shape"
    if not {"stream", "from", "to"} <= set(spec):
        return False, "fields"
    if not stream_ok(spec["stream"]):
        return False, "stream"
    low = spec["from"]
    high = spec["to"]
    if low < 0 or high < low:
        return False, "window"
    return True, ""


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
        return {"ok": True, "reason": "", "rows": cached["rows"], "missing": cached["missing"]}

    table = index["streams"].get(stream)
    rows = []
    if table is not None:
        seqs = table["seqs"]
        for position in range(len(seqs)):
            odometer.tick(1)
            if low <= seqs[position] <= high:
                rows.append(
                    {
                        "seq": seqs[position],
                        "status": table["statuses"][position],
                        "seal": table["seals"][position],
                    }
                )
    cache.hold(key, {"rows": rows, "missing": 0})
    return {"ok": True, "reason": "", "rows": rows, "missing": 0}