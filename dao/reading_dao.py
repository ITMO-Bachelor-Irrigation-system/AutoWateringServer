"""Запись и чтение показаний: воздух отдельно от почвы."""
from database.connection import Database
from models.entities import EnvironmentReading, SoilReading


class ReadingDAO:
    def __init__(self, database: Database):
        self._database = database

    def add_environment(self, reading: EnvironmentReading) -> int:
        with self._database.connect() as connection:
            cursor = connection.execute(
                "INSERT INTO environment_readings (device_id, temperature, humidity, measured_at) "
                "VALUES (?, ?, ?, ?)",
                (reading.device_id, reading.temperature, reading.humidity, reading.measured_at),
            )
            return cursor.lastrowid

    def add_soil(self, reading: SoilReading) -> int:
        with self._database.connect() as connection:
            cursor = connection.execute(
                "INSERT INTO soil_readings (plant_id, moisture, measured_at) VALUES (?, ?, ?)",
                (reading.plant_id, reading.moisture, reading.measured_at),
            )
            return cursor.lastrowid

    def environment_history(self, device_id: str) -> list[dict]:
        with self._database.connect() as connection:
            rows = connection.execute(
                "SELECT env_id, temperature, humidity, measured_at FROM environment_readings "
                "WHERE device_id = ? ORDER BY measured_at DESC, env_id DESC LIMIT 20",
                (device_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def soil_history(self, device_id: str) -> list[dict]:
        with self._database.connect() as connection:
            rows = connection.execute(
                "SELECT s.reading_id, s.plant_id, p.plant_number, p.name, s.moisture, s.measured_at "
                "FROM soil_readings s JOIN plants p ON p.plant_id = s.plant_id "
                "WHERE p.device_id = ? ORDER BY s.measured_at DESC, s.reading_id DESC LIMIT 20",
                (device_id,),
            ).fetchall()
        return [dict(row) for row in rows]
