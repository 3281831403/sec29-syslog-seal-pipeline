"""Bounded store for answered windows.

A window is named by the full ``(stream, from, to)`` triple; an answer is
reused for later questions on exactly that range.  The store keeps the most
recent answers and retires the least recently used one when the cap is full.
Capacity ``0`` disables retention entirely, so every question is replayed.

The store owns its hit/miss counters; callers never mutate a stored answer
through the object returned by :meth:`take` (the query layer hands out
copies).
"""

from __future__ import annotations

from collections import OrderedDict

DEFAULT_CAPACITY = 4


class Cache:
    """A small key/value store with a resident cap."""

    __slots__ = ("capacity", "_data", "hits", "misses")

    def __init__(self, capacity=DEFAULT_CAPACITY):
        self.capacity = max(0, int(capacity))
        self._data = OrderedDict()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def _key(key):
        return (key[0], key[1], key[2])

    def take(self, key):
        key = self._key(key)
        stored = self._data.get(key)
        if stored is not None:
            self.hits += 1
            self._data.move_to_end(key)
            return stored
        self.misses += 1
        return None

    def hold(self, key, value):
        if self.capacity <= 0:
            return
        key = self._key(key)
        if key in self._data:
            self._data[key] = value
            self._data.move_to_end(key)
            return
        self._data[key] = value
        self._data.move_to_end(key)
        while len(self._data) > self.capacity:
            self._data.popitem(last=False)

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return list(self._data)
