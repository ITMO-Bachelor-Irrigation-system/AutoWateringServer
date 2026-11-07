"""Команды проверки связи и получения показаний."""
from commands.plants import slot
from models.entities import Command


class SensorCommands:
    @staticmethod
    def ping():
        return Command("ping", "Are you alive?")

    @staticmethod
    def air():
        return Command("humidity", "")

    @staticmethod
    def soil(number):
        return Command("humidityPlant", str(slot(number)), number)
