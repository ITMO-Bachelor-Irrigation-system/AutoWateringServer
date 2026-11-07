"""Соединения и транзакции SQLite. Одно соединение на операцию DAO."""
from contextlib import contextmanager
from pathlib import Path
import sqlite3

from models.entities import StorageError


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path).resolve()

    @contextmanager
    def connect(self):
        connection = None
        try:
            connection = sqlite3.connect(self.path, timeout=5)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            with connection:
                yield connection
        except sqlite3.Error as error:
            raise StorageError(f"Ошибка SQLite: {error}") from error
        finally:
            if connection is not None:
                connection.close()

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(devices)")}
            if columns and not {"device_id", "user_id", "name", "last_seen_at"} <= columns:
                raise StorageError("Это старая упрощённая БД. Используй новый файл из новой папки проекта.")
            connection.execute("SELECT json_valid('{}')")
            schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
            # Создание структуры атомарно; рабочие запросы находятся в DAO.
            connection.executescript("BEGIN;\n" + schema + "\nCOMMIT;")
