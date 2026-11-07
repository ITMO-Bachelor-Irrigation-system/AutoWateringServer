"""Разбор строковых показаний, включая вложенный JSON в data."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json

from models.entities import MeasurementError


def number(value: object, minimum: str, maximum: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise MeasurementError("Показание должно быть числом")
    try:
        result = Decimal(str(value))
        if not result.is_finite() or not Decimal(minimum) <= result <= Decimal(maximum):
            raise MeasurementError(f"Показание должно быть в пределах {minimum}..{maximum}")
        return float(result.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    except InvalidOperation as error:
        raise MeasurementError("Некорректное числовое показание") from error


def air(data: str) -> tuple[float, float]:
    try:
        values = json.loads(data)
        if not isinstance(values, dict):
            raise MeasurementError("Данные воздуха должны быть JSON-объектом")
        return number(values["temperature"], "-999.99", "999.99"), number(values["humidity"], "0", "100")
    except (ValueError, KeyError, RecursionError) as error:
        raise MeasurementError(f"Некорректные данные воздуха: {error}") from error


def soil(data: str) -> tuple[int, float]:
    parts = data.split(":")
    if len(parts) != 2 or parts[0].strip() not in ("1", "2", "3"):
        raise MeasurementError("Ожидается номер_слота:влажность, например 1:25")
    return int(parts[0]), number(parts[1], "0", "100")
