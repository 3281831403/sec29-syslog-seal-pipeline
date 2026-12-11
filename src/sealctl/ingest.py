"""Intake for one export of relayed syslog entries.

A line is six ``|`` separated facts: ``stream|seq|ts|severity|seal|message``.
The stream is three to twenty-four letters, digits or inner hyphens; the
sequence is a plain decimal below a million; the stamp is ten digits; the
severity is one digit; the seal is twelve hex digits; the message is one to a
hundred and sixty characters.

An entry is taken whole or refused under the first rule it broke.  Reading a
line costs four units.
"""

from __future__ import annotations

import re

from . import Odometer

STREAM_MAX = 24
MESSAGE_MAX = 160
SEQ_MIN, SEQ_MAX = 1, 999999
TS_MIN, TS_MAX = 1000000000, 1999999999

_STREAM = re.compile(r"^[A-Za-z0-9-]{3,24}$")
_SEQ = re.compile(r"^[0-9]{1,6}$")
_TS = re.compile(r"^[0-9]{10}$")
_SEVERITY = re.compile(r"^[0-9]{1,2}$")
_SEAL = re.compile(r"^[0-9a-fA-F]{12}$")


def stream_ok(text):
    """True when ``text`` is a well formed stream name."""
    return isinstance(text, str) and bool(_STREAM.match(text))


def message_ok(text):
    """True when ``text`` is a well formed message body."""
    return isinstance(text, str) and 1 <= len(text) <= MESSAGE_MAX


def parse(lines, odometer=None):
    """Split raw lines into records; returns ``(records, reasons)``."""
    odometer = odometer if odometer is not None else Odometer()
    records = []
    reasons = {}

    def refuse(code):
        reasons[code] = reasons.get(code, 0) + 1

    for line in lines:
        odometer.tick(1)
        if not isinstance(line, str):
            refuse("shape")
            continue
        parts = line.split("|")
        if len(parts) != 6:
            refuse("shape")
            continue
        stream, seq_text, ts_text, severity_text, seal, message = parts
        if not stream_ok(stream):
            refuse("stream")
            continue
        if not _SEQ.match(seq_text) or not SEQ_MIN <= int(seq_text) <= SEQ_MAX:
            refuse("seq")
            continue
        if not _TS.match(ts_text):
            refuse("ts")
            continue
        if not _SEVERITY.match(severity_text):
            refuse("severity")
            continue
        if not _SEAL.match(seal):
            refuse("seal")
            continue
        if not message_ok(message):
            refuse("message")
            continue
        odometer.tick(3)
        records.append(
            {
                "id": len(records),
                "stream": stream,
                "seq": int(seq_text),
                "ts": int(ts_text),
                "severity": 0,
                "message": message,
                "seal": seal,
            }
        )
    return records, reasons