"""One temporary invitation to one isolated demonstration classroom."""

import secrets
import time
from collections import deque
from threading import Lock


class Trial:
    def __init__(self, host, code, lifetime=7200, limit=60):
        self.host = host
        self.code = code
        self.end = time.monotonic() + lifetime
        self.remaining = limit
        self.failures = deque()
        self.lock = Lock()

    def login(self, code):
        now = time.monotonic()
        while self.failures and self.failures[0] < now - 60:
            self.failures.popleft()
        if len(self.failures) >= 12:
            return False
        if not secrets.compare_digest(self.code.encode(), code.strip().encode()):
            self.failures.append(now)
            return False
        return True


active: Trial | None = None


def charge():
    if active is None:
        return True
    with active.lock:
        if active.remaining <= 0 or time.monotonic() >= active.end:
            return False
        active.remaining -= 1
        return True
