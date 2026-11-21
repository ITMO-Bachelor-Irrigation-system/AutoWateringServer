"""Журнал команд и ключи повторных запросов мобильного приложения."""
import json

from database.connection import Database


FIELDS = ("c.command_id,c.plant_id,c.command_type,c.parameters,c.status,"
          "c.sent_at,c.executed_at,c.error_message")


class CommandDAO:
    def __init__(self, database: Database):
        self._database = database

    def create(self, device_id, plant_id, command, request_key=None):
        with self._database.connect() as connection:
            if request_key is not None:
                # Блокируем конкурирующую запись до проверки того же ключа.
                connection.execute("BEGIN IMMEDIATE")
                existing = self._find_request(connection, device_id, request_key)
                if existing is not None:
                    return existing["command_id"], False
            cursor = connection.execute(
                "INSERT INTO device_commands(device_id,plant_id,command_type,parameters) VALUES(?,?,?,?)",
                (device_id, plant_id, command.name, json.dumps({"data": command.data})),
            )
            command_id = cursor.lastrowid
            if request_key is not None:
                connection.execute(
                    "INSERT INTO device_command_requests(device_id,request_key,command_id) VALUES(?,?,?)",
                    (device_id, request_key, command_id)
                )
            return command_id, True

    @staticmethod
    def _find_request(connection, device_id, request_key):
        return connection.execute(
            f"SELECT {FIELDS} FROM device_command_requests r JOIN device_commands c USING(command_id) "
            "WHERE r.device_id=? AND r.request_key=?", (device_id, request_key)
        ).fetchone()

    def find_request(self, device_id, request_key):
        with self._database.connect() as connection:
            row = self._find_request(connection, device_id, request_key)
        return dict(row) if row else None

    def mark_sent(self, command_id, sent_at):
        with self._database.connect() as connection:
            connection.execute(
                "UPDATE device_commands SET status='sent',sent_at=? WHERE command_id=? AND status='created'",
                (sent_at, command_id),
            )

    def mark_unknown(self, command_id, error):
        with self._database.connect() as connection:
            connection.execute(
                "UPDATE device_commands SET status='unknown',error_message=? "
                "WHERE command_id=? AND status='created'", (error, command_id),
            )

    def record_water_result(self, device_id, command_id, result, received_at):
        status = "failed" if result == "failed" else "confirmed"
        with self._database.connect() as connection:
            cursor = connection.execute(
                "UPDATE device_commands SET status=?,sent_at=COALESCE(sent_at,?),executed_at=?,error_message=? "
                "WHERE command_id=? AND device_id=? AND command_type='water' "
                "AND status IN ('created','sent','unknown') AND "
                "(?='failed' OR (?='stopped' AND json_extract(parameters,'$.data')='') "
                "OR (?='started' AND json_extract(parameters,'$.data') IN ('1','2','3')))",
                (status, received_at, received_at if status == "confirmed" else None,
                 "Устройство сообщило об ошибке полива" if status == "failed" else None,
                 command_id, device_id, result, result, result)
            )
            return cursor.rowcount == 1

    def get(self, device_id, command_id):
        with self._database.connect() as connection:
            row = connection.execute(
                f"SELECT {FIELDS} FROM device_commands c WHERE c.device_id=? AND c.command_id=?",
                (device_id, command_id)
            ).fetchone()
        return dict(row) if row else None

    def history(self, device_id):
        with self._database.connect() as connection:
            rows = connection.execute(
                f"SELECT {FIELDS} FROM device_commands c WHERE c.device_id=? ORDER BY c.command_id DESC LIMIT 20",
                (device_id,),
            ).fetchall()
        return [dict(row) for row in rows]
