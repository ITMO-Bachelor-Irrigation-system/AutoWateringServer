"""Кодирование команд и проверка оболочки сообщений ESP32."""
import json


def decode(raw: str | bytes) -> dict:
    if not isinstance(raw, str):
        raise ValueError("Ожидается текстовый JSON")
    try:
        message = json.loads(raw)
    except (ValueError, RecursionError) as error:
        raise ValueError("Некорректный JSON") from error
    if not isinstance(message, dict):
        raise ValueError("Ожидается JSON-объект")
    if not isinstance(message.get("command"), str) or not message["command"]:
        raise ValueError("Не указана команда")
    if not isinstance(message.get("data"), str):
        raise ValueError("data должна быть строкой")
    device_id = message.get("device_id")
    if not isinstance(device_id, str) or not 1 <= len(device_id) <= 100:
        raise ValueError("device_id должен содержать от 1 до 100 символов")
    return message


def encode(command: str, data: str, device_id: str | None = None,
           request_id: str | None = None) -> str:
    message = {"command": command, "data": data}
    if device_id is not None:
        message["device_id"] = device_id
    if request_id is not None:
        message["request_id"] = request_id
    return json.dumps(message, ensure_ascii=False)
