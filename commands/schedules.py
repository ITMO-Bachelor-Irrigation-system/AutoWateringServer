"""Расписание целиком заменяет старое расписание на устройстве."""
from commands.plants import integer, structured


DAYS = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}


class ScheduleCommands:
    @staticmethod
    def replace(number, schedules):
        if not isinstance(schedules, list) or len(schedules) > 64:
            raise ValueError("Нужен список максимум из 64 записей расписания")
        checked = []
        for item in schedules:
            if not isinstance(item, dict) or set(item) != {"hour", "minute", "days"}:
                raise ValueError("Запись расписания должна содержать hour, minute, days")
            hour = integer(item["hour"], 0, 23, "Час")
            minute = integer(item["minute"], 0, 59, "Минута")
            days = item["days"]
            if (not isinstance(days, list) or not 1 <= len(days) <= 7
                    or any(not isinstance(day, str) or day not in DAYS for day in days)
                    or len(set(days)) != len(days)):
                raise ValueError("days: от 1 до 7 уникальных английских названий дней")
            checked.append({"hour": hour, "minute": minute, "days": list(days)})
        return structured("addSchedules", number, schedules=checked)

    @staticmethod
    def clear(number):
        # Приём пустого списка реальной ESP32 ещё требует проверки.
        return ScheduleCommands.replace(number, [])
