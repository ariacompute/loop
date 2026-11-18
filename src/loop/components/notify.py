"""Notification dispatch with channel Kind extension point (GC-13 / INT-04)."""

from __future__ import annotations

from typing import Iterable

from ..contracts.storage import InMemoryNotifier, Notifier


class NotifyHub:
    """Dispatches to registered channels via the Notifier SPI (mock by default)."""

    def __init__(self, notifier: Notifier | None = None, *, kinds: Iterable[str] = ()) -> None:
        self.notifier: Notifier = notifier or InMemoryNotifier()
        self.kinds = set(kinds)

    def register_kind(self, kind: str) -> None:
        self.kinds.add(kind)

    def publish(self, channel: str, message: str) -> bool:
        if channel not in self.kinds:
            return False
        return self.notifier.send(channel, message)

    def delivered(self) -> tuple[str, ...]:
        return self.notifier.delivered()
