"""Поиск растения по устройству и локальному номеру слота ESP32."""
from database.connection import Database
from models.entities import Plant


class PlantDAO:
    def __init__(self, database: Database):
        self._database = database

    def create(self, device_id: str, number: int, name: str) -> int:
        with self._database.connect() as connection:
            cursor = connection.execute(
                "INSERT INTO plants (device_id, plant_number, name) VALUES (?, ?, ?)",
                (device_id, number, name),
            )
            return cursor.lastrowid

    def get_active_slot(self, device_id: str, number: int) -> Plant | None:
        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT plant_id, device_id, plant_number, name, is_active FROM plants "
                "WHERE device_id = ? AND plant_number = ? AND is_active = 1",
                (device_id, number),
            ).fetchone()
        return Plant(**dict(row)) if row else None
