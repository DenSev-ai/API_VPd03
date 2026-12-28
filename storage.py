"""Файловое хранилище кэша погоды weather_cache.json.

Модуль закрывает пункт 6 среднего уровня ДЗ VPd03: последний успешный ответ
пишется вместе с метаданными city, lat, lon, fetched_at, а возраст кэша
считается по моменту fetched_at.
"""
import json
import os
import time
from datetime import datetime, timezone
from typing import Optional

CACHE_PATH = "weather_cache.json"
CACHE_TTL_HOURS = 3
META_FIELDS = ("city", "lat", "lon", "fetched_at")


def now_iso() -> str:
    """Текущее время в UTC в формате ISO 8601 с секундами."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save_to_file(data: dict, path: str = CACHE_PATH) -> str:
    """Записать словарь в JSON-файл с UTF-8, ensure_ascii=False и indent=4."""
    with open(path, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=4)
    return path


def read_from_file(path: str = CACHE_PATH) -> dict:
    """Прочитать JSON-файл кэша и вернуть словарь."""
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


def save_weather(weather: dict, city: str, lat: float, lon: float,
                 path: str = CACHE_PATH, fetched_at: Optional[str] = None) -> dict:
    """Сохранить ответ API с метаданными city, lat, lon и fetched_at."""
    payload = {
        "city": city,
        "lat": float(lat),
        "lon": float(lon),
        "fetched_at": fetched_at or now_iso(),
        "weather": weather,
    }
    save_to_file(payload, path)
    return payload


def read_weather(path: str = CACHE_PATH) -> dict:
    """Кэш погоды или пустой словарь, если файла нет либо он испорчен."""
    if not os.path.exists(path):
        return {}
    try:
        data = read_from_file(path)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def fetched_datetime(payload: dict) -> Optional[datetime]:
    """Момент fetched_at из кэша как datetime с часовым поясом или None."""
    raw = (payload or {}).get("fetched_at")
    if not raw:
        return None
    try:
        moment = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def cache_age_hours(path: str = CACHE_PATH, payload: Optional[dict] = None) -> Optional[float]:
    """Возраст кэша в часах по fetched_at, иначе по времени изменения файла."""
    if payload is None:
        payload = read_weather(path)
    moment = fetched_datetime(payload)
    if moment is not None:
        seconds = (datetime.now(timezone.utc) - moment).total_seconds()
        return max(0.0, seconds / 3600.0)
    try:
        seconds = time.time() - os.path.getmtime(path)
    except OSError:
        return None
    return max(0.0, seconds / 3600.0)


def cache_is_fresh(path: str = CACHE_PATH, max_age_hours: float = CACHE_TTL_HOURS,
                   payload: Optional[dict] = None) -> bool:
    """True, если кэш существует и его возраст меньше max_age_hours часов."""
    age = cache_age_hours(path, payload)
    return age is not None and age < max_age_hours
