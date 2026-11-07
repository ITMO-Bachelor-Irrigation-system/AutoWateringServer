"""Сборка и запуск восстановленного сервера без HTTP API."""
import argparse
import json
import logging
from pathlib import Path

from console.interface import Console
from dao.command_dao import CommandDAO
from dao.device_dao import DeviceDAO
from dao.message_dao import MessageDAO
from dao.plant_dao import PlantDAO
from dao.reading_dao import ReadingDAO
from database.connection import Database
from events.bus import EventBus
from server.device_registry import DeviceRegistry
from server.incoming_connection_server import IncomingConnectionServer
from services.command_dispatcher import CommandDispatcher
from services.device_service import DeviceService


def main():
    parser = argparse.ArgumentParser(description="Сервер Автополив")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", default=8765, type=int)
    parser.add_argument("--db", type=Path, default=Path(__file__).parent / "data" / "autowatering.db")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    database = Database(args.db)
    database.initialize()
    events = EventBus()
    events.subscribe(lambda event: logging.info("%s", json.dumps(event, ensure_ascii=False)))
    plants = PlantDAO(database)
    service = DeviceService(DeviceDAO(database), plants, ReadingDAO(database), MessageDAO(database), events)
    devices = DeviceRegistry()
    dispatcher = CommandDispatcher(devices, plants, CommandDAO(database), events)
    server = IncomingConnectionServer(devices, service, events)
    port = server.start(args.host, args.port)
    print(f"Сервер слушает {args.host}:{port}\nБД: {database.path}")
    print("Подключаются только заранее заведённые активные устройства и владельцы.")
    try:
        Console(devices, service, dispatcher).run()
    finally:
        server.stop()


if __name__ == "__main__":
    main()
