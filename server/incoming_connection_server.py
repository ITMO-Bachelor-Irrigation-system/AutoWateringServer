"""Приём, регистрация и жизненный цикл подключений. Обмен делегируется сессии."""
import logging
from threading import Lock, Thread, current_thread

from websockets.exceptions import ConnectionClosed
from websockets.sync.server import serve

from models.entities import DeviceOfflineError, StorageError
from protocol.messages import decode
from server.device_registry import DeviceRegistry
from server.device_session import DeviceSession
from services.device_service import DeviceService


class IncomingConnectionServer:
    def __init__(self, devices: DeviceRegistry, service: DeviceService, auth, events=None):
        self._devices = devices
        self._service = service
        self._auth = auth
        self._registration_lock = Lock()
        self._events = events
        self._sockets = set()
        self._handlers = set()
        self._lock = Lock()
        self._stopping = False
        self._server = None
        self._listener = None

    def start(self, host: str = "127.0.0.1", port: int = 8765, tls=None) -> int:
        self._server = serve(
            self._handle_connection, host, port, ssl=tls, compression=None,
            max_size=16384, open_timeout=10, close_timeout=3,
            ping_interval=20, ping_timeout=20,
        )
        self._listener = Thread(target=self._server.serve_forever, name="listener")
        self._listener.start()
        return self._server.socket.getsockname()[1]

    def _handle_connection(self, socket):
        with self._lock:
            accepted = not self._stopping
            if accepted:
                self._sockets.add(socket)
                self._handlers.add(current_thread())
        if not accepted:
            socket.close(code=1001, reason="Server stopping")
            return

        session = None
        registered = False
        try:
            message = decode(socket.recv(timeout=10))
            if message["command"] != "register":
                raise ValueError("Первой командой должна быть register")
            device_id = message["device_id"]
            self._auth.verify_device(device_id, message.get("token"))
            session = DeviceSession(device_id, socket, self._service)
            with self._registration_lock:
                if device_id in self._devices.ids():
                    raise ValueError("Этот device_id уже подключён")
                self._service.register(device_id, message["data"])
                session.confirm_registration()
                self._devices.add(session)
                registered = True
            if self._events is not None:
                self._events.publish("device_connected", session.device_id)
            logging.info("%s: подключено; поток %s", session.device_id, current_thread().name)
            session.receive_messages()
        except (ValueError, TimeoutError) as error:
            logging.warning("Ошибка протокола: %s", error)
            reason = str(error).encode("utf-8")[:120].decode("utf-8", "ignore")
            socket.close(code=1008, reason=reason)
        except StorageError as error:
            logging.error("Сохранение в БД не выполнено: %s", error)
            socket.close(code=1011, reason="Database error")
        except (ConnectionClosed, OSError, DeviceOfflineError):
            pass
        finally:
            if registered:
                self._devices.remove(session)
                if self._events is not None:
                    self._events.publish("device_disconnected", session.device_id)
                logging.info("%s: отключено", session.device_id)
            with self._lock:
                self._sockets.discard(socket)
                self._handlers.discard(current_thread())

    def stop(self):
        with self._lock:
            self._stopping = True
        if self._server is not None:
            self._server.shutdown()
        if self._listener is not None:
            self._listener.join()
        with self._lock:
            sockets = tuple(self._sockets)
            handlers = tuple(self._handlers)
        for socket in sockets:
            socket.close(code=1001, reason="Server stopping")
        for handler in handlers:
            handler.join()
