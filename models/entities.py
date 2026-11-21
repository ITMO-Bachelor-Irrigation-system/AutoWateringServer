"""Модели используемых таблиц; без SQL и WebSocket."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Command:
    name: str
    data: str
    plant_number: int | None = None


class UnsupportedOperationError(RuntimeError):
    pass


@dataclass(frozen=True)
class User:
    user_id: int
    email: str
    full_name: str | None
    is_active: bool


@dataclass(frozen=True)
class Device:
    device_id: str
    user_id: int
    name: str
    is_active: bool
    last_seen_at: str | None


@dataclass(frozen=True)
class Plant:
    plant_id: int
    device_id: str
    plant_number: int
    name: str
    is_active: bool


@dataclass(frozen=True)
class EnvironmentReading:
    device_id: str
    temperature: float
    humidity: float
    measured_at: str


@dataclass(frozen=True)
class SoilReading:
    plant_id: int
    moisture: float
    measured_at: str


class DeviceOfflineError(RuntimeError):
    pass


class StorageError(RuntimeError):
    pass


class RegistrationError(ValueError):
    pass


class MeasurementError(ValueError):
    pass


class IdempotencyConflictError(ValueError):
    pass
