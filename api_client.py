"""HTTP-запросы к OpenWeather: геокодинг и текущая погода.

Модуль держит сетевую часть ДЗ VPd03. Здесь адреса endpoint, повторы при 429
и временных сетевых сбоях с паузами 1, 2 и 4 секунды, разбор кодов ответа.
Ключ приходит параметром appid и в сообщения об ошибках не попадает.
"""
import time
from typing import Union

import requests

GEOCODE_URL = "https://api.openweathermap.org/geo/1.0/direct"
WEATHER_URL = "https://api.openweathermap.org/data/2.5/weather"
TIMEOUT_SECONDS = 10
RETRY_DELAYS = (1, 2, 4)
RETRY_COUNT = len(RETRY_DELAYS)
INVALID_KEY_REASON = (
    "API-ключ не принят сервисом, статус 401. Возможные причины: ключ указан "
    "с ошибкой в .env или новый ключ ещё не активирован на стороне OpenWeather")


class OpenWeatherError(Exception):
    """Ошибка запроса к OpenWeather с понятным текстом для консоли."""


class InvalidAPIKeyError(OpenWeatherError):
    """Сервис отклонил ключ, статус 401."""


class RateLimitError(OpenWeatherError):
    """Лимит запросов исчерпан, повторы не помогли."""


class CityNotFoundError(OpenWeatherError):
    """Геокодинг не нашёл ни одного города с таким названием."""


def request_json(url: str, params: dict, sleep=None) -> Union[dict, list]:
    """GET с повторами при 429 и сетевых сбоях, возврат разобранного JSON.

    Повторов не больше трёх, паузы между попытками 1, 2 и 4 секунды.
    Параметр sleep подменяется в самопроверке, чтобы не ждать вживую.
    """
    pause = time.sleep if sleep is None else sleep
    last_reason = ""
    last_error = OpenWeatherError
    for attempt in range(RETRY_COUNT + 1):
        if attempt:
            pause(RETRY_DELAYS[attempt - 1])
        try:
            response = requests.get(url, params=params, timeout=TIMEOUT_SECONDS)
        except requests.RequestException as exc:
            last_reason = f"сеть недоступна, {type(exc).__name__}: {exc}"
            last_error = OpenWeatherError
            continue
        if response.status_code == 200:
            try:
                return response.json()
            except ValueError:
                raise OpenWeatherError("ответ сервиса пришёл не в формате JSON")
        if response.status_code == 401:
            raise InvalidAPIKeyError(INVALID_KEY_REASON)
        if response.status_code == 429:
            last_reason = "сервис вернул статус 429, лимит запросов исчерпан"
            last_error = RateLimitError
            continue
        raise OpenWeatherError(f"сервис вернул статус {response.status_code}")
    raise last_error(f"{last_reason}, повторов сделано {RETRY_COUNT}")


def geocode_city(city: str, api_key: str, sleep=None) -> list:
    """Список найденных городов из Geocoding API, параметры limit=1 и lang=ru."""
    params = {"q": city, "limit": 1, "lang": "ru", "appid": api_key}
    data = request_json(GEOCODE_URL, params, sleep=sleep)
    if not isinstance(data, list):
        raise OpenWeatherError("геокодинг вернул не список городов")
    return data


def fetch_current_weather(lat: float, lon: float, api_key: str, sleep=None) -> dict:
    """Текущая погода по координатам, параметры units=metric и lang=ru."""
    params = {"lat": lat, "lon": lon, "appid": api_key, "units": "metric", "lang": "ru"}
    data = request_json(WEATHER_URL, params, sleep=sleep)
    if not isinstance(data, dict):
        raise OpenWeatherError("сервис погоды вернул не словарь")
    return data
