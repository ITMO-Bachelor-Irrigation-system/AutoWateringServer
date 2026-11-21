"""Локальное управление подключениями и ESP32 без HTTP API."""
import json
from commands.plants import PlantCommands
from commands.schedules import ScheduleCommands
from commands.sensors import SensorCommands
from commands.watering import WateringCommands
from models.entities import DeviceOfflineError, StorageError, UnsupportedOperationError
from server.device_registry import DeviceRegistry
from services.device_service import DeviceService


HELP = """Команды:
  devices       — активные соединения
  saved         — устройства из БД
  ping ID       — проверка связи (обновляет last_seen_at)
  air ID        — запрос температуры и влажности воздуха
  soil ID N     — запрос влажности почвы слота 1..3
  add ID N      — добавить слот на ESP32; растение уже должно быть заведено в БД
  mode ID N 0..3 — режим полива
  humidity ID N 0..100 — минимальная влажность почвы
  max-time ID N ЧИСЛО — предел времени в единицах прошивки
  water ID N | stop ID — ручной полив / остановка всех растений
  schedule ID N [{"hour":6,"minute":55,"days":["tuesday"]}]
  clear-schedules ID N — отправить пустое расписание; реальную ESP32 нужно проверить
  remove ID N — пока ошибка: прошивка не поддерживает удаление
  history ID    — последние показания воздуха и почвы из БД
  messages ID   — последние 20 входящих сообщений
  commands ID   — последние 20 команд и статусы отправки
  help | exit
Пользователя, устройство и растения сначала заведи через manage.py.
Расписание заменяется целиком, часы ESP32 должны быть московскими.
sent означает отправку, а не подтверждение выполнения устройством."""


def format_measurement(value: float | None, unit: str) -> str:
    return "—" if value is None else f"{value} {unit}"


class Console:
    def __init__(self, devices: DeviceRegistry, service: DeviceService, dispatcher):
        self._devices = devices
        self._service = service
        self._dispatcher = dispatcher

    def execute(self, line: str) -> bool:
        args = line.split(maxsplit=3)
        if not args:
            return True
        if args == ["exit"]:
            return False
        if args == ["help"]:
            print(HELP)
        elif args == ["devices"]:
            print(self._devices.ids())
        elif args == ["saved"]:
            for device in self._service.saved_devices():
                print(device.device_id, f"владелец={device.user_id}", device.name,
                      f"активно={bool(device.is_active)}", f"последняя связь={device.last_seen_at}")
        elif len(args) == 2 and args[0] == "history":
            environment, soil = self._service.history(args[1])
            print("Воздух:")
            for row in environment:
                temperature = format_measurement(row["temperature"], "°C")
                humidity = format_measurement(row["humidity"], "%")
                print(f'{row["measured_at"]} — температура {temperature}, влажность {humidity}')
            print("Почва:")
            for row in soil:
                moisture = format_measurement(row["moisture"], "%")
                print(f'{row["measured_at"]} — слот {row["plant_number"]}, {row["name"]}: влажность {moisture}')
        elif len(args) == 2 and args[0] == "messages":
            for row in self._service.message_history(args[1]):
                print(row)
        elif len(args) == 2 and args[0] == "commands":
            for row in self._dispatcher.history(args[1]):
                print(row)
        else:
            factories = {
                "ping": (2, lambda: SensorCommands.ping()),
                "air": (2, lambda: SensorCommands.air()),
                "soil": (3, lambda: SensorCommands.soil(int(args[2]))),
                "add": (3, lambda: PlantCommands.add(int(args[2]))),
                "mode": (4, lambda: PlantCommands.mode(int(args[2]), int(args[3]))),
                "humidity": (4, lambda: PlantCommands.minimum_humidity(int(args[2]), int(args[3]))),
                "max-time": (4, lambda: PlantCommands.maximum_watering_time(int(args[2]), int(args[3]))),
                "water": (3, lambda: WateringCommands.start(int(args[2]))),
                "stop": (2, lambda: WateringCommands.stop_all()),
                "schedule": (4, lambda: ScheduleCommands.replace(int(args[2]), json.loads(args[3]))),
                "clear-schedules": (3, lambda: ScheduleCommands.clear(int(args[2]))),
                "remove": (3, lambda: PlantCommands.remove(int(args[2]))),
            }
            if args[0] not in factories or len(args) != factories[args[0]][0]:
                raise ValueError("Неизвестная команда или неверные аргументы. Введи help")
            number = self._dispatcher.send(args[1], factories[args[0]][1]())
            print(f"Команда №{number} отправлена. Статус можно посмотреть через commands.")
        return True

    def run(self):
        print(HELP)
        while True:
            try:
                if not self.execute(input("> ")):
                    return
            except (EOFError, KeyboardInterrupt):
                return
            except (ValueError, DeviceOfflineError, StorageError, UnsupportedOperationError) as error:
                print("Ошибка:", error)
