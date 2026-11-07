"""Формирование команд настройки ESP32; сетевых вызовов здесь нет."""
import json

from models.entities import Command, UnsupportedOperationError


def integer(value, minimum, maximum, name):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{name}: нужно целое число от {minimum} до {maximum}")
    return value


def slot(number):
    return integer(number, 1, 3, "Номер слота")


def structured(name, number, **parameters):
    number = slot(number)
    data = json.dumps({"plantNumber": number, **parameters}, separators=(",", ":"))
    return Command(name, data, number)


class PlantCommands:
    @staticmethod
    def add(number):
        return Command("addPlant", str(slot(number)), number)

    @staticmethod
    def mode(number, mode):
        return structured("setPlantMode", number, mode=integer(mode, 0, 3, "Режим"))

    @staticmethod
    def minimum_humidity(number, percent):
        return structured("setMinEarthHumidity", number,
                          MinEarthHumidity=integer(percent, 0, 100, "Влажность"))

    @staticmethod
    def maximum_watering_time(number, value):
        # Единица времени не указана в протоколе: передаём без преобразования.
        return structured("setMaxWateringTime", number,
                          MaxWateringTime=integer(value, 1, 2147483647, "Время прошивки"))

    @staticmethod
    def remove(number):
        slot(number)
        raise UnsupportedOperationError(
            "Удаление растения не выполнено: в программе ESP32 нет команды удаления. "
            "Сначала нужно согласовать и реализовать её на устройстве."
        )
