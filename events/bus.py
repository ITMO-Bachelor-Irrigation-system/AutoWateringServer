"""Подписчики получают события сервера в потоке, опубликовавшем событие."""
from datetime import datetime, timedelta, timezone
import logging
from threading import Lock
from typing import Callable


class EventBus:
    def __init__(self):
        self._subscribers: list[Callable[[dict], None]] = []
        self._lock = Lock()

    def subscribe(self, callback: Callable[[dict], None]):
        with self._lock:
            self._subscribers.append(callback)

    def publish(self, kind: str, device_id: str, **details):
        event = {"event": kind, "device_id": device_id,
                 "time": datetime.now(timezone(timedelta(hours=3))).isoformat(), **details}
        with self._lock:
            subscribers = tuple(self._subscribers)
        for callback in subscribers:
            try:
                callback(dict(event))
            except Exception:
                logging.exception("Ошибка подписчика событий")
