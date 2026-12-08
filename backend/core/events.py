"""Event bus trong tiến trình (pub/sub asyncio).

Sự kiện: ``game_synced`` → xếp việc phân tích; ``game_analyzed`` → cập nhật chỉ số, hồ sơ, digest;
``task_done`` → cập nhật kế hoạch và Elo puzzle. Lỗi của một subscriber không chặn các subscriber khác.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

log = logging.getLogger(__name__)

Subscriber = Callable[[dict[str, Any]], Awaitable[None]]


class EventBus:
    def __init__(self) -> None:
        self._subs: dict[str, list[Subscriber]] = defaultdict(list)

    def subscribe(self, event: str, handler: Subscriber) -> None:
        self._subs[event].append(handler)

    async def publish(self, event: str, data: dict[str, Any]) -> None:
        for handler in list(self._subs.get(event, [])):
            try:
                await handler(data)
            except Exception:
                log.exception("event_handler_failed", extra={"event_name": event})
