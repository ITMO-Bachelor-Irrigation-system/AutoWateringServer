"""Сценарии известного устройства и сохранения показаний через DAO."""
from datetime import datetime, timedelta, timezone
import re

from models.entities import EnvironmentReading, SoilReading, RegistrationError, MeasurementError
from models.ports import DeviceStorage, PlantStorage, ReadingStorage, MessageStorage, EventPublisher
from protocol.measurements import air, soil


def moscow_now() -> str:
    return datetime.now(timezone(timedelta(hours=3))).isoformat()


class DeviceService:
    def __init__(self, devices: DeviceStorage, plants: PlantStorage, readings: ReadingStorage,
                 journal: MessageStorage | None = None, events: EventPublisher | None = None, commands=None):
        self._devices = devices
        self._plants = plants
        self._readings = readings
        self._journal = journal
        self._events = events
        self._commands = commands

    def register(self, device_id: str, registration_data: str = "ESP32 connected") -> None:
        if self._devices.get_active(device_id) is None:
            raise RegistrationError("Сначала заведи устройство и его владельца в БД; они должны быть активны")
        received_at = moscow_now()
        self._devices.touch(device_id, received_at)
        if self._journal is not None:
            self._journal.add(device_id, "register", registration_data, received_at)

    def receive(self, device_id: str, command: str, data: str) -> str:
        measured_at = moscow_now()
        self._devices.touch(device_id, measured_at)
        if self._journal is not None:
            self._journal.add(device_id, command, data, measured_at)
        if self._events is not None:
            self._events.publish("device_message", device_id, command=command, data=data)
        if command == "humidity":
            temperature, humidity = air(data)
            reading_id = self._readings.add_environment(
                EnvironmentReading(device_id, temperature, humidity, measured_at)
            )
            return f"Показания воздуха сохранены, env_id={reading_id}"
        if command == "humidityPlant":
            slot, moisture = soil(data)
            plant = self._plants.get_active_slot(device_id, slot)
            if plant is None:
                raise MeasurementError(f"На устройстве {device_id} не заведено активное растение в слоте {slot}")
            reading_id = self._readings.add_soil(SoilReading(plant.plant_id, moisture, measured_at))
            return f"Влажность почвы сохранена, plant_id={plant.plant_id}, reading_id={reading_id}"
        # pong и другие ответы подтверждают связь, но не являются измерениями.
        return "Дата последней связи обновлена"

    def water_result(self, device_id: str, request_id, result: str):
        if (self._commands is None or result not in ("started", "stopped", "failed")
                or not isinstance(request_id, str) or not re.fullmatch(r"[1-9][0-9]{0,18}", request_id)):
            return
        command_id = int(request_id)
        if command_id > 2**63 - 1:
            return
        if self._commands.record_water_result(device_id, command_id, result, moscow_now()):
            if self._events is not None:
                self._events.publish("water_result", device_id, command_id=command_id, result=result)

    def saved_devices(self):
        return self._devices.list_all()

    def history(self, device_id: str) -> tuple[list[dict], list[dict]]:
        return self._readings.environment_history(device_id), self._readings.soil_history(device_id)

    def message_history(self, device_id: str):
        return self._journal.history(device_id) if self._journal is not None else []
