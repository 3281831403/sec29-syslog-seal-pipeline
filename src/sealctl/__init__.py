"""Sealed syslog review pipeline.

Stages exchange plain dicts; these shapes are the frozen contract:

    Record = {"id": int, "stream": str, "seq": int, "ts": int,
              "severity": int, "message": str, "seal": str}
    Row    = {"seq": int, "status": str, "seal": str}
    Spec   = {"stream": str, "from": int, "to": int}

One line is one relayed syslog entry: ``stream|seq|ts|severity|seal|message``.
A sender seals every entry with a twelve digit hex tag over the seal before it
and the canonical text of the entry.  Replaying the chain from the first entry
of a stream decides whether an entry still agrees with what was sealed: the
first entry that disagrees, and every entry after it, reads as ``tampered``.

Every stage charges abstract work units for what it touches.  A caller may hand
in an :class:`Odometer`; without one the stage uses a throw-away counter, so
accounting never survives a call.
"""

from __future__ import annotations

__all__ = ["Odometer", "GENESIS", "STATUSES", "SEVERITIES", "__version__"]

__version__ = "1"

GENESIS = "000000000000"

STATUSES = ("ok", "tampered")

SEVERITIES = (0, 1, 2, 3, 4, 5, 6, 7)


class Odometer:
    """Accumulates abstract work units."""

    __slots__ = ("clicks",)

    def __init__(self):
        self.clicks = 0

    def tick(self, amount=1):
        amount = int(amount)
        if amount > 0:
            self.clicks += amount

    def reset(self):
        self.clicks = 0

    def __repr__(self):  # pragma: no cover - debugging aid
        return "Odometer(clicks=%d)" % self.clicks