"""Bounded store for answered windows.

A window is named by the stream and the low end of the range, so an answer is
reused for later questions on the same stream.  The store keeps the most recent
answers and retires the oldest one when it is full.

A taken answer is the stored one, which saves a copy on the hot path.
"""

from __future__ import annotations

from collections import OrderedDict

DEFAULT_CAPACITY = 4


class Cache:
    """A small key/value store with a resident cap."""

    def __init__(self, capacity=DEFAULT_CAPACITY):
        self.capacity = int(capacity)
        self._data = OrderedDict()
        self.hits = 0
        self.misses = 0

    def take(self, key):
        key = (key[0], key[1])
        if key in self._data:
            self.hits += 1
            self._data.move_to_end(key)
            return self._data[key]
        self.misses += 1
        return None

    def hold(self, key, value):
        if self.capacity <= 0:
            return
        key = (key[0], key[1])
        if len(self._data) > self.capacity:
            self._data.popitem(last=False)
        self._data[key] = value
        self._data.move_to_end(key)

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return list(self._data)