"""Данные для аутентификации владельцев и устройств."""
from database.connection import Database


class AuthDAO:
    def __init__(self, database: Database):
        self._database = database

    def create_owner(self, email: str, password_hash: str) -> int | None:
        with self._database.connect() as connection:
            cursor = connection.execute(
                "INSERT INTO users(email,password_hash) VALUES(?,?) "
                "ON CONFLICT(email) DO NOTHING", (email, password_hash)
            )
            return cursor.lastrowid if cursor.rowcount == 1 else None

    def owner_credentials(self, email: str):
        with self._database.connect() as connection:
            return connection.execute(
                "SELECT user_id, password_hash FROM users WHERE email=? AND is_active=1", (email,)
            ).fetchone()

    def add_session(self, digest: str, user_id: int, now: int, expires_at: int):
        with self._database.connect() as connection:
            connection.execute("DELETE FROM api_sessions WHERE expires_at <= ?", (now,))
            connection.execute(
                "INSERT INTO api_sessions(token_digest,user_id,expires_at) VALUES(?,?,?)",
                (digest, user_id, expires_at)
            )

    def session_owner(self, digest: str, now: int) -> int | None:
        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT u.user_id FROM api_sessions s JOIN users u USING(user_id) "
                "WHERE s.token_digest=? AND s.expires_at>? AND u.is_active=1", (digest, now)
            ).fetchone()
        return row["user_id"] if row else None

    def set_device_digest(self, device_id: str, digest: str):
        with self._database.connect() as connection:
            connection.execute(
                "INSERT INTO device_credentials(device_id,token_digest) VALUES(?,?) "
                "ON CONFLICT(device_id) DO UPDATE SET token_digest=excluded.token_digest",
                (device_id, digest)
            )

    def device_digest(self, device_id: str) -> str | None:
        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT token_digest FROM device_credentials WHERE device_id=?", (device_id,)
            ).fetchone()
        return row["token_digest"] if row else None
