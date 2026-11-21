"""Проверки восстановленных команд, журналов и событий на временной SQLite."""
import json
from pathlib import Path
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from websockets.sync.client import connect
from commands.plants import PlantCommands
from commands.schedules import ScheduleCommands
from commands.sensors import SensorCommands
from commands.watering import WateringCommands
from console.interface import Console
from dao.command_dao import CommandDAO
from dao.message_dao import MessageDAO
from events.bus import EventBus
from models.entities import DeviceOfflineError, UnsupportedOperationError
from server.device_registry import DeviceRegistry
from server.incoming_connection_server import IncomingConnectionServer
from services.command_dispatcher import CommandDispatcher
from services.device_service import DeviceService
from tests.test_server import Fixture


class RestoredTests(Fixture):
    def setUp(self):
        super().setUp()
        self.events = EventBus()
        self.received = []
        self.events.subscribe(self.received.append)
        self.journal = MessageDAO(self.db)
        self.command_dao = CommandDAO(self.db)
        self.service = DeviceService(self.devices, self.plants, self.readings, self.journal, self.events)
        self.registry = DeviceRegistry()
        self.dispatcher = CommandDispatcher(self.registry, self.plants, self.command_dao, self.events)
        self.console = Console(self.registry, self.service, self.dispatcher)
        self.server = IncomingConnectionServer(self.registry, self.service, self.auth, self.events)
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
        client.send(json.dumps({"command": "register", "data": "ESP32 connected",
                                "device_id": "esp_1", "token": self.tokens["esp_1"]}))
        self.assertEqual(json.loads(client.recv(timeout=3))["data"], "Registered")
        self.wait_for(lambda: "esp_1" in self.registry.ids())
        return client

    def wait_for(self, predicate):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(.01)
        self.fail("Ожидаемое состояние не наступило")

    def test_all_outgoing_command_frames_and_audit(self):
        client = self.client()
        commands = [PlantCommands.add(1), PlantCommands.mode(1, 3),
                    PlantCommands.minimum_humidity(1, 30), PlantCommands.maximum_watering_time(1, 100),
                    ScheduleCommands.replace(1, [{"hour": 6, "minute": 55, "days": ["tuesday", "saturday"]}]),
                    ScheduleCommands.clear(1), WateringCommands.start(1), WateringCommands.stop_all(),
                    SensorCommands.ping(), SensorCommands.air(), SensorCommands.soil(1)]
        for command in commands:
            with self.subTest(command=command):
                number = self.dispatcher.send("esp_1", command)
                frame = json.loads(client.recv(timeout=3))
                expected = {"command": command.name, "data": command.data}
                if command.name == "water":
                    expected["request_id"] = str(number)
                self.assertEqual(frame, expected)
                row = self.dispatcher.history("esp_1")[0]
                self.assertEqual(row["command_id"], number)
                self.assertEqual(row["status"], "sent")
                self.assertEqual(json.loads(row["parameters"]), {"data": command.data})
                self.assertIsNone(row["executed_at"])
                self.assertEqual(row["plant_id"], self.plant_id if command.plant_number else None)
        self.assertEqual(len(self.dispatcher.history("esp_1")), len(commands))

    def test_raw_replies_saved_and_not_falsely_confirmed(self):
        client = self.client()
        self.dispatcher.send("esp_1", PlantCommands.add(1))
        client.recv(timeout=3)
        client.send(json.dumps({"command": "addPlant", "data": "false", "device_id": "esp_1"}))
        self.wait_for(lambda: len(self.journal.history("esp_1")) == 2)
        self.assertEqual(self.journal.history("esp_1")[0]["data"], "false")
        self.assertEqual(self.dispatcher.history("esp_1")[0]["status"], "sent")
        self.assertTrue(any(event["event"] == "device_message" for event in self.received))

    def test_water_does_not_create_fake_watering_confirmation(self):
        client = self.client()
        number = self.dispatcher.send("esp_1", WateringCommands.start(1))
        self.assertEqual(json.loads(client.recv(timeout=3)),
                         {"command": "water", "data": "1", "request_id": str(number)})
        self.assertEqual(self.rows("SELECT * FROM watering_events"), [])
        self.assertIsNone(self.dispatcher.history("esp_1")[0]["executed_at"])

    def test_offline_command_rejected_before_database_insert(self):
        with self.assertRaises(DeviceOfflineError):
            self.dispatcher.send("esp_1", WateringCommands.start(1))
        self.assertEqual(self.dispatcher.history("esp_1"), [])

    def test_invalid_commands_and_unsupported_remove_not_sent(self):
        client = self.client()
        for command in ("mode esp_1 1 4", "humidity esp_1 1 101", "max-time esp_1 1 0",
                        'schedule esp_1 1 [{"hour":24,"minute":0,"days":["monday"]}]'):
            with self.assertRaises(ValueError):
                self.console.execute(command)
        with self.assertRaises(UnsupportedOperationError):
            self.console.execute("remove esp_1 1")
        with self.assertRaises(TimeoutError):
            client.recv(timeout=.05)
        self.assertEqual(self.dispatcher.history("esp_1"), [])
        self.assertIsNotNone(self.plants.get_active_slot("esp_1", 1))

    def test_console_schedule_stop_and_clear(self):
        client = self.client()
        self.console.execute('schedule esp_1 1 [{"hour":6,"minute":55,"days":["tuesday"]}]')
        frame = json.loads(client.recv(timeout=3))
        self.assertEqual(json.loads(frame["data"])["schedules"][0]["hour"], 6)
        self.console.execute("clear-schedules esp_1 1")
        self.assertEqual(json.loads(json.loads(client.recv(timeout=3))["data"])["schedules"], [])
        self.console.execute("stop esp_1")
        number = self.dispatcher.history("esp_1")[0]["command_id"]
        self.assertEqual(json.loads(client.recv(timeout=3)),
                         {"command": "water", "data": "", "request_id": str(number)})

    def test_additive_schema_update_keeps_existing_data(self):
        self.execute("DROP TABLE device_messages")
        before = self.rows("SELECT * FROM plants ORDER BY plant_id")
        self.db.initialize()
        self.assertEqual(self.rows("SELECT * FROM plants ORDER BY plant_id"), before)
        self.assertEqual(self.rows("SELECT * FROM device_messages"), [])

    def test_subscriber_failure_does_not_block_other_subscribers(self):
        bus = EventBus()
        seen = []
        def failing(event):
            raise RuntimeError("test subscriber error")
        bus.subscribe(failing)
        bus.subscribe(seen.append)
        with self.assertLogs(level="ERROR"):
            bus.publish("test", "esp_1")
        self.assertEqual(seen[0]["event"], "test")


if __name__ == "__main__":
    unittest.main(verbosity=2)
