"""Запуск WebSocket для ESP32, HTTP API приложения и локальной консоли."""
import argparse
import ipaddress
import json
import logging
from pathlib import Path
import ssl
from threading import Event

from console.interface import Console
from dao.auth_dao import AuthDAO
from dao.command_dao import CommandDAO
from dao.device_dao import DeviceDAO
from dao.message_dao import MessageDAO
from dao.plant_dao import PlantDAO
from dao.reading_dao import ReadingDAO
from database.connection import Database
from events.bus import EventBus
from mobile_api.application import MobileAPI
from mobile_api.http_server import start_api
from server.device_registry import DeviceRegistry
from server.incoming_connection_server import IncomingConnectionServer
from services.auth_service import AuthService
from services.command_dispatcher import CommandDispatcher
from services.device_service import DeviceService


def is_loopback(host):
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def main():
    parser = argparse.ArgumentParser(description="Сервер Автополив")
    parser.add_argument("--host", default="127.0.0.1", help="Адрес WebSocket для ESP32")
    parser.add_argument("--port", default=8765, type=int, help="Порт WebSocket для ESP32")
    parser.add_argument("--api-host", default="127.0.0.1", help="Адрес API приложения")
    parser.add_argument("--api-port", default=8080, type=int, help="Порт API приложения")
    parser.add_argument("--tls-cert", type=Path, help="Сертификат PEM для обоих портов")
    parser.add_argument("--tls-key", type=Path, help="Приватный ключ PEM")
    parser.add_argument("--no-console", action="store_true", help="Запуск без чтения команд из терминала")
    parser.add_argument("--db", type=Path, default=Path(__file__).parent / "data" / "autowatering.db")
    args = parser.parse_args()
    if bool(args.tls_cert) != bool(args.tls_key):
        parser.error("Укажи --tls-cert и --tls-key вместе")
    tls = None
    if args.tls_cert:
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        tls.load_cert_chain(args.tls_cert, args.tls_key)
    elif not (is_loopback(args.host) and is_loopback(args.api_host)):
        parser.error("Для прослушивания сети укажи сертификат и ключ TLS")

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    database = Database(args.db)
    database.initialize()
    events = EventBus()
    events.subscribe(lambda event: logging.info("%s", json.dumps(event, ensure_ascii=False)))
    plants = PlantDAO(database)
    auth = AuthService(AuthDAO(database))
    devices = DeviceDAO(database)
    commands = CommandDAO(database)
    service = DeviceService(devices, plants, ReadingDAO(database), MessageDAO(database), events, commands)
    registry = DeviceRegistry()
    dispatcher = CommandDispatcher(registry, plants, commands, events)
    server = IncomingConnectionServer(registry, service, auth, events)
    port = server.start(args.host, args.port, tls)
    api = worker = None
    try:
        application = MobileAPI(auth, devices, registry, service, dispatcher, commands)
        api, worker = start_api(args.api_host, args.api_port, application, tls)
        print(f"WebSocket ({'wss' if tls else 'ws'}): {args.host}:{port}\n"
              f"API ({'https' if tls else 'http'}): {args.api_host}:{api.server_port}\n"
              f"БД: {database.path}", flush=True)
        if args.no_console:
            Event().wait()
        else:
            Console(registry, service, dispatcher).run()
    except KeyboardInterrupt:
        pass
    finally:
        if api is not None:
            api.shutdown()
            api.server_close()
            worker.join()
        server.stop()


if __name__ == "__main__":
    main()
