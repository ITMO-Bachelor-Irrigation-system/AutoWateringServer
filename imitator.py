import asyncio
import json
import os

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

# Адрес сервера, запущенного на этом же компьютере
SERVER_URL = os.environ.get("ESP32_SERVER_URL", "ws://127.0.0.1:8765")
DEVICE_ID = os.environ.get("ESP32_DEVICE_ID", "esp32_004b123c136c")

# Упрощённое состояние устройства, существующее только в памяти
plants = {}
soil_humidity = {1: 25, 2: 40, 3: 55}


def response(command, data):
    return {"command": command, "data": str(data), "device_id": DEVICE_ID}


def handle(message):
    """Обрабатывает команду сервера."""
    command = message.get("command")
    data = str(message.get("data", "")).strip()

    if command == "ping":
        return response("pong", "Alive!")

    if command == "addPlant":
        number = int(data)
        if number not in (1, 2, 3) or number in plants:
            return response("addPlant", "false")
        plants[number] = {"mode": 0, "schedules": []}
        return response("addPlant", "true")

    if command == "addSchedules":
        try:
            params = json.loads(data)
            number = int(params["plantNumber"])
            schedules = params["schedules"]
            if number not in (1, 2, 3) or not isinstance(schedules, list):
                raise ValueError("Invalid plant or schedules")
            plants.setdefault(number, {"mode": 0, "schedules": []})["schedules"] = schedules
            return response("addSchedules", "Schedules updated")
        except (ValueError, TypeError, KeyError):
            return response("addSchedules", "Failed to update schedules")

    if command in ("setPlantMode", "setMinEarthHumidity", "setMaxWateringTime"):
        params = json.loads(data)
        number = int(params["plantNumber"])
        if number not in (1, 2, 3):
            print("Недопустимый номер растения:", number)
            return None
        plant = plants.setdefault(number, {"mode": 0, "schedules": []})
        if command == "setPlantMode":
            mode = int(params["mode"])
            if mode not in range(4):
                print("Недопустимый режим:", mode)
                return None
            plant["mode"] = mode
            return response(command, "Mode updated")
        if command == "setMinEarthHumidity":
            plant["MinEarthHumidity"] = int(params["MinEarthHumidity"])
            return response(command, "Humidity updated")
        plant["MaxWateringTime"] = int(params["MaxWateringTime"])
        return response(command, "MaxWateringTime updated")

    if command == "water":
        if data:
            print(f"Имитация полива растения №{data}")
        else:
            print("Имитация остановки полива")
        request_id = message.get("request_id")
        if request_id is None:
            return None
        return {**response("waterResult", "started" if data else "stopped"), "request_id": request_id}

    if command == "humidity":
        return response("humidity", json.dumps({"humidity": "30.0", "temperature": "24.0"}))

    if command == "humidityPlant":
        number = int(data)
        return response("humidityPlant", f"{number}:{soil_humidity.get(number, 0)}")

    print("Неизвестная команда:", command)
    return None


async def main():
    token = os.environ.get("ESP32_TOKEN")
    if not token:
        raise SystemExit("Укажи секрет устройства в переменной ESP32_TOKEN")
    print(f"Подключение к {SERVER_URL}...")
    async with connect(SERVER_URL) as ws:
        await ws.send(json.dumps({
            "command": "register",
            "data": "ESP32 connected",
            "device_id": DEVICE_ID,
            "token": token,
        }))
        print("Регистрация отправлена. Ожидаю команды сервера.")

        async for raw in ws:
            print("Получено:", raw)
            try:
                incoming = json.loads(raw)
                if not isinstance(incoming, dict):
                    print("Ожидался JSON-объект")
                    continue

                if incoming.get("command") == "register":
                    print("Регистрация подтверждена.")
                    continue

                answer = handle(incoming)
                if answer is not None:
                    await ws.send(json.dumps(answer))

            except (ValueError, TypeError, KeyError) as error:
                print("Ошибка обработки команды:", error)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nЭмулятор остановлен")
    except ConnectionClosed as error:
        raise SystemExit(f"Соединение закрыто сервером: {error}") from None
    except OSError as error:
        print("Не удалось подключиться к серверу:", error)
