# SPDX-License-Identifier: GPL-3.0-only
"""Exponential backoff for failed polls (pure Python so it can be unit-tested)."""
from __future__ import annotations


class Backoff:
    def __init__(self, cap_s: float = 60.0):
        self.cap_s = cap_s
        self.delay = 0.0  # 0 = healthy

    @property
    def active(self) -> bool:
        return self.delay > 0

    def fail(self, interval_s: float, retry_after: float | None = None) -> float:
        """Register a failure and return how long to wait before the next try."""
        self.delay = min(self.cap_s, self.delay * 2 if self.delay else interval_s * 2)
        # Never retry earlier than the server asked us to, even beyond the cap.
        return max(self.delay, retry_after or 0.0)

    def success(self) -> None:
        self.delay = 0.0
