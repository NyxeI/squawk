# SPDX-License-Identifier: GPL-3.0-only
"""Exponential backoff for failed polls (pure Python so it can be unit-tested)."""
from __future__ import annotations

import time


class Backoff:
    def __init__(self, cap_s: float = 60.0):
        self.cap_s = cap_s
        self.delay = 0.0  # 0 = healthy
        self.until = 0.0  # monotonic time before which the next try must not start

    @property
    def active(self) -> bool:
        return self.delay > 0

    def fail(self, interval_s: float, retry_after: float | None = None) -> float:
        """Register a failure and return how long to wait before the next try."""
        self.delay = min(self.cap_s, self.delay * 2 if self.delay else interval_s * 2)
        # Never retry earlier than the server asked us to, even beyond the cap.
        wait = max(self.delay, retry_after or 0.0)
        self.until = time.monotonic() + wait
        return wait

    def success(self) -> None:
        self.delay = 0.0


def quota_interval(interval_s: float, remaining: int | None, reset_s: float | None,
                   reserve: int = 10) -> float:
    """Poll interval that makes a server quota last until its window resets.

    ``reserve`` requests are kept back for searches and flight history. Returns the user's
    interval when the server reports no quota or no reset time."""
    if remaining is None or reset_s is None:
        return interval_s
    usable = remaining - reserve
    if usable <= 0:
        return max(interval_s, reset_s)  # wait for the next window
    return max(interval_s, reset_s / usable)
