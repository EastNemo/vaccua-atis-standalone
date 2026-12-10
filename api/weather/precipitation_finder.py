import os
import requests
from database import get_airport

class PrecipitationsFinder:
    def __init__(self, icao):
        airport = get_airport(icao)
        self.__url = "https://www.meteosource.com/api/v1/free/point"
        self.__params = {"place_id": airport.municipality, "sections": "all",
                         "timezone": "UTC", "language": "en", "units": "metric",
                         "key": os.environ["METEOSOURCE_API_KEY"]}

        self.__icon = None
        self.__data = None

        self.__drops_icons_map = {
            9: "FG",
            10: "-RA",
            11: "+RA",
            12: "VCRA",
            13: "SHRA",
            32: "SHRA",
            14: "TS",
            15: "VCTS",
            33: "VCTS",
            16: "-SN",
            17: "+SN",
            18: "VCSN",
            19: "SHSN",
            34: "SHSN",
            20: "SNRA",
            35: "RASN",
            21: "VCRA VCSN",
            23: "DZ",  # Drizzle
            36: "DZ",
            25: "GR"  # Hail
        }
        print('[PRECIPITATIONS_FINDER] Initialization complete')

    def request_handler(self):

        try:
            response = requests.get(self.__url, params=self.__params, timeout=60)
            self.__data = response.json()
        except (requests.RequestException, ValueError):
            # Requests exceptions can contain the full URL including API key.
            raise RuntimeError("Meteosource request failed") from None

        print('[PRECIPITATIONS_FINDER] Request complete')

    def data_analyzer(self):
        try:
            self.__icon = self.__data['current']['icon_num']
        except Exception:
            self.__icon = None
            print('[PRECIPITATIONS_FINDER] An exception occurred during data analysis, continuing flow...')
        print(f'[BASIC_WEATHER_INFO] Analyzing data... Achieved raw data: icon: {self.__icon} , decoded icon: {self.__drops_icons_map.get(self.__icon)}')

    @property
    def get_precipitation_code(self):
        return self.__drops_icons_map.get(self.__icon)