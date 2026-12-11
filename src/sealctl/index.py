"""Sealed stream table.

Entries are folded per stream.  A relay may hand over the same sequence twice;
the first line for that sequence is the one the table keeps.

For each stream the table keeps the sequence numbers in ascending order, the
seals as carried by the lines and one status per entry.  The status is
recomputed by replaying the hash chain from :data:`sealctl.GENESIS` over the
entries sorted by sequence: the first entry whose seal disagrees with the
replayed tag, and every entry after it, reads ``tampered``.  A missing sequence
in the arrival set breaks the chain at the first present successor, so that
successor and its tail are reported tampered as well.

The packed form is a compact, deterministic binary document
(``SSLP`` container, version 1): one header, then per stream the name, the
varint sequence numbers, the six raw bytes of each twelve-hex seal and a
bit-packed tamper flag vector.  It round-trips through :func:`unpack` and
re-packs byte-identically.
"""

from __future__ import annotations

import hashlib

from . import GENESIS, Odometer

PACK_TAG = "sealed-streams/1"
PACK_MAGIC = b"SSLP"
PACK_VERSION = 1


def canonical(record):
    """The exact text a seal covers: ``stream|seq|ts|severity|message``."""
    return "|".join(
        (
            record["stream"],
            str(record["seq"]),
            str(record["ts"]),
            str(record["severity"]),
            record["message"],
        )
    )


def seal_for(previous, record):
    """The twelve digit tag that follows ``previous`` for ``record``."""
    material = previous + "|" + canonical(record)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:12]


def build(records, odometer=None):
    """Fold entries into per stream tables ordered by sequence."""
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
        seqs = []
        seals = []
        statuses = []
        for record in rows:
            odometer.tick(2)
            expected = seal_for(previous, record)
            if not broken and record["seal"] != expected:
                broken = True
            seqs.append(record["seq"])
            seals.append(record["seal"])
            statuses.append("tampered" if broken else "ok")
            previous = expected
        streams[stream] = {"seqs": seqs, "seals": seals, "statuses": statuses}
    return {"streams": streams, "order": sorted(streams)}


# ---------------------------------------------------------------------------
# Compact binary packing
# ---------------------------------------------------------------------------

def _write_varint(out, value):
    value = int(value)
    while value >= 0x80:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)


def _read_varint(data, offset):
    value = 0
    shift = 0
    while True:
        byte = data[offset]
        offset += 1
        value |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return value, offset
        shift += 7


def pack(index):
    """Write the table out as deterministic compact bytes."""
    out = bytearray()
    out += PACK_MAGIC
    out.append(PACK_VERSION)
    order = list(index["order"])
    _write_varint(out, len(order))
    for stream in order:
        table = index["streams"][stream]
        seqs = table["seqs"]
        seals = table["seals"]
        statuses = table["statuses"]
        name = stream.encode("utf-8")
        _write_varint(out, len(name))
        out += name
        _write_varint(out, len(seqs))
        for seq in seqs:
            _write_varint(out, seq)
        for seal in seals:
            out.extend(bytes.fromhex(seal))
        flag_bytes = bytearray((len(statuses) + 7) // 8)
        for position, status in enumerate(statuses):
            if status == "tampered":
                flag_bytes[position >> 3] |= 1 << (position & 7)
        out += flag_bytes
    return bytes(out)


def unpack(data):
    """Rebuild a table from :func:`pack` output."""
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError("packed payload must be bytes")
    data = bytes(data)
    if len(data) < len(PACK_MAGIC) + 1 or data[: len(PACK_MAGIC)] != PACK_MAGIC:
        raise ValueError("unknown stream payload")
    version = data[len(PACK_MAGIC)]
    if version != PACK_VERSION:
        raise ValueError("unsupported stream payload version %d" % version)
    offset = len(PACK_MAGIC) + 1
    stream_count, offset = _read_varint(data, offset)
    streams = {}
    order = []
    for _ in range(stream_count):
        name_len, offset = _read_varint(data, offset)
        stream = data[offset:offset + name_len].decode("utf-8")
        offset += name_len
        count, offset = _read_varint(data, offset)
        seqs = []
        for _ in range(count):
            seq, offset = _read_varint(data, offset)
            seqs.append(seq)
        seals = []
        for _ in range(count):
            raw = data[offset:offset + 6]
            if len(raw) != 6:
                raise ValueError("truncated seal")
            offset += 6
            seals.append(raw.hex())
        flag_len = (count + 7) // 8
        flags = data[offset:offset + flag_len]
        offset += flag_len
        if len(flags) != flag_len:
            raise ValueError("truncated status flags")
        statuses = [
            "tampered" if (flags[i >> 3] >> (i & 7)) & 1 else "ok"
            for i in range(count)
        ]
        if len(seqs) != count or len(seals) != count or len(statuses) != count:
            raise ValueError("ragged stream table")
        streams[stream] = {"seqs": seqs, "seals": seals, "statuses": statuses}
        order.append(stream)
    if offset != len(data):
        raise ValueError("trailing bytes in stream payload")
    return {"streams": streams, "order": order}
