"""Находит адресата, записывает отправку и передаёт готовую команду в сессию."""
import logging

from models.entities import Command, DeviceOfflineError, StorageError
from services.device_service import moscow_now


class CommandDispatcher:
    def __init__(self, devices, plants, commands, events):
        self._devices = devices
        self._plants = plants
        self._commands = commands
        self._events = events

    def send(self, device_id: str, command: Command):
        session = self._devices.get(device_id)
        plant_id = None
        if command.plant_number is not None:
            plant = self._plants.get_active_slot(device_id, command.plant_number)
            if plant is None:
                raise ValueError("Сначала заведи активное растение этого слота в БД через manage.py")
            plant_id = plant.plant_id
        command_id = self._commands.create(device_id, plant_id, command)
        try:
            session.send_command(command)
        except DeviceOfflineError as error:
            try:
                self._commands.mark_unknown(command_id, str(error))
            except StorageError:
                logging.exception("Не удалось обновить состояние команды №%s", command_id)
            self._events.publish("command_unknown", device_id, command_id=command_id, error=str(error))
            raise
        try:
            self._commands.mark_sent(command_id, moscow_now())
        except StorageError as error:
            self._events.publish("command_sent", device_id, command_id=command_id,
                                 command=command.name, audit_saved=False)
            raise StorageError("Команда УЖЕ отправлена, но статус не записан в БД. "
                               "Не повторяй её автоматически: " + str(error)) from error
        self._events.publish("command_sent", device_id, command_id=command_id,
                             command=command.name, data=command.data, audit_saved=True)
        return command_id

    def history(self, device_id):
        return self._commands.history(device_id)
