"""Target dashboard for the sealed syslog pipeline.

Prints the current value of every acceptance target beside its limit.  Run it
from the repository root with the system Python:

    python tools/bench.py
"""

from __future__ import annotations

import hashlib
import gc
import json
import random
import sys
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sealctl import index as index_mod, pipeline  # noqa: E402

GENESIS = "0" * 12

INTAKE_LIMIT = 3549
PACK_SMALL_LIMIT = 4014
PACK_SCALE_LIMIT = 32624
PACK_PEAK_LIMIT = 99967
MIXED_LIMIT = 1339
HOT_LIMIT = 656
SINGLE_LIMIT = 24
SCALE_LIMIT = 2356

BAD_LINES = [
    "edge-01|1|1700000000|4|aaaaaaaaaaaa",
    "edge-01|1|1700000000|4|aaaaaaaaaaaa|pipe|extra",
    "edge-01|1|1700000000|4|aaaaaaaaaaaa|extra|tail|more",
    "EDGE-01|1|1700000000|4|aaaaaaaaaaaa|event",
    "-edge01|1|1700000000|4|aaaaaaaaaaaa|event",
    "edge-01|x9|1700000000|4|aaaaaaaaaaaa|event",
    "edge-01|0|1700000000|4|aaaaaaaaaaaa|event",
    "edge-01|1000000|1700000000|4|aaaaaaaaaaaa|event",
    "edge-01|1|999|4|aaaaaaaaaaaa|event",
    "edge-01|1|17000000000|4|aaaaaaaaaaaa|event",
    "edge-01|1|1700000000|8|aaaaaaaaaaaa|event",
    "edge-01|1|1700000000|-1|aaaaaaaaaaaa|event",
    "edge-01|1|1700000000|4|AAAAAAAAAAAA|event",
    "edge-01|1|1700000000|4|aaaaaaaaaaa|event",
    "edge-01|1|1700000000|4|aaaaaaaaaaaa|",
    "edge-01|1|1700000000|4|aaaaaaaaaaaa|bad tab\there",
    "edge-01|1|1700000000|4|aaaaaaaaaaaa|ctrl\x07here",
    "edge-01|1|1700000000|4|aaaaaaaaaaaa|accent \u00e9",
    "edge-01|1|1700000000|4|aaaaaaaaaaaa|" + "z" * 161,
    "edge-01|1|1700000000|4|aaaaaaaaaaaa|" + "z" * 162,
]


def tag(previous, stream, seq, ts, severity, message):
    text = "|".join([previous, stream, str(seq), str(ts), str(severity), message])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def sequential(streams, per_stream):
    lines = []
    for index, stream in enumerate(streams):
        previous = GENESIS
        for seq in range(1, per_stream + 1):
            ts = 1700000000 + index * 1000 + seq
            severity = seq % 8
            message = "entry %d on %s" % (seq, stream)
            seal = tag(previous, stream, seq, ts, severity, message)
            previous = seal
            lines.append("|".join([stream, str(seq), str(ts), str(severity), seal, message]))
    return lines


def bulk(count, seed=7, streams=None):
    streams = streams or ["edge-%02d" % i for i in range(1, 13)]
    rng = random.Random(seed)
    previous = {}
    seq = {}
    rows = []
    for position in range(count):
        stream = streams[position % len(streams)]
        seq[stream] = seq.get(stream, 0) + 1
        number = seq[stream]
        ts = 1700000000 + (position % 90000)
        severity = (position * 3) % 8
        message = "event %d relayed by %s step %d" % (number, stream, position % 17)
        prev = previous.get(stream, GENESIS)
        seal = tag(prev, stream, number, ts, severity, message)
        previous[stream] = seal
        rows.append("|".join([stream, str(number), str(ts), str(severity), seal, message]))
    rng.shuffle(rows)
    return rows, streams


def windows(streams, rounds, seed=11, span=20, width=9):
    rng = random.Random(seed)
    out = []
    for _ in range(rounds):
        stream = rng.choice(streams)
        low = rng.randint(1, max(1, span - width))
        out.append({"stream": stream, "from": low, "to": min(span, low + rng.randint(3, width))})
    return out


def row(label, value, limit, upper=True):
    good = value <= limit if upper else value >= limit
    mark = "ok  " if good else "FAIL"
    print("%-26s %10s   limit %-10s %s" % (label, value, limit, mark))


def main():
    print("sealed syslog targets")
    print("-" * 62)

    intake_lines = sequential(["edge-%02d" % i for i in range(1, 13)], 40) + BAD_LINES
    intake_state = pipeline.open_batch(intake_lines)
    report = pipeline.summary(intake_state)
    row("intake units (500)", intake_state["odometer"].clicks, INTAKE_LIMIT)
    print("%-26s %10s   limit %-10s %s" % (
        "intake accepted", report.get("accepted", "?"), 480,
        "ok  " if report.get("accepted") == 480 else "FAIL"))
    print("%-26s %10s   limit %-10s %s" % (
        "intake rejected", report.get("rejected", "?"), 20,
        "ok  " if report.get("rejected") == 20 else "FAIL"))
    print("%-26s %10s   reasons %s" % ("refusal reasons", sum(report.get("reject_reasons", {}).values()), report.get("reject_reasons")))

    lines, streams = bulk(240)
    state = pipeline.open_batch(lines)
    state["odometer"].reset()
    mixed = []
    for spec in windows(streams, 120):
        mixed.extend((spec, spec))
    for spec in mixed:
        pipeline.verify(state, spec)
    row("240 window units", state["odometer"].clicks, MIXED_LIMIT)
    row("pack bytes (240)", len(index_mod.pack(state["index"])), PACK_SMALL_LIMIT)
    keys = len(pipeline.summary(state))
    print("%-26s %10s   limit %-10s %s" % ("summary keys", keys, 12, "ok  " if keys == 12 else "FAIL"))

    single_state = pipeline.open_batch(lines)
    single_state["odometer"].reset()
    pipeline.verify(single_state, {"stream": streams[0], "from": 1, "to": 20})
    row("single window units", single_state["odometer"].clicks, SINGLE_LIMIT)

    hot_state = pipeline.open_batch(lines, capacity=8)
    hot_state["odometer"].reset()
    hot_specs = [{"stream": streams[n], "from": 1, "to": 18} for n in range(8)]
    for _ in range(30):
        for spec in hot_specs:
            pipeline.verify(hot_state, spec)
    row("240 hot units", hot_state["odometer"].clicks, HOT_LIMIT)

    large, lstreams = bulk(2000, seed=3, streams=["relay-%03d" % i for i in range(1, 41)])
    big = pipeline.open_batch(large)
    big["odometer"].reset()
    for spec in windows(lstreams, 160, span=50, width=20):
        pipeline.verify(big, spec)
    row("scale window units (160)", big["odometer"].clicks, SCALE_LIMIT)
    pack = index_mod.pack(big["index"])
    row("pack bytes (2000)", len(pack), PACK_SCALE_LIMIT)
    del pack
    gc.collect()
    tracemalloc.start()
    index_mod.pack(big["index"])
    _current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    row("pack peak bytes", peak, PACK_PEAK_LIMIT)

    first = index_mod.pack(pipeline.open_batch(lines)["index"])
    second = index_mod.pack(pipeline.open_batch(lines)["index"])
    row("deterministic pack", int(first == second), 1, upper=False)
    row("deterministic text", int(pipeline.summary_text(state) == pipeline.summary_text(state)), 1, upper=False)

    cold = pipeline.open_batch(lines, capacity=0)
    warm = pipeline.open_batch(lines, capacity=3)
    same = True
    for spec in windows(streams, 20):
        if pipeline.verify(cold, spec)["rows"] != pipeline.verify(warm, spec)["rows"]:
            same = False
            break
    row("cold/warm agree", int(same), 1, upper=False)

    print("-" * 62)
    print("status line:", json.dumps(pipeline.summary(state), sort_keys=True)[:120] + "...")


if __name__ == "__main__":
    main()
