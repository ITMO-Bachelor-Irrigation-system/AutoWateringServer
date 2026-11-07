"""Журнал отправки; статус sent не означает выполнение команды ESP32."""
import json

from database.connection import Database


class CommandDAO:
    def __init__(self, database: Database):
        self._database = database

    def create(self, device_id, plant_id, command):
        with self._database.connect() as connection:
            cursor = connection.execute(
                "INSERT INTO device_commands(device_id,plant_id,command_type,parameters) VALUES(?,?,?,?)",
                (device_id, plant_id, command.name, json.dumps({"data": command.data})),
            )
            return cursor.lastrowid

    def mark_sent(self, command_id, sent_at):
        with self._database.connect() as connection:
            connection.execute(
                "UPDATE device_commands SET status='sent',sent_at=? WHERE command_id=?",
                (sent_at, command_id),
            )

    def mark_unknown(self, command_id, error):
        with self._database.connect() as connection:
            connection.execute(
                "UPDATE device_commands SET status='unknown',error_message=? WHERE command_id=?",
                (error, command_id),
            )

    def history(self, device_id):
        with self._database.connect() as connection:
            rows = connection.execute(
                "SELECT command_id,plant_id,command_type,parameters,status,sent_at,executed_at,error_message "
                "FROM device_commands WHERE device_id=? ORDER BY command_id DESC LIMIT 20", (device_id,),
            ).fetchall()
        return [dict(row) for row in rows]
