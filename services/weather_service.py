import threading
from datetime import datetime, timedelta, timezone

from api.weather.basic_weather_info import BasicWeatherInfo
from api.weather.open_meteo_info import OpenMeteoInfo
from api.weather.precipitation_finder import PrecipitationsFinder
from domain.models import WeatherSnapshot
from metar.metar_generator import MetarGenerator
from services.memory_monitor import log_memory


WEATHER_AIRPORTS = (
    "UKBB",
    "UKKK",
    "UKLL",
    "UKOO",
    "UKHH",
    "UKDD",
)


class _NoPrecipitationFallback:
    @property
    def get_precipitation_code(self):
        return None


class WeatherService:
    """Owns the server-side synthetic METAR cache.

    The cache is refreshed:
      1. Immediately when the application starts.
      2. At minute 00 of every UTC hour.
      3. At minute 30 of every UTC hour.

    EuroScope and /generate requests only read this cache. They never trigger
    third-party weather requests themselves.
    """

    def __init__(self):
        self._snapshots: dict[str, WeatherSnapshot] = {}
        self._errors: dict[str, str] = {}
        self._last_attempts: dict[str, datetime] = {}

        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread = None

    @staticmethod
    def _next_scheduled_refresh(now=None):
        """Return the next strictly-future :00 or :30 UTC boundary."""
        if now is None:
            now = datetime.now(timezone.utc)

        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        else:
            now = now.astimezone(timezone.utc)

        if now.minute < 30:
            return now.replace(
                minute=30,
                second=0,
                microsecond=0
            )

        return (
            now.replace(
                minute=0,
                second=0,
                microsecond=0
            )
            + timedelta(hours=1)
        )

    def start(self):
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return

            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._refresh_loop,
                name="weather-cache-refresh",
                daemon=True
            )
            self._thread.start()

        print(
            "[WEATHER_SERVICE] Background weather cache started. "
            "Schedule: startup + every hour at :00 and :30 UTC."
        )

    def stop(self):
        self._stop_event.set()

    def _refresh_loop(self):
        # The first refresh happens immediately on server startup.
        print(
            "[WEATHER_SERVICE] Performing initial weather refresh "
            "after server startup..."
        )
        self.refresh_all()

        while not self._stop_event.is_set():
            now = datetime.now(timezone.utc)
            next_refresh = self._next_scheduled_refresh(now)
            wait_seconds = max(
                0.0,
                (next_refresh - now).total_seconds()
            )

            print(
                "[WEATHER_SERVICE] Next scheduled METAR refresh: "
                f"{next_refresh.strftime('%Y-%m-%d %H:%M:%S')} UTC "
                f"(in {wait_seconds:.1f}s)."
            )

            # Event.wait() lets stop() interrupt the sleep immediately.
            if self._stop_event.wait(wait_seconds):
                break

            if self._stop_event.is_set():
                break

            print(
                "[WEATHER_SERVICE] Scheduled METAR refresh started at "
                f"{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC."
            )

            self.refresh_all()

    def refresh_all(self):
        print(
            f"[WEATHER_SERVICE] Refreshing cached METAR for "
            f"{len(WEATHER_AIRPORTS)} airports..."
        )

        for icao in WEATHER_AIRPORTS:
            if self._stop_event.is_set():
                return

            self.refresh_airport(icao)
            # Record memory after each airport to distinguish weather-related
            # growth from image/PDF peaks during startup.
            log_memory(f"weather-{icao}-done")

            # Slight delay between airports so upstream services are not hit
            # in one single burst.
            if self._stop_event.wait(5):
                return

    def refresh_airport(self, icao):
        icao = icao.upper()

        if icao not in WEATHER_AIRPORTS:
            print(
                f"[WEATHER_SERVICE] {icao} is not configured "
                f"for automatic weather refresh."
            )
            return None

        attempted_at = datetime.now(timezone.utc)

        with self._lock:
            self._last_attempts[icao] = attempted_at

        try:
            basic_weather_info = BasicWeatherInfo(icao)
            open_meteo_info = OpenMeteoInfo(icao)

            basic_weather_info.request_handler()
            basic_weather_info.data_analyzer()

            open_meteo_info.request_handler()
            open_meteo_info.data_analyzer()

            # Meteosource is deliberately only a fallback. Open-Meteo codes
            # 0-3 mean no significant present weather, so None in that case is
            # a valid result and must not trigger another API call.
            precipitation_finder = _NoPrecipitationFallback()
            no_significant_weather_codes = {"0", "1", "2", "3"}

            if (
                open_meteo_info.precipitation is None
                and open_meteo_info.weather_code
                not in no_significant_weather_codes
            ):
                print(
                    f"[WEATHER_SERVICE] Open-Meteo weather code "
                    f"{open_meteo_info.weather_code} is not decoded for {icao}; "
                    f"trying Meteosource precipitation fallback."
                )

                fallback = PrecipitationsFinder(icao)
                fallback.request_handler()
                fallback.data_analyzer()
                precipitation_finder = fallback

            metar_generator = MetarGenerator(
                icao,
                basic_weather_info,
                precipitation_finder,
                open_meteo_info
            )

            metar = metar_generator.build()

            snapshot = WeatherSnapshot(
                icao=icao,
                metar=metar,
                generated_at=datetime.now(timezone.utc),
                source_observation_time=basic_weather_info.last_updated
            )

            with self._lock:
                self._snapshots[icao] = snapshot
                self._errors.pop(icao, None)

            print(f"[WEATHER_SERVICE] Cached {icao}: {metar}")
            return snapshot

        except Exception as exc:
            # A failed refresh never deletes a previously valid METAR.
            error = f"{type(exc).__name__}: weather refresh failed"

            with self._lock:
                self._errors[icao] = error

            print(
                f"[WEATHER_SERVICE] Could not refresh {icao}. "
                f"Previous cache will be kept. {error}"
            )
            return None

    def get_snapshot(self, icao):
        with self._lock:
            return self._snapshots.get(icao.upper())

    def get_cache_info(self, icao):
        icao = icao.upper()
        now = datetime.now(timezone.utc)
        next_refresh = self._next_scheduled_refresh(now)

        with self._lock:
            snapshot = self._snapshots.get(icao)
            error = self._errors.get(icao)
            last_attempt = self._last_attempts.get(icao)

        if snapshot is None:
            return {
                "available": False,
                "generated_at": None,
                "age_seconds": None,
                "next_refresh_at": next_refresh.isoformat(),
                "last_attempt_at": (
                    last_attempt.isoformat() if last_attempt else None
                ),
                "last_error": error
            }

        age_seconds = max(
            0,
            int((now - snapshot.generated_at).total_seconds())
        )

        return {
            "available": True,
            "generated_at": snapshot.generated_at.isoformat(),
            "source_observation_time": snapshot.source_observation_time,
            "age_seconds": age_seconds,
            "next_refresh_at": next_refresh.isoformat(),
            "last_attempt_at": (
                last_attempt.isoformat() if last_attempt else None
            ),
            "last_error": error
        }


weather_service = WeatherService()