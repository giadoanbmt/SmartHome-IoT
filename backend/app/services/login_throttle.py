"""In-memory login throttle (sliding window of failed attempts) per client IP and per username.

Single-process only: with several uvicorn workers each would keep its own counters. Checked BEFORE the
Argon2 verification so a flood of attempts cannot be used to burn CPU. A locked username can be used to deny
service to that user for at most `window_s` (accepted trade-off; the IP limit stops one source from locking
many accounts quickly).
"""

import math
import time
from collections import deque

MAX_KEYS = 10_000  # memory bound: expired keys are purged when exceeded, then the oldest are dropped


class LoginThrottle:
    def __init__(self, max_user: int, max_ip: int, window_s: float, clock=time.monotonic) -> None:
        self.max_user, self.max_ip, self.window_s = max_user, max_ip, window_s
        self._clock = clock
        self._users: dict[str, deque[float]] = {}
        self._ips: dict[str, deque[float]] = {}

    @staticmethod
    def _norm(username: str) -> str:
        return username.strip().lower()

    def _prune(self, d: dict[str, deque[float]], key: str, now: float) -> deque[float]:
        q = d.get(key)
        if q is None:
            return deque()
        while q and now - q[0] >= self.window_s:
            q.popleft()
        if not q:
            del d[key]
        return q

    def retry_after(self, ip: str, username: str) -> int | None:
        """Seconds until a new attempt is allowed, or None when not throttled."""
        now = self._clock()
        waits = []
        checks = ((self._users, self._norm(username), self.max_user), (self._ips, ip, self.max_ip))
        for d, key, limit in checks:
            q = self._prune(d, key, now)
            if len(q) >= limit:
                waits.append(self.window_s - (now - q[len(q) - limit]))
        return max(1, math.ceil(max(waits))) if waits else None

    def record_failure(self, ip: str, username: str) -> None:
        now = self._clock()
        for d, key in ((self._users, self._norm(username)), (self._ips, ip)):
            if key not in d and len(d) >= MAX_KEYS:
                self._evict(d, now)
            d.setdefault(key, deque()).append(now)

    def record_success(self, username: str) -> None:
        self._users.pop(self._norm(username), None)

    def reset(self) -> None:
        self._users.clear()
        self._ips.clear()

    def _evict(self, d: dict[str, deque[float]], now: float) -> None:
        for k in [k for k, q in d.items() if not q or now - q[-1] >= self.window_s]:
            del d[k]
        while len(d) >= MAX_KEYS:  # still full of live keys: drop the oldest inserted
            del d[next(iter(d))]
