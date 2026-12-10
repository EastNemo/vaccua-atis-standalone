import os
import math
import threading
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import requests

from database import get_airport
from services.services import cloud_type_convertor, clouds_base_calc


def format_date(raw_date):
    date_parts = raw_date.split('-')
    date_day_time = date_parts[2]
    date_parts = date_day_time.split('T')
    date = f"{date_parts[0]}{date_parts[1].split(':')[0]}{date_parts[1].split(':')[1]}"
    return date


class BasicWeatherInfo:
    """MET Norway weather source.

    MET Norway explicitly asks clients to respect the response Expires header.
    A small source-level cache is therefore kept here in addition to the
    application-level 30 minute METAR cache.
    """

    _response_cache = {}
    _cache_lock = threading.Lock()

    def __init__(self, icao):
        self.__last_updated = None
        self.__data = None

        self.__temperature = None
        self.__pressure = None
        self.__dewpoint = None
        self.__relative_humidity = None
        self.__wind = None
        self.__wind_direction = None
        self.__wind_speed = None
        self.__clouds = None
        self.__clouds_base_altitude = None

        airport = get_airport(icao)
        lat = airport.latitude
        lon = airport.longitude
        self.__url = f'https://api.met.no/weatherapi/locationforecast/2.0/complete?lat={lat}&lon={lon}'

        print('[BASIC_WEATHER_INFO] Initialization complete')

    def request_handler(self):
        now = datetime.now(timezone.utc)

        with self._cache_lock:
            cached = self._response_cache.get(self.__url)

        if cached is not None:
            expires_at = cached.get("expires_at")

            if expires_at is not None and now < expires_at:
                self.__last_updated = cached["last_updated"]
                self.__data = cached["data"].copy()
                print('[BASIC_WEATHER_INFO] Using MET Norway response cache')
                return

        headers = {
            "User-Agent": os.environ["MET_NORWAY_USER_AGENT"]
        }

        response = requests.get(self.__url, headers=headers, timeout=60)
        response.raise_for_status()

        timeseries = response.json()['properties']['timeseries'][0]
        self.__last_updated = format_date(timeseries['time'])
        self.__data = timeseries["data"]["instant"]["details"]

        expires_at = None
        expires_header = response.headers.get("Expires")

        if expires_header:
            try:
                expires_at = parsedate_to_datetime(expires_header)
                if expires_at.tzinfo is None:
                    expires_at = expires_at.replace(tzinfo=timezone.utc)
                else:
                    expires_at = expires_at.astimezone(timezone.utc)
            except (TypeError, ValueError, OverflowError):
                expires_at = None

        with self._cache_lock:
            self._response_cache[self.__url] = {
                "last_updated": self.__last_updated,
                "data": self.__data.copy(),
                "expires_at": expires_at
            }

        print('[BASIC_WEATHER_INFO] Request complete')

    def data_analyzer(self):
        self.temperature_refactor()
        self.pressure_refactor()
        self.relative_humidity_refactor()
        self.dewpoint_refactor()
        self.clouds_refactor()
        self.wind_refactor()

        if self.__temperature is not None and self.__dewpoint is not None:
            self.__clouds_base_altitude = clouds_base_calc(
                self.__temperature,
                self.__dewpoint
            )

        print(
            '[BASIC_WEATHER_INFO] Analyzing data... Achieved raw data: '
            f'temperature: {self.__temperature} '
            f'dew point: {self.__dewpoint} '
            f'qnh: {self.__pressure} '
            f'humidity {self.__relative_humidity} '
            f'clouds: {self.__clouds} at {self.__clouds_base_altitude} '
            f'wind: {self.__wind}'
        )

    def temperature_refactor(self):
        self.__temperature = self.__data.get("air_temperature")

    def pressure_refactor(self):
        self.__pressure = self.__data.get("air_pressure_at_sea_level")

    def relative_humidity_refactor(self):
        self.__relative_humidity = self.__data.get("relative_humidity")

    def dewpoint_refactor(self):
        dewpoint = self.__data.get("dew_point_temperature")

        if dewpoint is None:
            dewpoint = self.calculate_dewpoint()

        self.__dewpoint = dewpoint

    def wind_refactor(self):
        raw_direction = self.__data.get("wind_from_direction")
        raw_speed = self.__data.get("wind_speed", 0)

        self.__wind_direction = raw_direction
        self.__wind_speed = raw_speed

        print(
            f"[BASIC_INFO] Wind direction: {raw_direction}, "
            f"wind speed: {raw_speed}"
        )

        try:
            numeric_speed = float(raw_speed)
        except (TypeError, ValueError):
            numeric_speed = 0.0

        # METAR calm wind threshold.
        if numeric_speed < 0.5:
            self.__wind = "00000"
            return

        reported_speed = math.floor(numeric_speed + 0.5)

        if raw_direction is None:
            direction_code = "VRB"
        else:
            # Surface wind direction is reported to the nearest 10 degrees.
            direction = float(raw_direction) % 360
            reported_direction = int(math.floor((direction + 5) / 10) * 10)

            if reported_direction == 0:
                reported_direction = 360
            elif reported_direction > 360:
                reported_direction = 360

            direction_code = f"{reported_direction:03d}"

        # Keep the current internal five-character layout used by
        # SurfaceWindComponent. Speeds >= 50 are converted to P49 there.
        reported_speed = min(reported_speed, 99)
        self.__wind = f"{direction_code}{reported_speed:02d}"

    def clouds_refactor(self):
        cloud_fraction = self.__data.get('cloud_area_fraction')

        if cloud_fraction is None:
            self.__clouds = 'NA'
            return

        self.__clouds = round(cloud_fraction)
        self.__clouds = cloud_type_convertor(self.__clouds)

    # Assistant functions

    def calculate_dewpoint(self):
        if (
            self.__temperature is not None
            and self.__relative_humidity is not None
        ):
            return self.__temperature - ((100 - self.__relative_humidity) / 5)

        return None

    @property
    def temperature(self):
        return self.__temperature

    @property
    def pressure(self):
        return self.__pressure

    @property
    def dewpoint(self):
        return self.__dewpoint

    @property
    def relative_humidity(self):
        return self.__relative_humidity

    @property
    def wind(self):
        return self.__wind

    @property
    def wind_direction(self):
        return self.__wind_direction

    @property
    def wind_speed(self):
        return self.__wind_speed

    @property
    def last_updated(self):
        return self.__last_updated

    @property
    def clouds(self):
        return self.__clouds
