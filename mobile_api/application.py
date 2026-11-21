"""Маршруты и правила доступа мобильного приложения."""
from dataclasses import asdict
import re
from urllib.parse import unquote, urlsplit

from commands.plants import PlantCommands
from commands.schedules import ScheduleCommands
from commands.sensors import SensorCommands
from commands.watering import WateringCommands
from models.entities import DeviceOfflineError, IdempotencyConflictError, StorageError
from services.auth_service import SESSION_SECONDS


class ApiError(Exception):
    def __init__(self, status, code):
        self.status = status
        self.code = code


COMMANDS = {
    "ping": ((), SensorCommands.ping),
    "air": ((), SensorCommands.air),
    "soil": (("plant_number",), SensorCommands.soil),
    "add": (("plant_number",), PlantCommands.add),
    "mode": (("plant_number", "mode"), PlantCommands.mode),
    "humidity": (("plant_number", "percent"), PlantCommands.minimum_humidity),
    "max-time": (("plant_number", "value"), PlantCommands.maximum_watering_time),
    "water": (("plant_number",), WateringCommands.start),
    "stop": ((), WateringCommands.stop_all),
    "schedule": (("plant_number", "schedules"), ScheduleCommands.replace),
    "clear-schedules": (("plant_number",), ScheduleCommands.clear),
}


class MobileAPI:
    def __init__(self, auth, devices, registry, service, dispatcher, commands):
        self._auth = auth
        self._devices = devices
        self._registry = registry
        self._service = service
        self._dispatcher = dispatcher
        self._commands = commands

    def handle(self, method, target, headers, read_json):
        try:
            parts = [unquote(part, errors="strict") for part in urlsplit(target).path.split("/")]
        except ValueError as error:
            raise ApiError(400, "invalid_path") from error
        if method == "POST" and parts in (["", "login"], ["", "auth", "login"]):
            return self._login(read_json())
        if method == "POST" and parts == ["", "auth", "register"]:
            return self._register(read_json())

        user_id = self._owner(headers.get("Authorization", ""))
        if method == "GET" and parts == ["", "devices"]:
            online = set(self._registry.ids())
            return 200, {"devices": [
                {**asdict(device), "is_active": bool(device.is_active),
                 "online": bool(device.is_active and device.device_id in online)}
                for device in self._devices.list_owned(user_id)
            ]}
        if len(parts) < 4 or parts[:2] != ["", "devices"] or not 1 <= len(parts[2]) <= 100:
            raise ApiError(404, "not_found")
        device_id = parts[2]
        device = self._devices.get_owned(device_id, user_id)
        if device is None:
            raise ApiError(404, "not_found")
        if method == "GET" and parts[3:] == ["readings"]:
            air, soil = self._service.history(device_id)
            return 200, {"air": air, "soil": soil}
        if method == "POST" and parts[3:] == ["commands"]:
            key = headers.get("Idempotency-Key", "")
            if not re.fullmatch(r"[A-Za-z0-9._~-]{1,128}", key):
                raise ApiError(400, "invalid_idempotency_key")
            return self._send(device, key, read_json())
        if (method == "GET" and len(parts) == 5 and parts[3] == "commands"
                and re.fullmatch(r"[1-9][0-9]{0,18}", parts[4])):
            command_id = int(parts[4])
            if command_id <= 2**63 - 1:
                row = self._commands.get(device_id, command_id)
                if row is not None:
                    return 200, self._command_view(row)
        raise ApiError(404, "not_found")

    def _register(self, body):
        if (not isinstance(body, dict) or set(body) != {"email", "password"}
                or not isinstance(body["email"], str) or not isinstance(body["password"], str)):
            raise ApiError(400, "invalid_registration")
        try:
            body["email"].encode("utf-8")
            body["password"].encode("utf-8")
            user_id = self._auth.register(body["email"], body["password"])
        except (ValueError, UnicodeError) as error:
            raise ApiError(400, "invalid_registration") from error
        if user_id is None:
            raise ApiError(409, "email_already_registered")
        return 201, {"user_id": user_id}

    def _login(self, body):
        if not isinstance(body, dict) or set(body) != {"email", "password"}:
            raise ApiError(400, "invalid_credentials_format")
        email, password = body["email"], body["password"]
        if (not isinstance(email, str) or not 1 <= len(email) <= 255
                or not isinstance(password, str) or not 1 <= len(password) <= 4096):
            raise ApiError(400, "invalid_credentials_format")
        try:
            email.encode()
            password.encode()
        except UnicodeError as error:
            raise ApiError(400, "invalid_credentials_format") from error
        token = self._auth.login(email, password)
        if token is None:
            raise ApiError(401, "invalid_credentials")
        return 200, {"access_token": token, "token_type": "Bearer", "expires_in": SESSION_SECONDS}

    def _owner(self, authorization):
        scheme, _, token = authorization.partition(" ")
        user_id = self._auth.owner(token) if scheme.lower() == "bearer" else None
        if user_id is None:
            raise ApiError(401, "authentication_required")
        return user_id

    def _send(self, device, key, body):
        action = body.get("type") if isinstance(body, dict) else None
        if not isinstance(action, str) or action not in COMMANDS:
            raise ApiError(400, "unknown_command")
        fields, factory = COMMANDS[action]
        if set(body) != {"type", *fields}:
            raise ApiError(400, "invalid_command_parameters")
        try:
            command = factory(*(body[name] for name in fields))
        except ValueError as error:
            raise ApiError(400, "invalid_command_parameters") from error

        if not device.is_active:
            raise ApiError(409, "device_inactive")
        try:
            command_id = self._dispatcher.send(device.device_id, command, key)
        except IdempotencyConflictError as error:
            raise ApiError(409, "idempotency_conflict") from error
        except (DeviceOfflineError, StorageError) as error:
            # Если запись уже создана, приложение может узнать её состояние.
            recorded = self._commands.find_request(device.device_id, key)
            if recorded is not None:
                try:
                    self._dispatcher.validate_request(recorded, command)
                except IdempotencyConflictError as conflict:
                    raise ApiError(409, "idempotency_conflict") from conflict
                return 202, self._command_view(recorded)
            if isinstance(error, DeviceOfflineError):
                raise ApiError(409, "device_offline") from error
            raise
        except ValueError as error:
            raise ApiError(409, "plant_unavailable") from error
        return 202, self._command_view(self._commands.get(device.device_id, command_id))

    @staticmethod
    def _command_view(row):
        return {name: row[name] for name in (
            "command_id", "command_type", "plant_id", "status", "sent_at", "executed_at"
        )}
