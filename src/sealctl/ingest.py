"""Intake for one export of relayed syslog entries.

A line is six ``|`` separated facts: ``stream|seq|ts|severity|seal|message``.
The stream is three to twenty-four lowercase letters, digits and inner
hyphens (a hyphen may only sit between two alphanumerics); the sequence is a
plain decimal in ``1..999999``; the stamp is ten digits; the severity is one
digit in ``0..7``; the seal is twelve lowercase hex digits; the message is one
to a hundred and sixty printable ASCII characters.

An entry is taken whole or refused under the first rule it broke.  The seven
refusal codes, in rule order, are ``shape``, ``stream``, ``seq``, ``ts``,
``severity``, ``seal`` and ``message``.

Reading a line charges one unit; a line that passes every check charges three
more for the decoded record (four units per accepted line).
"""

from __future__ import annotations

import re

from . import Odometer

STREAM_MIN, STREAM_MAX = 3, 24
MESSAGE_MAX = 160
SEQ_MIN, SEQ_MAX = 1, 999999
TS_DIGITS = 10
SEVERITY_VALUES = frozenset(range(8))

# Lowercase host names only; hyphens are inner separators, never edges and
# never consecutive.  The total length (including hyphens) is checked too.
_STREAM = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_SEQ = re.compile(r"^[0-9]{1,6}$")
_TS = re.compile(r"^[0-9]{10}$")
_SEVERITY = re.compile(r"^[0-9]$")
_SEAL = re.compile(r"^[0-9a-f]{12}$")

REASON_CODES = ("shape", "stream", "seq", "ts", "severity", "seal", "message")


def stream_ok(text):
    """True when ``text`` is a well formed stream name."""
    return (
        isinstance(text, str)
        and STREAM_MIN <= len(text) <= STREAM_MAX
        and bool(_STREAM.fullmatch(text))
    )


def message_ok(text):
    """True when ``text`` is a well formed message body."""
    if not isinstance(text, str) or not (1 <= len(text) <= MESSAGE_MAX):
        return False
    return all(0x20 <= ord(ch) <= 0x7E for ch in text)


def _severity_ok(text):
    return bool(_SEVERITY.fullmatch(text)) and int(text) in SEVERITY_VALUES


def parse(lines, odometer=None):
    """Split raw lines into records; returns ``(records, reasons)``.

    ``reasons`` is a sparse mapping of refusal code to count, populated in the
    order the first broken rule is encountered.
    """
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
        if not _SEQ.fullmatch(seq_text) or not SEQ_MIN <= int(seq_text) <= SEQ_MAX:
            refuse("seq")
            continue
        if not _TS.fullmatch(ts_text):
            refuse("ts")
            continue
        if not _severity_ok(severity_text):
            refuse("severity")
            continue
        if not _SEAL.fullmatch(seal):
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
                "severity": int(severity_text),
                "message": message,
                "seal": seal,
            }
        )
    return records, reasons
