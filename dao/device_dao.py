"""SQL только для devices; владелец проверяется через users."""
from database.connection import Database
from models.entities import Device, RegistrationError


FIELDS = "d.device_id, d.user_id, d.name, d.is_active, d.last_seen_at"


class DeviceDAO:
    def __init__(self, database: Database):
        self._database = database

    def create(self, device_id: str, user_id: int, name: str) -> None:
        with self._database.connect() as connection:
            connection.execute(
                "INSERT INTO devices (device_id, user_id, name) VALUES (?, ?, ?)",
                (device_id, user_id, name),
            )

    def get_active(self, device_id: str) -> Device | None:
        with self._database.connect() as connection:
            row = connection.execute(
                f"SELECT {FIELDS} FROM devices d JOIN users u ON u.user_id = d.user_id "
                "WHERE d.device_id = ? AND d.is_active = 1 AND u.is_active = 1",
                (device_id,),
            ).fetchone()
        return Device(**dict(row)) if row else None

    def touch(self, device_id: str, seen_at: str) -> None:
        with self._database.connect() as connection:
            cursor = connection.execute(
                "UPDATE devices SET last_seen_at = ? WHERE device_id = ? AND is_active = 1 "
                "AND EXISTS (SELECT 1 FROM users WHERE users.user_id = devices.user_id AND users.is_active = 1)",
                (seen_at, device_id),
            )
            if cursor.rowcount != 1:
                raise RegistrationError("Устройство не заведено в БД или устройство/владелец отключены")

    def list_all(self) -> list[Device]:
        with self._database.connect() as connection:
            rows = connection.execute(f"SELECT {FIELDS} FROM devices d ORDER BY d.device_id").fetchall()
        return [Device(**dict(row)) for row in rows]

    def list_owned(self, user_id: int) -> list[Device]:
        with self._database.connect() as connection:
            rows = connection.execute(
                f"SELECT {FIELDS} FROM devices d WHERE d.user_id=? ORDER BY d.device_id", (user_id,)
            ).fetchall()
        return [Device(**dict(row)) for row in rows]

    def get_owned(self, device_id: str, user_id: int) -> Device | None:
        with self._database.connect() as connection:
            row = connection.execute(
                f"SELECT {FIELDS} FROM devices d WHERE d.device_id=? AND d.user_id=?", (device_id, user_id)
            ).fetchone()
        return Device(**dict(row)) if row else None
