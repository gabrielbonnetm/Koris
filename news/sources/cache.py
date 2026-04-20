import time
from typing import Any, Optional


class _TTLCache:
    def __init__(self):
        self._store: dict[str, tuple[Any, float]] = {}

    def get(self, key: str) -> Optional[Any]:
        entry = self._store.get(key)
        if entry and time.time() < entry[1]:
            return entry[0]
        return None

    def set(self, key: str, value: Any, ttl: int) -> None:
        self._store[key] = (value, time.time() + ttl)

    def clear_expired(self) -> None:
        now = time.time()
        self._store = {k: v for k, v in self._store.items() if now < v[1]}


cache = _TTLCache()
