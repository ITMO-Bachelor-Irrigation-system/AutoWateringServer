"""Операции с пользователем для первоначального наполнения БД."""
from database.connection import Database
from models.entities import User


class UserDAO:
    def __init__(self, database: Database):
        self._database = database

    def create(self, email: str, password_hash: str, full_name: str | None) -> int:
        with self._database.connect() as connection:
            cursor = connection.execute(
                "INSERT INTO users (email, password_hash, full_name) VALUES (?, ?, ?)",
                (email, password_hash, full_name),
            )
            return cursor.lastrowid

    def list_all(self) -> list[User]:
        with self._database.connect() as connection:
            rows = connection.execute(
                "SELECT user_id, email, full_name, is_active FROM users ORDER BY user_id"
            ).fetchall()
        return [User(**dict(row)) for row in rows]
