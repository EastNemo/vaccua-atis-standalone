import threading
import time

import requests


class VatsimActivity:
    CACHE_SECONDS = 60

    def __init__(self):
        self.__controller_prefixes = ['DEL', 'GND', 'TWR', 'APP', 'CTR', 'FSS']
        self.__BASE_URL = 'https://data.vatsim.net/v3/vatsim-data.json'

        self.__cache = None
        self.__cache_time = 0.0
        self.__cache_lock = threading.Lock()

    def request_response(self):
        payload = {}
        headers = {
            'Accept': 'application/json'
        }

        response = requests.request(
            "GET",
            self.__BASE_URL,
            headers=headers,
            data=payload,
            timeout=60
        )
        response.raise_for_status()
        return response

    def _get_network_data(self):
        now = time.monotonic()

        with self.__cache_lock:
            if (
                self.__cache is not None
                and now - self.__cache_time < self.CACHE_SECONDS
            ):
                return self.__cache

        response = self.request_response()
        data = response.json()

        with self.__cache_lock:
            self.__cache = data
            self.__cache_time = time.monotonic()

        return data

    def is_atc_online(self):
        print('[VATSIM_ACTIVITY] Checking if there is an ATC online in Ukraine')
        data = self._get_network_data()

        for controller in data.get('controllers', []):
            callsign = controller.get('callsign', '')

            if (
                callsign[:2] == 'UK'
                and callsign[-3:] in self.__controller_prefixes
            ):
                print(f'[--AUTO--] Found ATC online in Ukraine: {callsign}')
                return True

        print('[VATSIM_ACTIVITY] No active ATC online in Ukraine')
        return False

    def is_atis_online(self, icao):  # UKBB_D_ATIS / UKBB_ATIS
        print(f'Checking if ATIS online for {icao}')
        data = self._get_network_data()

        for atis in data.get('atis', []):
            callsign = atis.get('callsign', '')

            if callsign[:4] == icao:
                print(f'Found ATIS online in Ukraine: {callsign}')
                return True

        return False
