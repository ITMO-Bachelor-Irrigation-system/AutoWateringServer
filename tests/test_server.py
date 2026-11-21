"""Интеграционные проверки новой схемы, DAO и WebSocket без изменения рабочей БД."""
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Lock, Thread, get_ident
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

from dao.auth_dao import AuthDAO
from dao.device_dao import DeviceDAO
from dao.plant_dao import PlantDAO
from dao.reading_dao import ReadingDAO
from dao.user_dao import UserDAO
from database.connection import Database
from models.entities import StorageError
from server.device_registry import DeviceRegistry
from server.incoming_connection_server import IncomingConnectionServer
from services.auth_service import AuthService
from services.device_service import DeviceService
from services.provisioning_service import ProvisioningService


class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.path = Path(self.temp.name) / "test.db"
        self.db = Database(self.path)
        self.db.initialize()
        self.users = UserDAO(self.db)
        self.devices = DeviceDAO(self.db)
        self.plants = PlantDAO(self.db)
        self.readings = ReadingDAO(self.db)
        self.auth = AuthService(AuthDAO(self.db))
        self.user_id = self.users.create("test@example.test", "test-only-hash", "Тест")
        self.devices.create("esp_1", self.user_id, "Первое устройство")
        self.devices.create("esp_2", self.user_id, "Второе устройство")
        self.tokens = {name: self.auth.issue_device_token(name) for name in ("esp_1", "esp_2")}
        # Намеренно создаём слот другого устройства первым: plant_id != номер слота.
        self.other_plant = self.plants.create("esp_2", 1, "Другое растение")
        self.plant_id = self.plants.create("esp_1", 1, "Наше растение")

    def tearDown(self):
        self.temp.cleanup()

    def execute(self, sql, parameters=()):
        with self.db.connect() as connection:
            cursor = connection.execute(sql, parameters)
            return cursor.lastrowid

    def rows(self, sql, parameters=()):
        with self.db.connect() as connection:
            return [dict(row) for row in connection.execute(sql, parameters).fetchall()]

    def invalid(self, sql, parameters=()):
        with self.assertRaises(StorageError):
            self.execute(sql, parameters)


class SchemaTests(Fixture):
    def test_schema_and_repeatable_initialization(self):
        self.db.initialize()
        tables = self.rows("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
        self.assertEqual({row["name"] for row in tables}, {
            "users", "devices", "plants", "plant_settings", "watering_schedules",
            "soil_readings", "environment_readings", "device_commands", "watering_events", "notification_logs",
            "device_messages", "device_credentials", "api_sessions", "device_command_requests",
        })
        self.assertEqual(len(self.users.list_all()), 1)
        self.assertEqual(self.rows("PRAGMA integrity_check")[0]["integrity_check"], "ok")

    def test_foreign_keys_and_unique_slots(self):
        self.invalid("INSERT INTO devices(device_id,user_id,name) VALUES('bad',999,'bad')")
        self.invalid("INSERT INTO plants(device_id,plant_number,name) VALUES('esp_1',1,'duplicate')")
        for slot in (0, 4, 1.5):
            self.invalid("INSERT INTO plants(device_id,plant_number,name) VALUES('esp_1',?,'bad')", (slot,))
        self.assertNotEqual(self.plant_id, 1)

    def test_one_settings_row_and_mode_constraints(self):
        self.execute("INSERT INTO plant_settings(plant_id) VALUES(?)", (self.plant_id,))
        self.invalid("INSERT INTO plant_settings(plant_id) VALUES(?)", (self.plant_id,))
        self.invalid("INSERT INTO plant_settings(plant_id) VALUES(NULL)")
        self.invalid("UPDATE plant_settings SET watering_mode=4")
        self.invalid("UPDATE plant_settings SET watering_mode=1.5")
        self.invalid("UPDATE plant_settings SET moisture_threshold=101")
        self.invalid("UPDATE plant_settings SET max_watering_time=0")

    def test_schedule_json_array_insert_and_update(self):
        sql = "INSERT INTO watering_schedules(plant_id,start_time,duration_seconds,days_of_week) VALUES(?,'06:55:00',60,?)"
        schedule = self.execute(sql, (self.plant_id, "[2,6]"))
        for days in ("[]", "[0]", "[8]", "[null]", "[true]", '["monday"]', "{}", "null", "bad", "[1,2,3,4,5,6,7,1]"):
            with self.subTest(days=days):
                self.invalid(sql, (self.plant_id, days))
                self.invalid("UPDATE watering_schedules SET days_of_week=? WHERE schedule_id=?", (days, schedule))
        # Исходный PostgreSQL допускает повторные дни; сохраняем это свойство.
        self.execute(sql, (self.plant_id, "[1,1]"))

    def test_command_json_status_and_plant_device_consistency(self):
        sql = "INSERT INTO device_commands(device_id,plant_id,command_type,parameters) VALUES(?,?,?,?)"
        command = self.execute(sql, ("esp_1", self.plant_id, "water", "{}"))
        self.invalid(sql, ("esp_2", self.plant_id, "water", "{}"))
        for parameters in ("[]", "null", "bad", '"text"'):
            self.invalid(sql, ("esp_1", self.plant_id, "water", parameters))
        self.invalid("UPDATE device_commands SET status='done' WHERE command_id=?", (command,))
        self.invalid("UPDATE device_commands SET executed_at='2026-11-07T12:00:00+03:00' WHERE command_id=?", (command,))
        self.invalid("UPDATE device_commands SET sent_at='2026-11-07T12:00:00+00:00',executed_at='2026-11-07T14:00:00+03:00' WHERE command_id=?", (command,))

    def test_cascade_and_set_null_from_original_schema(self):
        self.execute("INSERT INTO plant_settings(plant_id) VALUES(?)", (self.plant_id,))
        self.execute("INSERT INTO soil_readings(plant_id,moisture) VALUES(?,25)", (self.plant_id,))
        self.execute("INSERT INTO notification_logs(user_id,plant_id,type,message) VALUES(?,?,'test','test')", (self.user_id, self.plant_id))
        self.execute("DELETE FROM plants WHERE plant_id=?", (self.plant_id,))
        self.assertEqual(self.rows("SELECT * FROM plant_settings"), [])
        self.assertEqual(self.rows("SELECT * FROM soil_readings"), [])
        self.assertIsNone(self.rows("SELECT plant_id FROM notification_logs")[0]["plant_id"])
        self.invalid("DELETE FROM users WHERE user_id=?", (self.user_id,))

    def test_old_simplified_database_not_silently_reused(self):
        old = Database(Path(self.temp.name) / "old.db")
        with old.connect() as connection:
            connection.execute("CREATE TABLE devices(device_id TEXT PRIMARY KEY,registered_at TEXT)")
        with self.assertRaisesRegex(StorageError, "старая упрощённая"):
            old.initialize()

    def test_owner_password_not_stored_as_plaintext(self):
        service = ProvisioningService(self.users, self.devices, self.plants)
        user_id = service.add_user("owner@example.test", "test-password", "Владелец")
        stored = self.rows("SELECT password_hash FROM users WHERE user_id=?", (user_id,))[0]["password_hash"]
        self.assertTrue(stored.startswith("pbkdf2_sha256$600000$"))
        self.assertNotIn("test-password", stored)


class TrackedService(DeviceService):
    def __init__(self, *args):
        super().__init__(*args)
        self.thread_ids = {}
        self.thread_lock = Lock()

    def receive(self, device_id, command, data):
        with self.thread_lock:
            self.thread_ids[device_id] = get_ident()
        return super().receive(device_id, command, data)


class ServerTests(Fixture):
    def setUp(self):
        super().setUp()
        self.service = TrackedService(self.devices, self.plants, self.readings)
        self.registry = DeviceRegistry()
        self.server = IncomingConnectionServer(self.registry, self.service, self.auth)
        self.port = self.server.start("127.0.0.1", 0)
        self.clients = []

    def tearDown(self):
        self.server.stop()
        for client in self.clients:
            client.close()
        super().tearDown()

    def client(self):
        client = connect(f"ws://127.0.0.1:{self.port}", proxy=None)
        self.clients.append(client)
        return client

    def send(self, client, name, command, data):
        message = {"command": command, "data": data, "device_id": name}
        if command == "register" and name in self.tokens:
            message["token"] = self.tokens[name]
        client.send(json.dumps(message))

    def register(self, name):
        client = self.client()
        self.send(client, name, "register", "ESP32 connected")
        answer = json.loads(client.recv(timeout=3))
        self.assertEqual(answer, {"command": "register", "data": "Registered", "device_id": name})
        self.wait_for(lambda: name in self.registry.ids())
        return client

    def wait_for(self, predicate):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(.01)
        self.fail("Ожидаемое состояние не наступило")

    def test_unknown_or_disabled_device_and_owner_rejected(self):
        for name in ("unknown", "esp_1", "esp_2"):
            if name == "esp_1":
                self.execute("UPDATE devices SET is_active=0 WHERE device_id='esp_1'")
            if name == "esp_2":
                self.execute("UPDATE users SET is_active=0 WHERE user_id=?", (self.user_id,))
            client = self.client()
            self.send(client, name, "register", "ESP32 connected")
            with self.assertRaises(ConnectionClosed):
                client.recv(timeout=3)
        self.assertEqual(len(self.devices.list_all()), 2)
        self.assertEqual(self.registry.ids(), [])

    def test_air_saved_in_environment_readings(self):
        client = self.register("esp_1")
        self.registry.get("esp_1").request_air()
        self.assertEqual(json.loads(client.recv(timeout=3)), {"command": "humidity", "data": ""})
        self.send(client, "esp_1", "humidity", '{"temperature":"24.125","humidity":"30.0"}')
        self.wait_for(lambda: len(self.readings.environment_history("esp_1")) == 1)
        reading = self.readings.environment_history("esp_1")[0]
        self.assertEqual((reading["temperature"], reading["humidity"]), (24.13, 30))
        self.assertTrue(reading["measured_at"].endswith("+03:00"))
        self.assertEqual(self.readings.soil_history("esp_1"), [])

    def test_slot_resolved_to_correct_plant_id_and_device(self):
        client = self.register("esp_1")
        self.registry.get("esp_1").request_soil(1)
        self.assertEqual(json.loads(client.recv(timeout=3)), {"command": "humidityPlant", "data": "1"})
        self.send(client, "esp_1", "humidityPlant", "1:25")
        self.wait_for(lambda: len(self.readings.soil_history("esp_1")) == 1)
        reading = self.readings.soil_history("esp_1")[0]
        self.assertEqual(reading["plant_id"], self.plant_id)
        self.assertNotEqual(reading["plant_id"], reading["plant_number"])
        self.assertEqual(self.readings.soil_history("esp_2"), [])

    def test_pong_only_updates_last_seen_without_fake_readings(self):
        client = self.register("esp_1")
        old = self.devices.get_active("esp_1").last_seen_at
        self.registry.get("esp_1").ping()
        self.assertEqual(json.loads(client.recv(timeout=3))["command"], "ping")
        self.send(client, "esp_1", "pong", "Alive!")
        self.wait_for(lambda: self.devices.get_active("esp_1").last_seen_at != old)
        self.assertEqual(self.service.history("esp_1"), ([], []))
        self.assertEqual(self.rows("SELECT * FROM watering_events"), [])
        self.assertEqual(self.rows("SELECT * FROM device_commands"), [])

    def test_missing_slot_and_bad_measurement_not_saved_connection_survives(self):
        client = self.register("esp_1")
        for command, data in (("humidityPlant", "2:25"), ("humidityPlant", "1:101"),
                              ("humidity", '{"temperature":"NaN","humidity":"30"}'),
                              ("humidity", '{"temperature":"24","humidity":true}')):
            self.send(client, "esp_1", command, data)
        self.registry.get("esp_1").ping()
        self.assertEqual(json.loads(client.recv(timeout=3))["command"], "ping")
        self.send(client, "esp_1", "humidityPlant", "1:25")
        self.wait_for(lambda: len(self.readings.soil_history("esp_1")) == 1)
        self.assertEqual(self.readings.environment_history("esp_1"), [])

    def test_duplicate_device_id_preserves_original(self):
        original = self.register("esp_1")
        duplicate = self.client()
        self.send(duplicate, "esp_1", "register", "ESP32 connected")
        with self.assertRaises(ConnectionClosed):
            duplicate.recv(timeout=3)
        self.registry.get("esp_1").ping()
        self.assertEqual(json.loads(original.recv(timeout=3))["command"], "ping")

    def test_bad_json_and_device_id_spoof(self):
        invalid = self.client()
        invalid.send("{")
        with self.assertRaises(ConnectionClosed):
            invalid.recv(timeout=3)
        client = self.register("esp_1")
        self.send(client, "esp_2", "humidityPlant", "1:25")
        with self.assertRaises(ConnectionClosed):
            client.recv(timeout=3)
        self.assertEqual(self.readings.soil_history("esp_2"), [])

    def test_separate_client_threads(self):
        first = self.register("esp_1")
        second = self.register("esp_2")
        self.send(first, "esp_1", "humidityPlant", "1:25")
        self.send(second, "esp_2", "humidityPlant", "1:40")
        self.wait_for(lambda: len(self.readings.soil_history("esp_1")) == len(self.readings.soil_history("esp_2")) == 1)
        self.assertNotEqual(self.service.thread_ids["esp_1"], self.service.thread_ids["esp_2"])

    def test_concurrent_sqlite_writes(self):
        clients = []
        for i in range(6):
            name = f"parallel_{i}"
            self.devices.create(name, self.user_id, name)
            self.tokens[name] = self.auth.issue_device_token(name)
            self.plants.create(name, 1, "Растение")
            clients.append((name, self.register(name)))
        errors = []
        def publish(name, client):
            try:
                for value in range(8):
                    self.send(client, name, "humidityPlant", f"1:{value}")
            except Exception as error:
                errors.append(error)
        threads = [Thread(target=publish, args=pair) for pair in clients]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(3)
        self.assertEqual(errors, [])
        self.wait_for(lambda: all(len(self.readings.soil_history(name)) == 8 for name, _ in clients))

    def test_restart_keeps_history_and_preconfigured_devices(self):
        client = self.register("esp_1")
        self.send(client, "esp_1", "humidityPlant", "1:25")
        self.wait_for(lambda: len(self.readings.soil_history("esp_1")) == 1)
        self.server.stop()
        database = Database(self.path)
        database.initialize()
        self.assertEqual(ReadingDAO(database).soil_history("esp_1")[0]["moisture"], 25)
        self.assertEqual(len(DeviceDAO(database).list_all()), 2)
        self.assertEqual(self.registry.ids(), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
