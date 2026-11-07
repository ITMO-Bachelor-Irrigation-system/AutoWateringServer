"""Проверка активных устройств и реальных показаний в БД."""
from models.entities import DeviceOfflineError, StorageError
from server.device_registry import DeviceRegistry
from services.device_service import DeviceService


HELP = """Команды:
  devices       — активные соединения
  saved         — устройства из БД
  ping ID       — проверка связи (обновляет last_seen_at)
  air ID        — запрос температуры и влажности воздуха
  soil ID N     — запрос влажности почвы слота 1..3
  history ID    — последние показания воздуха и почвы из БД
  help | exit
Пользователя, устройство и растения сначала заведи через manage.py."""


class Console:
    def __init__(self, devices: DeviceRegistry, service: DeviceService):
        self._devices = devices
        self._service = service

    def execute(self, line: str) -> bool:
        args = line.split()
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
        elif len(args) == 2 and args[0] == "ping":
            self._devices.get(args[1]).ping()
        elif len(args) == 2 and args[0] == "air":
            self._devices.get(args[1]).request_air()
        elif len(args) == 3 and args[0] == "soil":
            self._devices.get(args[1]).request_soil(int(args[2]))
        elif len(args) == 2 and args[0] == "history":
            environment, soil = self._service.history(args[1])
            print("Воздух:")
            for row in environment:
                print(row)
            print("Почва:")
            for row in soil:
                print(row)
        else:
            raise ValueError("Неизвестная команда или неверные аргументы. Введи help")
        return True

    def run(self):
        print(HELP)
        while True:
            try:
                if not self.execute(input("> ")):
                    return
            except (EOFError, KeyboardInterrupt):
                return
            except (ValueError, DeviceOfflineError, StorageError) as error:
                print("Ошибка:", error)
