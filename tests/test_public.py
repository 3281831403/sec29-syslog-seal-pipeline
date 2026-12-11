"""Public smoke tests for the sealed syslog pipeline.

Five checks: the batch summary shape, intake refusal, an untouched window, a
rewritten entry, and agreement between a cold and a warmed batch.
"""

from __future__ import annotations

import hashlib

from sealctl import pipeline

GENESIS = "0" * 12

SUMMARY_KEYS = {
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
}


def tag(previous, stream, seq, ts, severity, message):
    text = "|".join([previous, stream, str(seq), str(ts), str(severity), message])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


class Feed:
    """Builds sealed lines for one relay, keeping the chain per stream."""

    def __init__(self):
        self._previous = {}
        self.lines = []

    def add(self, stream, seq, message, severity=4, ts=1700000000):
        previous = self._previous.get(stream, GENESIS)
        seal = tag(previous, stream, seq, ts, severity, message)
        self._previous[stream] = seal
        self.lines.append(
            "|".join([stream, str(seq), str(ts), str(severity), seal, message])
        )
        return seal

    def rewrite(self, position, message):
        parts = self.lines[position].split("|")
        parts[5] = message
        self.lines[position] = "|".join(parts)


def feed_of(stream, count, prefix="entry"):
    feed = Feed()
    seals = []
    for seq in range(1, count + 1):
        seals.append(feed.add(stream, seq, "%s %d" % (prefix, seq)))
    return feed, seals


def test_batch_summary_shape():
    feed, _ = feed_of("edge-a", 6)
    state = pipeline.open_batch(feed.lines)
    report = pipeline.summary(state)
    assert set(report) == SUMMARY_KEYS
    assert report["accepted"] == 6
    assert report["rejected"] == 0
    assert report["streams"] == 1
    assert report["records"] == 6
    assert report["version"] == "1"


def test_intake_refuses_control_character():
    feed, _ = feed_of("edge-a", 2)
    lines = feed.lines + ["edge-a|3|1700000002|4|aaaaaaaaaaaa|bad\tbody"]
    state = pipeline.open_batch(lines)
    assert state["stats"]["accepted"] == 2
    assert state["stats"]["rejected"] == 1
    assert state["stats"]["reject_reasons"] == {"message": 1}


def test_untouched_window_reads_ok():
    feed, seals = feed_of("edge-b", 10)
    state = pipeline.open_batch(feed.lines)
    result = pipeline.verify(state, {"stream": "edge-b", "from": 3, "to": 7})
    assert result["ok"] is True
    assert [row["seq"] for row in result["rows"]] == [3, 4, 5, 6, 7]
    assert [row["status"] for row in result["rows"]] == ["ok"] * 5
    assert result["rows"][0]["seal"] == seals[2]
    assert result["missing"] == 0


def test_rewritten_entry_poisons_the_tail():
    feed, _ = feed_of("edge-c", 8)
    feed.rewrite(4, "rewritten five")
    state = pipeline.open_batch(feed.lines)
    result = pipeline.verify(state, {"stream": "edge-c", "from": 1, "to": 8})
    assert [row["status"] for row in result["rows"]] == ["ok"] * 4 + ["tampered"] * 4


def test_cold_and_warm_batches_agree():
    feed = Feed()
    for seq in range(1, 13):
        feed.add("edge-d", seq, "entry %d" % seq, ts=1700000100)
        feed.add("edge-e", seq, "entry %d" % seq, ts=1700000200)
    cold = pipeline.open_batch(feed.lines, capacity=0)
    warm = pipeline.open_batch(feed.lines, capacity=3)
    windows = [
        {"stream": "edge-d", "from": 1, "to": 6},
        {"stream": "edge-e", "from": 4, "to": 12},
        {"stream": "edge-d", "from": 8, "to": 12},
    ]
    for spec in windows:
        expected = pipeline.verify(cold, spec)
        once = pipeline.verify(warm, spec)
        twice = pipeline.verify(warm, spec)
        assert [row["status"] for row in expected["rows"]] == ["ok"] * len(expected["rows"])
        assert once["rows"] == expected["rows"]
        assert twice["rows"] == expected["rows"]
        assert twice["missing"] == expected["missing"]