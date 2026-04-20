"""Thread-safe in-memory log bus for real-time activity streaming."""
from collections import deque
from datetime import datetime, timezone
import threading

_log_queue: deque = deque(maxlen=100)
_log_seq: int = 0
_lock = threading.Lock()


def add_log(message: str) -> None:
    global _log_seq
    with _lock:
        _log_seq += 1
        _log_queue.append({
            "seq": _log_seq,
            "ts": datetime.now(timezone.utc).strftime("%H:%M:%S"),
            "msg": message,
        })


def get_entries(since_seq: int = 0) -> list:
    with _lock:
        return [e for e in _log_queue if e["seq"] > since_seq]
