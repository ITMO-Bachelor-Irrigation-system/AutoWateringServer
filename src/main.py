"""Запуск WebSocket-сервера с DAO для предоставленной схемы."""
import argparse
import logging
from pathlib import Path

from console.interface import Console
from dao.device_dao import DeviceDAO
from dao.plant_dao import PlantDAO
from dao.reading_dao import ReadingDAO
from database.connection import Database
from server.device_registry import DeviceRegistry
from server.incoming_connection_server import IncomingConnectionServer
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
    service = DeviceService(DeviceDAO(database), PlantDAO(database), ReadingDAO(database))
    devices = DeviceRegistry()
    server = IncomingConnectionServer(devices, service)
    port = server.start(args.host, args.port)
    print(f"Сервер слушает {args.host}:{port}\nБД: {database.path}")
    print("Подключаются только заранее заведённые активные устройства и владельцы.")
    try:
        Console(devices, service).run()
    finally:
        server.stop()


if __name__ == "__main__":
    main()
