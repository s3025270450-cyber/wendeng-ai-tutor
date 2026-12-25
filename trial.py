"""One temporary invitation to one isolated demonstration classroom."""

import secrets
import time
from collections import deque
from contextvars import ContextVar
from threading import Lock

# async tasks and Starlette threadpool calls inherit the requesting classroom.
guest = ContextVar("guest", default=None)


class Trial:
    def __init__(self, host, code, lifetime=7200, limit=60):
        self.host = host
        self.code = code
        self.guest_code = ""
        self.lifetime = lifetime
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
        candidate = code.strip().encode()
        owner = secrets.compare_digest(self.code.encode(), candidate)
        visitor = secrets.compare_digest(self.guest_code.encode(), candidate)
        if not owner and not (self.guest_code and visitor):
            self.failures.append(now)
            return False
        return True

    def reserve(self):
        with self.lock:
            if self.remaining <= 0 or time.monotonic() >= self.end:
                return False
            self.remaining -= 1
            return True


active: Trial | None = None


def charge():
    if active is None:
        return True
    return active.reserve()
