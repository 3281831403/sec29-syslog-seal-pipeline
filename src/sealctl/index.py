"""Sealed stream table.

Entries are folded per stream.  A relay may hand over the same sequence twice;
the first line for that sequence is the one the table keeps.

For each stream the table keeps the sequence numbers in order, the seals as they
arrived and one status per entry.  The status is recomputed by replaying the
chain from :data:`sealctl.GENESIS`: an entry whose seal disagrees with the
replayed tag, and every entry after it, reads ``tampered``.

The packed form is a JSON document carrying the three arrays per stream.
"""

from __future__ import annotations

import hashlib
import json
import time

from . import GENESIS, Odometer

PACK_TAG = "sealed-streams/1"


def canonical(record):
    """The exact text a seal covers."""
    return "|".join(
        (
            record["stream"],
            str(record["seq"]),
            str(record["ts"]),
            str(record["severity"]),
        )
    )


def seal_for(previous, record):
    """The twelve digit tag that follows ``previous`` for ``record``."""
    material = previous + "|" + canonical(record)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:12]


def build(records, odometer=None):
    """Fold entries into per stream tables."""
    odometer = odometer if odometer is not None else Odometer()
    latest = {}
    for record in records:
        odometer.tick(1)
        latest.setdefault((record["stream"], record["seq"]), record)

    grouped = {}
    for (stream, _seq), record in latest.items():
        grouped.setdefault(stream, []).append(record)

    streams = {}
    for stream in sorted(grouped):
        rows = sorted(grouped[stream], key=lambda row: row["seq"])
        previous = GENESIS
        broken = False
        table = {"seqs": [], "seals": [], "statuses": []}
        for record in rows:
            odometer.tick(3)
            expected = seal_for(previous, record)
            if record["seal"] != expected:
                broken = True
            table["seqs"].append(record["seq"])
            table["seals"].append(record["seal"])
            table["statuses"].append("tampered" if broken else "ok")
            previous = expected
        streams[stream] = table
    return {"streams": streams, "order": sorted(streams)}


def pack(index):
    """Write the table out as bytes."""
    payload = {
        "k": PACK_TAG,
        "s": [
            [
                stream,
                index["streams"][stream]["seqs"],
                index["streams"][stream]["seals"],
                index["streams"][stream]["statuses"],
            ]
            for stream in index["order"]
        ],
        "t": round(time.time(), 6),
    }
    return json.dumps(payload, indent=1).encode("utf-8")


def unpack(data):
    """Rebuild a table from :func:`pack` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("k") != PACK_TAG:
        raise ValueError("unknown stream payload")
    streams = {}
    order = []
    for stream, seqs, seals, statuses in payload["s"]:
        if len(seqs) != len(seals) or len(seqs) != len(statuses):
            raise ValueError("ragged stream table")
        streams[stream] = {
            "seqs": list(seqs),
            "seals": list(seals),
            "statuses": list(statuses),
        }
        order.append(stream)
    return {"streams": streams, "order": sorted(order)}