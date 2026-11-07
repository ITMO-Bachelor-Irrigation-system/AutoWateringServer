"""Общий журнал входящих сообщений, дополнительно к таблицам измерений."""
from database.connection import Database


class MessageDAO:
    def __init__(self, database: Database):
        self._database = database

    def add(self, device_id, command, data, received_at):
        with self._database.connect() as connection:
            cursor = connection.execute(
                "INSERT INTO device_messages(device_id,command,data,received_at) VALUES(?,?,?,?)",
                (device_id, command, data, received_at),
            )
            return cursor.lastrowid

    def history(self, device_id):
        with self._database.connect() as connection:
            rows = connection.execute(
                "SELECT message_id,command,data,received_at FROM device_messages "
                "WHERE device_id=? ORDER BY message_id DESC LIMIT 20", (device_id,),
            ).fetchall()
        return [dict(row) for row in rows]
