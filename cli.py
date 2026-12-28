"""Интерфейс погодного приложения: интерактивное меню и флаги командной строки.

Меню закрывает пункт 5 среднего уровня ДЗ VPd03 (режимы 1, 2, 0),
предложение вывести кэш при сетевой ошибке — пункт 6.
Флаги: --city CITY, --coords LAT LON, --cache, --help.
"""
import sys
from typing import Optional

import console
import storage
import weather_app
from storage import CACHE_PATH, CACHE_TTL_HOURS

console.setup()

MENU = """
Меню погоды OpenWeatherMap:
  1 — Погода по названию города
  2 — Погода по координатам
  0 — Выход
"""

HELP = """Погода OpenWeatherMap, ДЗ VPd03.

Запуск без аргументов открывает меню с пунктами 1, 2, 0.
  python main.py --city Москва              погода по названию города
  python main.py --coords 55.7558 37.6173   погода по координатам
  python main.py --cache                    вывод последнего ответа из кэша
  python main.py --help                     эта справка
  python checks.py                          самопроверка по критериям задания
"""


def print_weather(payload: dict, source: str) -> None:
    """Печать строки погоды и служебных подробностей ответа."""
    weather = payload.get("weather") or {}
    city = payload.get("city") or weather.get("name") or "без названия"
    print(weather_app.weather_line(city, weather))
    print(f"Координаты: {payload.get('lat')}, {payload.get('lon')}")
    print(f"Город в ответе сервиса: {weather.get('name', 'нет данных')}")
    print(f"Время ответа: {payload.get('fetched_at', 'нет данных')}")
    print(f"Источник: {source}")


def offer_cache(interactive: bool = True, path: str = CACHE_PATH) -> int:
    """Предложить вывод кэша после сетевой ошибки, если кэшу меньше трёх часов."""
    payload = storage.read_weather(path)
    age = storage.cache_age_hours(path, payload)
    if not payload or age is None:
        print("Кэш weather_cache.json пуст, выводить нечего")
        return 1
    if age >= CACHE_TTL_HOURS:
        print(f"Кэш старше {CACHE_TTL_HOURS} ч, возраст {age:.2f} ч, выводить его нельзя")
        return 1
    if not interactive:
        print(f"В кэше есть ответ для «{payload.get('city')}» возрастом {age:.2f} ч. "
              f"Вывод из кэша: python main.py --cache")
        return 1
    try:
        answer = input(f"В кэше есть ответ для «{payload.get('city')}» возрастом "
                       f"{age:.2f} ч. Вывести его из кэша? [y/N]: ")
    except EOFError:
        print()
        return 1
    if answer.strip().lower() not in ("y", "yes", "д", "да"):
        return 1
    print_weather(payload, source=f"кэш weather_cache.json, возраст {age:.2f} ч")
    return 0


def store_and_print(weather: dict, city: str, path: str = CACHE_PATH) -> int:
    """Сохранить ответ в кэш и напечатать строку погоды."""
    coord = weather.get("coord") or {}
    payload = storage.save_weather(weather, city=city, lat=coord.get("lat", 0.0),
                                   lon=coord.get("lon", 0.0), path=path)
    print_weather(payload, source="свежий ответ api.openweathermap.org")
    return 0


def parse_coordinate(text: str, title: str, low: float, high: float) -> Optional[float]:
    """Преобразовать введённую координату в float, запятая тоже годится."""
    cleaned = "" if text is None else str(text).strip().replace(",", ".")
    try:
        value = float(cleaned)
    except ValueError:
        print(f"Ошибка ввода. Причина: {title} «{text}» не является числом")
        return None
    if not low <= value <= high:
        print(f"Ошибка ввода. Причина: {title} {value} вне диапазона от {low} до {high}")
        return None
    return value


def show_city_weather(city: str, path: str = CACHE_PATH, interactive: bool = True) -> int:
    """Погода по названию города с сохранением успешного ответа в кэш."""
    name = (city or "").strip()
    if not name:
        print("Ошибка ввода. Причина: название города пустое")
        return 1
    try:
        weather = weather_app.get_current_weather(city=name)
    except weather_app.WeatherError as exc:
        print(f"Ошибка запроса погоды. Причина: {exc}")
        return offer_cache(interactive=interactive, path=path)
    return store_and_print(weather, name, path)


def show_coords_weather(lat_text, lon_text, path: str = CACHE_PATH,
                        interactive: bool = True) -> int:
    """Погода по координатам с сохранением успешного ответа в кэш."""
    lat = parse_coordinate(lat_text, "широта", -90, 90)
    if lat is None:
        return 1
    lon = parse_coordinate(lon_text, "долгота", -180, 180)
    if lon is None:
        return 1
    try:
        weather = weather_app.get_current_weather(latitude=lat, longitude=lon)
    except weather_app.WeatherError as exc:
        print(f"Ошибка запроса погоды. Причина: {exc}")
        return offer_cache(interactive=interactive, path=path)
    city = weather.get("name") or f"{lat}, {lon}"
    return store_and_print(weather, city, path)


def show_cache(path: str = CACHE_PATH) -> int:
    """Вывод последнего успешного ответа из weather_cache.json."""
    payload = storage.read_weather(path)
    if not payload:
        print("Ошибка чтения кэша. Причина: файл weather_cache.json отсутствует или испорчен")
        return 1
    age = storage.cache_age_hours(path, payload)
    age_text = "неизвестен" if age is None else f"{age:.2f} ч"
    print_weather(payload, source=f"кэш weather_cache.json, возраст {age_text}")
    return 0


def interactive() -> int:
    """Интерактивное меню с пунктами 1, 2, 0."""
    while True:
        print(MENU)
        try:
            choice = input("Выберите пункт: ").strip()
        except EOFError:
            print()
            return 0
        if choice == "0":
            print("Выход из программы")
            return 0
        if choice == "1":
            try:
                city = input("Название города, например Москва: ")
            except EOFError:
                print()
                return 0
            show_city_weather(city)
            continue
        if choice == "2":
            try:
                lat_text = input("Широта, например 55.7558: ")
                lon_text = input("Долгота, например 37.6173: ")
            except EOFError:
                print()
                return 0
            show_coords_weather(lat_text, lon_text)
            continue
        print(f"Неизвестный пункт меню: «{choice}»")


def main(argv=None) -> int:
    """Точка входа CLI: разбор флагов или интерактивное меню."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("--help", "-h"):
        print(HELP)
        return 0
    if args and args[0] == "--city":
        if len(args) < 2:
            print("Причина: после --city не указано название города")
            return 1
        return show_city_weather(args[1], interactive=False)
    if args and args[0] == "--coords":
        if len(args) < 3:
            print("Причина: формат вызова --coords LAT LON, например --coords 55.7558 37.6173")
            return 1
        return show_coords_weather(args[1], args[2], interactive=False)
    if args and args[0] == "--cache":
        return show_cache()
    if args:
        print(f"Неизвестный аргумент: {args[0]}. Справка: python main.py --help")
        return 1
    return interactive()
