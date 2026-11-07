"""Сценарии известного устройства и сохранения показаний через DAO."""
from datetime import datetime, timedelta, timezone

from models.entities import EnvironmentReading, SoilReading, RegistrationError, MeasurementError
from models.ports import DeviceStorage, PlantStorage, ReadingStorage
from protocol.measurements import air, soil


def moscow_now() -> str:
    return datetime.now(timezone(timedelta(hours=3))).isoformat()


class DeviceService:
    def __init__(self, devices: DeviceStorage, plants: PlantStorage, readings: ReadingStorage):
        self._devices = devices
        self._plants = plants
        self._readings = readings

    def register(self, device_id: str) -> None:
        if self._devices.get_active(device_id) is None:
            raise RegistrationError("Сначала заведи устройство и его владельца в БД; они должны быть активны")
        self._devices.touch(device_id, moscow_now())

    def receive(self, device_id: str, command: str, data: str) -> str:
        measured_at = moscow_now()
        self._devices.touch(device_id, measured_at)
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

    def saved_devices(self):
        return self._devices.list_all()

    def history(self, device_id: str) -> tuple[list[dict], list[dict]]:
        return self._readings.environment_history(device_id), self._readings.soil_history(device_id)
