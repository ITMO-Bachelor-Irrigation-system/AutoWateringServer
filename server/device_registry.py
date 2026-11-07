"""Реестр только активных соединений; это не база зарегистрированных устройств."""
from threading import Lock

from models.entities import DeviceOfflineError
from server.device_session import DeviceSession


class DeviceRegistry:
    def __init__(self):
        self._sessions: dict[str, DeviceSession] = {}
        self._lock = Lock()

    def add(self, session: DeviceSession) -> bool:
        with self._lock:
            if session.device_id in self._sessions:
                return False
            self._sessions[session.device_id] = session
            return True

    def remove(self, session: DeviceSession):
        session.deactivate()
        with self._lock:
            if self._sessions.get(session.device_id) is session:
                del self._sessions[session.device_id]

    def get(self, device_id: str) -> DeviceSession:
        with self._lock:
            session = self._sessions.get(device_id)
            if session is None:
                raise DeviceOfflineError("Упс, нет связи с esp32")
            return session

    def ids(self) -> list[str]:
        with self._lock:
            return sorted(self._sessions)
