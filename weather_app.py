"""Погода OpenWeatherMap: модуль с функциями, которые требует ДЗ VPd03.

Ключ читается из файла .env через python-dotenv, сетевые запросы выполняет
api_client.py, файл кэша weather_cache.json обслуживает storage.py.
Собственная точка входа файла открывает то же меню, что и main.py.
"""
import os
from typing import Optional

from dotenv import load_dotenv

import api_client
from api_client import CityNotFoundError, InvalidAPIKeyError, OpenWeatherError

load_dotenv()
API_KEY = os.getenv("API_KEY")

WeatherError = OpenWeatherError


class MissingAPIKeyError(OpenWeatherError):
    """Переменная API_KEY пуста или файла .env нет рядом с проектом."""


def require_api_key(api_key: Optional[str] = None) -> str:
    """Ключ из окружения процесса или понятная ошибка, если он не задан."""
    key = (api_key if api_key is not None else API_KEY) or ""
    key = str(key).strip()
    if not key:
        raise MissingAPIKeyError(
            "API_KEY не задан. Причина: переменная отсутствует в файле .env "
            "или файл .env лежит не в каталоге проекта")
    return key


def get_coordinates(city: str) -> tuple[float, float]:
    """Широта и долгота города через OpenWeather Geocoding, limit=1 и lang=ru."""
    name = (city or "").strip()
    if not name:
        raise CityNotFoundError("название города пустое")
    found = api_client.geocode_city(name, require_api_key())
    if not found:
        raise CityNotFoundError(f"город «{name}» не найден в OpenWeather Geocoding")
    first = found[0]
    return float(first["lat"]), float(first["lon"])


def get_weather_by_coordinates(lat: float, lon: float) -> dict:
    """Текущая погода по координатам, параметры units=metric и lang=ru."""
    return api_client.fetch_current_weather(float(lat), float(lon), require_api_key())


def get_current_weather(city: Optional[str] = None, latitude: Optional[float] = None,
                        longitude: Optional[float] = None) -> dict:
    """Погода по названию города либо по паре координат, как в уроке."""
    if city:
        latitude, longitude = get_coordinates(city)
    if latitude is None or longitude is None:
        raise OpenWeatherError(
            "нет входных данных. Причина: нужен город или пара координат")
    return get_weather_by_coordinates(latitude, longitude)


def weather_line(city: str, weather: dict) -> str:
    """Строка «Погода в <город>: <температура>°C, <описание>» из ответа API."""
    main = weather.get("main") or {}
    temp = main.get("temp")
    blocks = weather.get("weather") or [{}]
    description = (blocks[0] or {}).get("description") or "описание отсутствует"
    temp_text = "нет данных" if temp is None else f"{float(temp):.1f}"
    return f"Погода в {city}: {temp_text}°C, {description}"


if __name__ == "__main__":
    from cli import main

    raise SystemExit(main())
