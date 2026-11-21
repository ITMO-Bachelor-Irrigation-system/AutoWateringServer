"""Команды запуска и остановки ручного полива."""
from commands.plants import slot
from models.entities import Command


class WateringCommands:
    @staticmethod
    def start(number):
        return Command("water", str(slot(number)), number)

    @staticmethod
    def stop_all():
        return Command("water", "")
