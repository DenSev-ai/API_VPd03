"""Самопроверка проекта по критериям ДЗ VPd03, запуск: python checks.py.

Проверки неинтерактивные. Сетевые ответы подменяются заглушками, живые
запросы к OpenWeather выполняются только при заданном API_KEY, файлы кэша
проверок лежат во временной папке и рабочий weather_cache.json не меняют.
"""
import contextlib
import inspect
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from unittest import mock

import requests

import api_client
import cli
import console
import storage
import weather_app

console.setup()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TMP_DIR = tempfile.mkdtemp(prefix="vpd03_checks_")
FAKE_KEY = "test-key-without-secret"
KEY_LIKE = re.compile(r"[0-9a-fA-F]{32}")
WEATHER_LINE = re.compile(r"^Погода в .+: -?\d+\.\d°C, .+$")


class Skip(Exception):
    """Проверка пропущена, причина печатается в отчёте."""


class FakeResponse:
    """Заглушка requests.Response со статусом и телом JSON."""

    def __init__(self, status_code: int, payload=None):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        if self._payload is None:
            raise ValueError("в заглушке нет тела ответа")
        return self._payload


def tmp_path(name: str) -> str:
    """Путь к отдельному файлу кэша для проверки."""
    return os.path.join(TMP_DIR, name)


def fake_get(responses, seen=None):
    """Функция вместо requests.get, отдаёт заранее заданные ответы по очереди."""
    queue = list(responses)

    def get(url, params=None, timeout=None):
        if seen is not None:
            seen.append({"url": url, "params": dict(params or {}), "timeout": timeout})
        if not queue:
            raise AssertionError("заглушка не ожидала ещё одного запроса")
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    return get


def collecting_sleep(delays: list):
    """Функция паузы, которая записывает длительности вместо ожидания."""

    def sleep(seconds):
        delays.append(seconds)

    return sleep


def captured(func, *args, answers=None, **kwargs):
    """Выполнить функцию, вернуть её результат и напечатанный текст."""
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        if answers is None:
            code = func(*args, **kwargs)
        else:
            with mock.patch("builtins.input", side_effect=list(answers)):
                code = func(*args, **kwargs)
    return code, buffer.getvalue()


def sample_weather():
    """Небольшой ответ Current Weather для заглушек."""
    return {
        "coord": {"lon": 37.6178, "lat": 55.7504},
        "weather": [{"description": "пасмурно"}],
        "main": {"temp": 12.4, "feels_like": 11.1},
        "name": "Moscow",
    }


@contextlib.contextmanager
def patched_network(*responses, seen=None):
    """Заглушки вместо requests.get и отключённая реальная пауза между повторами."""
    with mock.patch.object(api_client.requests, "get", fake_get(responses, seen)), \
            mock.patch("time.sleep", lambda seconds: None):
        yield


@contextlib.contextmanager
def fake_key():
    """Проверочный ключ вместо значения из .env на время проверки."""
    with mock.patch.object(weather_app, "API_KEY", FAKE_KEY):
        yield


def read_text(name: str) -> str:
    """Текст файла проекта в UTF-8."""
    with open(os.path.join(BASE_DIR, name), encoding="utf-8") as file:
        return file.read()


def check_env_files():
    ignore = read_text(".gitignore").splitlines()
    ignore_clean = [line.strip() for line in ignore if line.strip()]
    example = read_text(".env.example")
    requirements = read_text("requirements.txt")
    ok = (".env" in ignore_clean and "venv/" in ignore_clean and "__pycache__/" in ignore_clean
          and "API_KEY=" in example and "requests" in requirements
          and "python-dotenv" in requirements)
    return ok, (f".gitignore: {ignore_clean}; .env.example содержит API_KEY=: "
                f"{'API_KEY=' in example}; requirements: {requirements.split()}")


def check_key_loading():
    source = read_text("weather_app.py")
    needles = ["from dotenv import load_dotenv", "load_dotenv()", 'API_KEY = os.getenv("API_KEY")']
    missing = [needle for needle in needles if needle not in source]
    ok = not missing
    return ok, ("строки загрузки ключа на месте" if ok else f"нет строк: {missing}")


def check_signatures():
    sig_geo = inspect.signature(weather_app.get_coordinates)
    sig_weather = inspect.signature(weather_app.get_weather_by_coordinates)
    geo_params = list(sig_geo.parameters)
    weather_params = list(sig_weather.parameters)
    geo_ok = (geo_params == ["city"]
              and sig_geo.parameters["city"].annotation is str
              and sig_geo.return_annotation == tuple[float, float])
    weather_ok = (weather_params == ["lat", "lon"]
                  and sig_weather.parameters["lat"].annotation is float
                  and sig_weather.parameters["lon"].annotation is float
                  and sig_weather.return_annotation is dict)
    ok = geo_ok and weather_ok
    return ok, f"get_coordinates{sig_geo}; get_weather_by_coordinates{sig_weather}"


def check_geocoding_request():
    seen = []
    answer = [{"name": "Москва", "lat": 55.7504, "lon": 37.6178}]
    with patched_network(FakeResponse(200, answer), seen=seen), fake_key():
        lat, lon = weather_app.get_coordinates("Москва")
    params = seen[0]["params"]
    ok = (seen[0]["url"] == api_client.GEOCODE_URL
          and params.get("q") == "Москва" and params.get("limit") == 1
          and params.get("lang") == "ru" and params.get("appid") == FAKE_KEY
          and (lat, lon) == (55.7504, 37.6178))
    return ok, f"URL {seen[0]['url']}, параметры {params}, результат {(lat, lon)}"


def check_weather_request():
    seen = []
    with patched_network(FakeResponse(200, sample_weather()), seen=seen), fake_key():
        weather = weather_app.get_weather_by_coordinates(55.7504, 37.6178)
    params = seen[0]["params"]
    ok = (seen[0]["url"] == api_client.WEATHER_URL
          and params.get("lat") == 55.7504 and params.get("lon") == 37.6178
          and params.get("units") == "metric" and params.get("lang") == "ru"
          and params.get("appid") == FAKE_KEY and weather.get("name") == "Moscow")
    return ok, f"URL {seen[0]['url']}, параметры {params}"


def check_no_key_in_code():
    findings = []
    for name in sorted(os.listdir(BASE_DIR)):
        if not name.endswith(".py"):
            continue
        for line_no, line in enumerate(read_text(name).splitlines(), 1):
            if KEY_LIKE.search(line):
                findings.append(f"{name}:{line_no}")
    if KEY_LIKE.search(read_text(".env.example")):
        findings.append(".env.example")
    key = (weather_app.API_KEY or "").strip()
    if len(key) >= 8:
        for name in sorted(os.listdir(BASE_DIR)):
            if name.endswith(".py") and key in read_text(name):
                findings.append(f"{name}: значение ключа из .env")
    ok = not findings
    detail = ("в файлах кода нет строки из 32 hex-символов и значения ключа"
              if ok else f"найдено: {findings}")
    return ok, detail


def check_weather_line():
    line = weather_app.weather_line("Москва", sample_weather())
    empty = weather_app.weather_line("Москва", {})
    ok = line == "Погода в Москва: 12.4°C, пасмурно" and "°C" in empty
    return ok, f"строка: {line}; пустой ответ: {empty}"



def check_city_not_found():
    path = tmp_path("not_found.json")
    with patched_network(FakeResponse(200, [])), fake_key():
        raised, message = False, "исключение не поднято"
        try:
            weather_app.get_coordinates("Городкоторогонет")
        except api_client.CityNotFoundError as exc:
            raised, message = True, str(exc)
    with patched_network(FakeResponse(200, [])), fake_key():
        code, text = captured(cli.show_city_weather, "Городкоторогонет",
                              path=path, interactive=False)
    lines = text.strip().splitlines()
    ok = raised and "не найден" in message and code == 1 and "не найден" in text
    ok = ok and "Traceback" not in text and bool(lines)
    return ok, f"исключение: {message}; первая строка CLI: {lines[0] if lines else 'нет вывода'}"


def check_invalid_key():
    path = tmp_path("invalid_key.json")
    answer = FakeResponse(401, {"cod": 401, "message": "Invalid API key"})
    with patched_network(answer), fake_key():
        raised, message = False, "исключение не поднято"
        try:
            weather_app.get_coordinates("Москва")
        except api_client.InvalidAPIKeyError as exc:
            raised, message = True, str(exc)
    with patched_network(answer), fake_key():
        code, text = captured(cli.show_city_weather, "Москва", path=path, interactive=False)
    lines = text.strip().splitlines()
    ok = raised and "401" in message and "API-ключ" in message and code == 1
    ok = ok and "401" in text and "Traceback" not in text and bool(lines)
    return ok, f"исключение: {message}; первая строка CLI: {lines[0] if lines else 'нет вывода'}"


def check_status_error():
    path = tmp_path("status_error.json")
    with patched_network(FakeResponse(500)), fake_key():
        raised, message = False, "исключение не поднято"
        try:
            weather_app.get_weather_by_coordinates(55.75, 37.62)
        except api_client.OpenWeatherError as exc:
            raised, message = True, str(exc)
    with patched_network(FakeResponse(500)), fake_key():
        code, text = captured(cli.show_coords_weather, "55.75", "37.62",
                              path=path, interactive=False)
    lines = text.strip().splitlines()
    ok = raised and "статус 500" in message and code == 1
    ok = ok and "Traceback" not in text and bool(lines)
    return ok, f"исключение: {message}; первая строка CLI: {lines[0] if lines else 'нет вывода'}"


def check_missing_api_key():
    path = tmp_path("no_key.json")
    with patched_network(), mock.patch.object(weather_app, "API_KEY", ""):
        code, text = captured(cli.show_city_weather, "Москва", path=path, interactive=False)
    lines = text.strip().splitlines()
    ok = code == 1 and "API_KEY" in text and "Traceback" not in text and bool(lines)
    return ok, f"код возврата {code}, первая строка: {lines[0] if lines else 'нет вывода'}"


def check_retry_429():
    delays = []
    fine = FakeResponse(200, [{"lat": 55.7504, "lon": 37.6178}])
    with patched_network(FakeResponse(429), FakeResponse(429), fine):
        found = api_client.geocode_city("Москва", FAKE_KEY, sleep=collecting_sleep(delays))
    delays_off = []
    with patched_network(*[FakeResponse(429)] * 4):
        raised, message = False, "исключение не поднято"
        try:
            api_client.geocode_city("Москва", FAKE_KEY, sleep=collecting_sleep(delays_off))
        except api_client.RateLimitError as exc:
            raised, message = True, str(exc)
    ok = (delays == [1, 2] and len(found) == 1 and raised
          and delays_off == [1, 2, 4] and "429" in message)
    return ok, (f"успех после двух 429, паузы {delays}; после четырёх 429 паузы "
                f"{delays_off}, текст: {message}")


def check_retry_network():
    delays = []
    fine = FakeResponse(200, sample_weather())
    with patched_network(requests.ConnectionError("тестовый обрыв"), fine):
        weather = api_client.fetch_current_weather(55.75, 37.62, FAKE_KEY,
                                                   sleep=collecting_sleep(delays))
    delays_off = []
    with patched_network(*[requests.ConnectionError("тестовый обрыв")] * 4):
        raised, message = False, "исключение не поднято"
        try:
            api_client.fetch_current_weather(55.75, 37.62, FAKE_KEY,
                                            sleep=collecting_sleep(delays_off))
        except api_client.OpenWeatherError as exc:
            raised, message = True, str(exc)
    ok = (delays == [1] and weather.get("name") == "Moscow" and raised
          and delays_off == [1, 2, 4] and "сеть недоступна" in message)
    return ok, (f"паузы при одном сбое {delays}; при четырёх сбоях {delays_off}, "
                f"текст: {message}")



def check_cache_metadata():
    path = tmp_path("weather_cache.json")
    payload = storage.save_weather(sample_weather(), "Москва", 55.7504, 37.6178, path=path)
    raw = read_text(path)
    back = storage.read_from_file(path)
    age = storage.cache_age_hours(path, back)
    ok = (set(storage.META_FIELDS) <= set(payload) and back == payload
          and "Москва" in raw and '\n    "city"' in raw
          and age is not None and age < 0.01 and storage.cache_is_fresh(path, payload=back)
          and back["weather"]["main"]["temp"] == 12.4)
    return ok, (f"метаданные {[field for field in storage.META_FIELDS if field in back]}, "
                f"возраст {age:.4f} ч, размер файла {os.path.getsize(path)} байт")


def check_offer_cache_fresh():
    path = tmp_path("fresh_cache.json")
    storage.save_weather(sample_weather(), "Москва", 55.7504, 37.6178, path=path)
    failure = [requests.ConnectionError("тестовый обрыв")] * 4
    with patched_network(*failure), fake_key():
        code_flag, text_flag = captured(cli.show_city_weather, "Москва",
                                        path=path, interactive=False)
    with patched_network(*failure), fake_key():
        code_yes, text_yes = captured(cli.show_city_weather, "Москва",
                                      path=path, interactive=True, answers=["y"])
    ok = (code_flag == 1 and "Вывод из кэша: python main.py --cache" in text_flag
          and code_yes == 0 and "Погода в Москва: 12.4°C, пасмурно" in text_yes)
    return ok, (f"без меню: код {code_flag}, строка «Вывод из кэша: python main.py --cache» "
                f"в выводе; с ответом y: код {code_yes}, строка из кэша напечатана")


def check_offer_cache_stale():
    path = tmp_path("stale_cache.json")
    old = (datetime.now(timezone.utc) - timedelta(hours=4)).isoformat(timespec="seconds")
    storage.save_weather(sample_weather(), "Москва", 55.7504, 37.6178,
                         path=path, fetched_at=old)
    failure = [requests.ConnectionError("тестовый обрыв")] * 4
    with patched_network(*failure), fake_key():
        code, text = captured(cli.show_city_weather, "Москва", path=path, interactive=True)
    ok = code == 1 and "старше 3 ч" in text and "Погода в Москва" not in text
    return ok, f"код возврата {code}, сообщение про возраст кэша в выводе: {'старше 3 ч' in text}"


def check_menu_modes():
    weather = FakeResponse(200, sample_weather())
    geocode = FakeResponse(200, [{"name": "Москва", "lat": 55.7504, "lon": 37.6178}])
    previous = os.getcwd()
    os.chdir(TMP_DIR)
    try:
        with patched_network(geocode, weather), fake_key():
            code_city, text_city = captured(cli.interactive, answers=["1", "Москва", "0"])
        with patched_network(FakeResponse(200, sample_weather())), fake_key():
            code_coords, text_coords = captured(cli.interactive,
                                                answers=["2", "55,7504", "37,6178", "0"])
    finally:
        os.chdir(previous)
    ok = (code_city == 0 and "Погода в Москва: 12.4°C, пасмурно" in text_city
          and "Выход из программы" in text_city
          and code_coords == 0 and "Погода в Moscow: 12.4°C, пасмурно" in text_coords)
    return ok, (f"режим 1: код {code_city}; режим 2: код {code_coords}; "
                f"меню на экране: {'Меню погоды OpenWeatherMap' in text_city}")


def check_modules():
    expected = {
        "weather_app.py": ["def get_coordinates(", "def get_weather_by_coordinates(",
                           "def get_current_weather(", 'if __name__ == "__main__":'],
        "api_client.py": ["def request_json(", "def geocode_city(", "def fetch_current_weather("],
        "storage.py": ["def save_weather(", "def read_weather(", "def cache_is_fresh("],
        "cli.py": ["def interactive(", "def main("],
        "main.py": ["from cli import main"],
        "console.py": ["def setup("],
    }
    missing = []
    for name, needles in expected.items():
        full = os.path.join(BASE_DIR, name)
        if not os.path.exists(full):
            missing.append(name)
            continue
        source = read_text(name)
        for needle in needles:
            if needle not in source:
                missing.append(f"{name}: {needle}")
    ok = not missing
    return ok, ("модули weather_app, api_client, storage, cli, console, main на месте"
                if ok else f"не найдено: {missing}")


def check_git_files():
    if not os.path.isdir(os.path.join(BASE_DIR, ".git")):
        raise Skip("репозиторий git ещё не создан")
    result = subprocess.run(["git", "ls-files"], cwd=BASE_DIR,
                            capture_output=True, text=True, encoding="utf-8")
    if result.returncode != 0:
        raise Skip("git ls-files не выполнился")
    files = result.stdout.split()
    ok = ".env" not in files and ".env.example" in files
    return ok, (f".env в индексе: {'.env' in files}, .env.example в индексе: "
                f"{'.env.example' in files}, файлов в индексе: {len(files)}")



def require_live_key() -> str:
    """Ключ для живых проверок или пропуск с причиной."""
    if not os.path.exists(os.path.join(BASE_DIR, ".env")):
        raise Skip("файл .env отсутствует, живой запрос к OpenWeather не выполнялся")
    key = (weather_app.API_KEY or "").strip()
    if not key:
        raise Skip("API_KEY не задан в .env, живой запрос к OpenWeather не выполнялся")
    return key


def check_live_geocode():
    require_live_key()
    lat, lon = weather_app.get_coordinates("Москва")
    weather = weather_app.get_weather_by_coordinates(lat, lon)
    line = weather_app.weather_line("Москва", weather)
    temp = (weather.get("main") or {}).get("temp")
    ok = (-90 <= lat <= 90 and -180 <= lon <= 180
          and isinstance(temp, (int, float)) and bool(weather.get("weather"))
          and WEATHER_LINE.match(line) is not None)
    return ok, (f"координаты {lat}, {lon}; {line}; город в ответе сервиса "
                f"{weather.get('name')}")


def check_live_cli_city():
    require_live_key()
    path = tmp_path("live_cache.json")
    code, text = captured(cli.show_city_weather, "Москва", path=path, interactive=False)
    payload = storage.read_weather(path)
    lines = text.strip().splitlines()
    first = lines[0] if lines else "нет вывода"
    ok = (code == 0 and WEATHER_LINE.match(first) is not None
          and bool(payload) and set(storage.META_FIELDS) <= set(payload))
    meta = [field for field in storage.META_FIELDS if field in payload]
    return ok, f"код {code}, первая строка: {first}; метаданные кэша: {meta}"


CHECKS = [
    ("1. .env.example, .gitignore и requirements.txt по заданию", check_env_files),
    ("2. weather_app.py: load_dotenv, API_KEY = os.getenv и точка входа", check_key_loading),
    ("3. Сигнатуры get_coordinates и get_weather_by_coordinates", check_signatures),
    ("4. Geocoding: адрес endpoint, limit=1 и lang=ru", check_geocoding_request),
    ("5. Current Weather: units=metric, lang=ru, lat и lon", check_weather_request),
    ("6. В коде нет литерального ключа из 32 hex-символов", check_no_key_in_code),
    ("7. Строка «Погода в <город>: <температура>°C, <описание>»", check_weather_line),
    ("8. Пустой ответ геокодинга, сообщение без стектрейса", check_city_not_found),
    ("9. Невалидный ключ, статус 401, сообщение без стектрейса", check_invalid_key),
    ("10. Статус 500, сообщение без стектрейса", check_status_error),
    ("11. Пустой API_KEY, сообщение без стектрейса", check_missing_api_key),
    ("12. Повторы при 429, паузы 1, 2 и 4 секунды", check_retry_429),
    ("13. Повторы при сетевых сбоях, паузы 1, 2 и 4 секунды", check_retry_network),
    ("14. Кэш weather_cache.json: city, lat, lon, fetched_at, UTF-8 и indent 4",
     check_cache_metadata),
    ("15. Свежий кэш, предложение вывести данные после сетевой ошибки",
     check_offer_cache_fresh),
    ("16. Кэш старше трёх часов, выводить его нельзя", check_offer_cache_stale),
    ("17. Меню 1, 2, 0: город, координаты, выход", check_menu_modes),
    ("18. Модули weather_app, api_client, storage, cli, console и main", check_modules),
    ("19. .env отсутствует в индексе git, .env.example на месте", check_git_files),
    ("20. Живой запрос, координаты Москвы и текущая погода", check_live_geocode),
    ("21. Живой прогон CLI, строка погоды и запись кэша", check_live_cli_city),
]


def main() -> int:
    print("Самопроверка ДЗ VPd03 «Авторизация и ключи»\n")
    passed = 0
    checked = 0
    skipped = []
    for title, func in CHECKS:
        try:
            ok, detail = func()
        except Skip as exc:
            skipped.append(title)
            print(f"[SKIP] {title}\n       {exc}")
            continue
        except Exception as exc:  # проверка не должна ронять весь прогон
            ok, detail = False, f"исключение {type(exc).__name__}: {exc}"
        checked += 1
        passed += int(ok)
        print(f"[{'OK  ' if ok else 'FAIL'}] {title}\n       {detail}")
    tail = f", пропущено {len(skipped)}" if skipped else ""
    print(f"\nИтог: пройдено {passed} из {checked} проверок{tail}")
    shutil.rmtree(TMP_DIR, ignore_errors=True)
    return 0 if passed == checked else 1


if __name__ == "__main__":
    sys.exit(main())

