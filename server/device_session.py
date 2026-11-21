"""Обмен с одной зарегистрированной ESP32; без SQL."""
import logging
from threading import Lock

from websockets.exceptions import ConnectionClosed

from models.entities import Command, DeviceOfflineError, MeasurementError
from protocol.messages import decode, encode
from services.device_service import DeviceService


class DeviceSession:
    def __init__(self, device_id: str, socket, service: DeviceService):
        self.device_id = device_id
        self._socket = socket
        self._service = service
        self._lock = Lock()
        self._active = True

    def _send(self, text: str):
        with self._lock:
            if not self._active:
                raise DeviceOfflineError("Упс, нет связи с esp32")
            try:
                self._socket.send(text)
            except (ConnectionClosed, OSError) as error:
                self._active = False
                raise DeviceOfflineError("Упс, нет связи с esp32") from error

    def confirm_registration(self):
        self._send(encode("register", "Registered", self.device_id))

    def send_command(self, command: Command, command_id: int):
        request_id = str(command_id) if command.name == "water" else None
        self._send(encode(command.name, command.data, request_id=request_id))

    def ping(self):
        self._send(encode("ping", "Are you alive?"))

    def request_air(self):
        self._send(encode("humidity", ""))

    def request_soil(self, number: int):
        if number not in (1, 2, 3):
            raise ValueError("Номер слота должен быть 1, 2 или 3")
        self._send(encode("humidityPlant", str(number)))

    def receive_messages(self):
        for raw in self._socket:
            message = decode(raw)
            if message["device_id"] != self.device_id:
                raise ValueError("device_id не совпадает с зарегистрированным")
            if message["command"] == "register":
                raise ValueError("Устройство уже зарегистрировано")
            try:
                result = self._service.receive(self.device_id, message["command"], message["data"])
                if message["command"] == "waterResult":
                    self._service.water_result(self.device_id, message.get("request_id"), message["data"])
                logging.info("%s: %s. %s", self.device_id, message["command"], result)
            except MeasurementError as error:
                # Не сохраняем некорректное показание и не теряем соединение.
                logging.warning("%s: показание не сохранено: %s", self.device_id, error)

    def deactivate(self):
        with self._lock:
            self._active = False
