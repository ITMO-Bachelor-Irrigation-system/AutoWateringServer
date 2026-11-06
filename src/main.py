import json
import threading
from websockets.sync.server import serve
from websockets.exceptions import ConnectionClosed

HOST = "0.0.0.0"
PORT = 8080


class IrrigationServer:
    def __init__(self):
        self.connections = {}  # Словарь для хранения активных подключений: {device_id: websocket}
        self.active_device_id = None
        self._lock = threading.Lock()

    def register_client(self, device_id: str, ws):
        """Регистрация подключенного устройства в потокобезопасном режиме"""
        with self._lock:
            self.connections[device_id] = ws
            self.active_device_id = device_id
        print(f"\n[+] Устройство {device_id} успешно подключено (Поток: {threading.current_thread().name})")

    def unregister_client(self, device_id: str, ws):
        """Удаление устройства при отключении"""
        with self._lock:
            if self.connections.get(device_id) is ws:
                del self.connections[device_id]
                if self.active_device_id == device_id:
                    self.active_device_id = next(iter(self.connections), None)
        print(f"\n[-] Устройство {device_id} отключено")

    def handle_incoming_message(self, device_id: str, raw_message: str):
        """Обработка входящих JSON-сообщений от ESP32"""
        try:
            msg = json.loads(raw_message)
            cmd = msg.get("command")
            data = msg.get("data", "")

            if cmd == "humidity":
                air = json.loads(data)
                print(f"\n[Датчики воздуха от {device_id}] Влажность: {air.get('humidity')}%, Температура: {air.get('temperature')}°C")
            elif cmd == "humidityPlant":
                plant_num, hum = data.split(":")
                print(f"\n[Датчик почвы от {device_id}] Растение №{plant_num} -> Влажность: {hum}%")
            else:
                print(f"\n[Ответ от {device_id}] Команда '{cmd}': {data}")
        except Exception as e:
            print(f"\n[!] Ошибка разбора сообщения от {device_id}: {e} | Raw: {raw_message}")

    def send_command(self, command: str, data: str = ""):
        """Отправка команды текущему активному устройству"""
        with self._lock:
            ws = self.connections.get(self.active_device_id)

        if not ws:
            print("[!] Нет подключенных устройств ESP32")
            return

        payload = {"command": command, "data": data}
        try:
            ws.send(json.dumps(payload, ensure_ascii=False))
            print(f"[->] Отправлено на {self.active_device_id}: {payload}")
        except Exception as e:
            print(f"[!] Ошибка отправки: {e}")

    # --- Команды протокола ---
    def ping(self):
        self.send_command("ping", "Are you alive?")

    def add_plant(self, plant_number: int):
        self.send_command("addPlant", f" {plant_number}")

    def set_plant_mode(self, plant_number: int, mode: int):
        inner = json.dumps({"plantNumber": plant_number, "mode": mode})
        self.send_command("setPlantMode", f" {inner}")

    def add_schedules(self, plant_number: int, hour: int, minute: int, days: list):
        inner = json.dumps({
            "plantNumber": plant_number,
            "schedules": [{"hour": hour, "minute": minute, "days": days}]
        })
        self.send_command("addSchedules", f" {inner}")

    def set_min_earth_humidity(self, plant_number: int, min_humidity: int):
        inner = json.dumps({"plantNumber": plant_number, "MinEarthHumidity": min_humidity})
        self.send_command("setMinEarthHumidity", f" {inner}")

    def set_max_watering_time(self, plant_number: int, max_time: int):
        inner = json.dumps({"plantNumber": plant_number, "MaxWateringTime": max_time})
        self.send_command("setMaxWateringTime", f" {inner}")

    def water(self, plant_number: int | None = None):
        data = f" {plant_number}" if plant_number in (1, 2, 3) else ""
        self.send_command("water", data)

    def get_air_humidity(self):
        self.send_command("humidity", "")

    def get_plant_humidity(self, plant_number: int):
        self.send_command("humidityPlant", f" {plant_number}")


def client_handler(ws, server_instance: IrrigationServer):
    """Эта функция запускается в ОТДЕЛЬНОМ ПОТОКЕ для каждого нового клиента (ESP32)"""
    thread_name = threading.current_thread().name
    print(f"\n[Поток {thread_name}] Новое подключение, ожидание регистрации...")

    device_id = None
    try:
        # Ожидаем пакет регистрации (таймаут 10 секунд)
        raw_msg = ws.recv(timeout=10)
        data = json.loads(raw_msg)

        if data.get("command") != "register" or data.get("data") != "ESP32 connected":
            print(f"[Поток {thread_name}] Ошибка: неверный пакет регистрации")
            ws.close()
            return

        device_id = data.get("device_id")
        if not device_id:
            ws.close()
            return

        server_instance.register_client(device_id, ws)

        # Бесконечный цикл чтения сообщений от этой конкретной платы в её потоке
        for message in ws:
            server_instance.handle_incoming_message(device_id, message)

    except TimeoutError:
        print(f"[Поток {thread_name}] Таймаут: плата не прислала регистрацию")
    except ConnectionClosed:
        pass
    except Exception as e:
        print(f"[Поток {thread_name}] Ошибка потока: {e}")
    finally:
        if device_id:
            server_instance.unregister_client(device_id, ws)


def console_worker(server_instance: IrrigationServer, stop_event: threading.Event):
    """Консольное меню управления (работает в своем потоке в фоне)"""
    menu = """
=== Меню управления сервером полива ===
1 - Ping (проверка связи)
2 - Добавить растение (1, 2 или 3)
3 - Установить режим (0: Ручной, 1: Расписание, 2: Влажность, 3: Смешанный)
4 - Задать расписание полива
5 - Задать мин. влажность почвы (%)
6 - Задать макс. время полива (сек)
7 - Включить ручной полив растения
8 - Остановить полив всех растений
9 - Узнать температуру и влажность воздуха
10 - Узнать влажность почвы растения
threads - Показать активные потоки
help - Показать меню
exit - Выход
"""
    print(menu)
    while not stop_event.is_set():
        try:
            choice = input("\nКоманда > ").strip().lower()
            if choice == "exit":
                stop_event.set()
                break
            elif choice == "help":
                print(menu)
            elif choice == "threads":
                print(f"Активные потоки ({threading.active_count()}): {[t.name for t in threading.enumerate()]}")
            elif choice == "1":
                server_instance.ping()
            elif choice == "2":
                server_instance.add_plant(int(input("Номер растения (1-3): ")))
            elif choice == "3":
                num = int(input("Номер растения (1-3): "))
                mode = int(input("Режим (0-3): "))
                server_instance.set_plant_mode(num, mode)
            elif choice == "4":
                num = int(input("Номер растения (1-3): "))
                hour = int(input("Час (0-23): "))
                minute = int(input("Минута (0-59): "))
                days = [d.strip() for d in input("Дни через запятую (tuesday,saturday): ").split(",") if d.strip()]
                server_instance.add_schedules(num, hour, minute, days)
            elif choice == "5":
                num = int(input("Номер растения (1-3): "))
                hum = int(input("Мин. влажность (%): "))
                server_instance.set_min_earth_humidity(num, hum)
            elif choice == "6":
                num = int(input("Номер растения (1-3): "))
                sec = int(input("Макс. время (сек): "))
                server_instance.set_max_watering_time(num, sec)
            elif choice == "7":
                server_instance.water(int(input("Номер растения (1-3): ")))
            elif choice == "8":
                server_instance.water(None)
            elif choice == "9":
                server_instance.get_air_humidity()
            elif choice == "10":
                server_instance.get_plant_humidity(int(input("Номер растения (1-3): ")))
        except Exception as e:
            print(f"[!] Ошибка ввода: {e}")


def main():
    server_instance = IrrigationServer()
    stop_event = threading.Event()

    # Запускаем синхронный вебсокет-сервер.
    # Библиотека websockets.sync автоматически выделяет под каждое подключение отдельный поток.
    with serve(lambda ws: client_handler(ws, server_instance), HOST, PORT) as server:
        print(f"Многопоточный WebSocket-сервер запущен на ws://{HOST}:{PORT}")

        # Запуск фонового потока для приема сетевых подключений
        net_thread = threading.Thread(target=server.serve_forever, name="WS-Listener", daemon=True)
        net_thread.start()

        # В главном потоке запускаем интерактивную консоль
        try:
            console_worker(server_instance, stop_event)
        except KeyboardInterrupt:
            pass
        finally:
            print("\nОстановка сервера...")
            server.shutdown()


if __name__ == "__main__":
    main()