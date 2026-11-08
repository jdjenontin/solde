"""SEC-2 — brute-force protection for `/auth`.

Two independent limits, both in process memory:

- a **per-IP request rate** across all `/auth` endpoints, so a single source
  can't hammer the (deliberately slow) Argon2 verifier; and
- a **per-account lockout** after consecutive failed logins, which is what
  actually stops a distributed password-guessing run against one email.

In-memory is the right call for a single-process, 5–10 user instance: no Redis,
no schema, and a restart clearing the counters is an acceptable trade. Running
more than one worker would make these per-worker — revisit then.

Counters are touched from uvicorn's threadpool (the endpoints are sync), so
every mutation is under one lock.
"""

import threading
import time
from collections import defaultdict, deque

from app.core.errors import TooManyRequestsError


class FixedWindowLimiter:
    """`limit` events per `window_seconds`, keyed by an arbitrary string."""

    def __init__(self, *, limit: int, window_seconds: int) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str, *, now: float | None = None) -> int | None:
        """Record an event. Returns `None` if allowed, else the seconds the
        caller must wait."""
        moment = time.monotonic() if now is None else now
        with self._lock:
            events = self._events[key]
            cutoff = moment - self.window_seconds
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= self.limit:
                return max(1, int(events[0] + self.window_seconds - moment) + 1)
            events.append(moment)
            return None

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._events.clear()


class LoginLockout:
    """After `max_attempts` consecutive failures for one key, that key is
    locked for `lockout_seconds`. A success clears the record."""

    def __init__(self, *, max_attempts: int, lockout_seconds: int) -> None:
        self.max_attempts = max_attempts
        self.lockout_seconds = lockout_seconds
        self._failures: dict[str, tuple[int, float]] = {}
        self._lock = threading.Lock()

    def retry_after(self, key: str, *, now: float | None = None) -> int | None:
        """Seconds remaining on the lock, or `None` if the key may try again."""
        moment = time.monotonic() if now is None else now
        with self._lock:
            record = self._failures.get(key)
            if record is None:
                return None
            count, last_failure_at = record
            if count < self.max_attempts:
                return None
            remaining = last_failure_at + self.lockout_seconds - moment
            if remaining <= 0:
                # The lock expired: forget it entirely so the next failure
                # starts a fresh count rather than re-locking immediately.
                del self._failures[key]
                return None
            return max(1, int(remaining) + 1)

    def record_failure(self, key: str, *, now: float | None = None) -> None:
        moment = time.monotonic() if now is None else now
        with self._lock:
            count, _ = self._failures.get(key, (0, moment))
            self._failures[key] = (count + 1, moment)

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._failures.clear()


def raise_too_many_requests(retry_after: int, message: str) -> None:
    raise TooManyRequestsError(
        message,
        details={"retry_after_seconds": retry_after},
        headers={"Retry-After": str(retry_after)},
    )
