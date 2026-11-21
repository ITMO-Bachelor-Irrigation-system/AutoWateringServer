"""Ручное наполнение согласованных обязательных данных через DAO."""
import argparse
from getpass import getpass
from pathlib import Path

from dao.auth_dao import AuthDAO
from dao.user_dao import UserDAO
from dao.device_dao import DeviceDAO
from dao.plant_dao import PlantDAO
from database.connection import Database
from models.entities import StorageError
from services.auth_service import AuthService
from services.provisioning_service import ProvisioningService


def main():
    parser = argparse.ArgumentParser(description="Подготовка БД Автополив")
    parser.add_argument("--db", type=Path, default=Path(__file__).parent / "data" / "autowatering.db")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init")
    commands.add_parser("users")
    user = commands.add_parser("add-user")
    user.add_argument("--email", required=True)
    user.add_argument("--full-name")
    device = commands.add_parser("add-device")
    device.add_argument("--user-id", required=True, type=int)
    device.add_argument("--device-id", required=True)
    device.add_argument("--name", required=True)
    token = commands.add_parser("device-token", help="Выдать или заменить секрет ESP32")
    token.add_argument("--device-id", required=True)
    plant = commands.add_parser("add-plant")
    plant.add_argument("--device-id", required=True)
    plant.add_argument("--number", required=True, type=int)
    plant.add_argument("--name", required=True)
    args = parser.parse_args()

    database = Database(args.db)
    try:
        database.initialize()
        service = ProvisioningService(UserDAO(database), DeviceDAO(database), PlantDAO(database))
        if args.command == "init":
            print("БД готова:", database.path)
        elif args.command == "users":
            for owner in service.users():
                print(owner.user_id, owner.email, owner.full_name, f"активен={bool(owner.is_active)}")
        elif args.command == "add-user":
            password = getpass("Пароль владельца (в БД попадёт только хеш): ")
            if password != getpass("Повтори пароль: "):
                raise ValueError("Пароли не совпадают")
            print("Создан user_id:", service.add_user(args.email, password, args.full_name))
        elif args.command == "add-device":
            service.add_device(args.device_id, args.user_id, args.name)
            print("Устройство заведено:", args.device_id)
        elif args.command == "device-token":
            print(AuthService(AuthDAO(database)).issue_device_token(args.device_id))
        elif args.command == "add-plant":
            print("Создан plant_id:", service.add_plant(args.device_id, args.number, args.name))
    except (ValueError, StorageError) as error:
        parser.exit(1, f"Ошибка: {error}\n")


if __name__ == "__main__":
    main()
