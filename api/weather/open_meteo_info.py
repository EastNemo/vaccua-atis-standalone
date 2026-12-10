import requests

from database import get_airport

class OpenMeteoInfo:
    def __init__(self, icao):
        self._weather_codes = {
            "04": "FU",  # Smoke
            "05": "HZ",  # Haze
            "06": "DU",  # Widespread dust
            "07": "BLDU",  # Blowing dust/sand
            "08": "PO",  # Dust/sand whirls
            "09": "DS",  # Duststorm / sandstorm
            "10": "BR",  # Mist
            "11": "BCFG",  # Patches of shallow fog
            "12": "FG",  # Continuous fog
            "13": "LTG",  # Lightning visible, no thunder heard - not standard METAR wx
            "14": "VCSH",  # Precipitation nearby, not reaching ground
            "15": "VCSH",  # Precipitation distant
            "16": "VCSH",  # Precipitation nearby
            "17": "TS",  # Thunderstorm without precipitation
            "18": "SQ",  # Squalls
            "19": "FC",  # Funnel cloud / tornado / waterspout

            # 20-29: Recent weather during previous hour, not now
            "20": "REDZ",  # Recent drizzle / snow grains
            "21": "RERA",  # Recent rain
            "22": "RESN",  # Recent snow
            "23": "RERASN",  # Recent rain and snow / ice pellets
            "24": "REFZRA",  # Recent freezing drizzle/rain
            "25": "RESHRA",  # Recent rain showers
            "26": "RESHSN",  # Recent snow showers / mixed
            "27": "RESHGR",  # Recent hail showers
            "28": "REFG",  # Recent fog
            "29": "RETS",  # Recent thunderstorm

            # 30-39: Duststorm, sandstorm, drifting/blowing snow
            "30": "DS",
            "31": "DS",
            "32": "DS",
            "33": "+DS",
            "34": "+DS",
            "35": "+DS",
            "36": "DRSN",  # Low drifting snow
            "37": "+DRSN",  # Heavy drifting snow
            "38": "BLSN",  # Blowing snow
            "39": "+BLSN",  # Heavy blowing snow

            # 40-49: Fog / ice fog
            "40": "VCFG",  # Fog nearby
            "41": "BCFG",  # Patches of fog
            "42": "FG",  # Fog, sky visible, thinning
            "43": "FG",  # Fog, sky invisible, thinning
            "44": "FG",  # Fog, no change
            "45": "FG",
            "46": "FG",  # Fog becoming thicker
            "47": "FG",
            "48": "FZFG",  # Fog depositing rime
            "49": "FZFG",

            # 50-59: Drizzle
            "50": "-DZ",
            "51": "-DZ",
            "52": "DZ",
            "53": "DZ",
            "54": "+DZ",
            "55": "+DZ",
            "56": "-FZDZ",
            "57": "FZDZ",
            "58": "-RADZ",
            "59": "RADZ",

            # 60-69: Rain
            "60": "-RA",
            "61": "-RA",
            "62": "RA",
            "63": "RA",
            "64": "+RA",
            "65": "+RA",
            "66": "-FZRA",
            "67": "FZRA",
            "68": "-RASN",
            "69": "RASN",

            # 70-79: Solid precipitation, not showers
            "70": "-SN",
            "71": "-SN",
            "72": "SN",
            "73": "SN",
            "74": "+SN",
            "75": "+SN",
            "76": "IC",  # Diamond dust
            "77": "SG",  # Snow grains
            "78": "IC",  # Ice crystals
            "79": "PL",  # Ice pellets

            # 80-99: Showers / thunderstorm precipitation
            "80": "-SHRA",
            "81": "SHRA",
            "82": "+SHRA",
            "83": "-SHRASN",
            "84": "SHRASN",
            "85": "-SHSN",
            "86": "SHSN",
            "87": "-SHGS",  # Small hail / snow pellets
            "88": "SHGS",
            "89": "-SHGR",  # Hail
            "90": "SHGR",

            # Thunderstorm during previous hour, precipitation now
            "91": "-RA",
            "92": "+RA",
            "93": "-SN",  # Or -RASN / -GR depending on exact type
            "94": "+SN",  # Or +RASN / +GR depending on exact type

            # Thunderstorm at time of observation
            "95": "TSRA",  # Thunderstorm with rain and/or snow
            "96": "TSGR",  # Thunderstorm with hail
            "97": "+TSRA",  # Heavy thunderstorm with rain/snow
            "98": "TSDS",  # Thunderstorm with duststorm/sandstorm
            "99": "+TSGR",  # Heavy thunderstorm with hail
        }

        #Weather variables
        self._temperature = None
        self._dew_point = None
        self._visibility = None
        self._wind_speed = None
        self._wind_direction = None
        self._wind_gusts = None
        self._weather_code = None
        self._rain = False
        self._snow = False
        self._showers = False
        self._qnh = None
        self._clouds_low = None
        self._clouds_mid = None
        self._clouds_high = None
        #====----====
        self._url = "https://api.open-meteo.com/v1/forecast"
        self._data = None

        self._current_params = ["temperature_2m", "dew_point_2m",
                                "visibility",
                                "wind_speed_10m", "wind_direction_10m", "wind_gusts_10m",
                                "weather_code", "rain", "snowfall", "showers",
                                "pressure_msl", "cloud_cover_high","cloud_cover_mid","cloud_cover_low"]

        airport = get_airport(icao)
        self._latitude = airport.latitude
        self._longitude = airport.longitude
        print("[OPEN_METEO_INFO] Initialization complete")

    def request_handler(self):
        params = {
            "latitude": self._latitude,
            "longitude": self._longitude,
            "current" : self._current_params,
            "wind_speed_unit" : "ms",
        }

        response = requests.get(self._url, params=params, timeout=60)
        response.raise_for_status()

        self._data = response.json()
        print(f"Data: {self._data}")

    def data_analyzer(self):
        self.visibility_refactor("current")
        self.temperature_refactor("current")
        self.dew_point_refactor("current")
        self.wind_speed_refactor("current")
        self.wind_direction_refactor("current")
        self.wind_gusts_refactor("current")
        self.weather_code_refactor("current")
        self.precipitation_refactor("current")
        self.qnh_refactor("current")
        self.clouds_refactor("current")

    def visibility_refactor(self, time_stamp):
        self._visibility = int(self._data[time_stamp]["visibility"])

    def temperature_refactor(self, time_stamp):
        self._temperature = round(self._data[time_stamp]["temperature_2m"])

    def dew_point_refactor(self, time_stamp):
        self._dew_point = round(self._data[time_stamp]["dew_point_2m"])

    def wind_speed_refactor(self, time_stamp):
        self._wind_speed = round(self._data[time_stamp]["wind_speed_10m"])

    def wind_direction_refactor(self, time_stamp):
        self._wind_direction = round(self._data[time_stamp]["wind_direction_10m"])

    def wind_gusts_refactor(self, time_stamp):
        self._wind_gusts = round(self._data[time_stamp]["wind_gusts_10m"])

    def weather_code_refactor(self, time_stamp):
        self._weather_code = str(self._data[time_stamp]["weather_code"])

    def precipitation_refactor(self, time_stamp):
        rainfall_amount = float(self._data[time_stamp]["rain"])
        showers_amount = self._data[time_stamp]["showers"]
        snowfall_amount = self._data[time_stamp]["snowfall"]

        if rainfall_amount > 0:
            self._rain = True
        if showers_amount > 0:
            self._showers = True
        if snowfall_amount > 0:
            self._snow = True

    def qnh_refactor(self, time_stamp):
        self._qnh = self._data[time_stamp]["pressure_msl"]

    def clouds_refactor(self, time_stamp):
        clouds_low = int(self._data[time_stamp]["cloud_cover_low"])
        clouds_mid = int(self._data[time_stamp]["cloud_cover_mid"])
        clouds_high = int(self._data[time_stamp]["cloud_cover_high"])

        lowest_base = self.calculate_lcl_base_ft()
        self._clouds_low = self.format_cloud_group(self.cloud_amount_from_percent(clouds_low), lowest_base)

        mid_clouds_base = self.estimate_mid_base_ft(lowest_base, clouds_mid)
        self._clouds_mid = self.format_cloud_group(self.cloud_amount_from_percent(clouds_mid), mid_clouds_base)

        high_clouds_base = self.estimate_high_base_ft(mid_clouds_base, lowest_base, clouds_high)
        self._clouds_high = self.format_cloud_group(self.cloud_amount_from_percent(clouds_high), high_clouds_base)

    def cloud_amount_from_percent(self, cover: int):
        if cover is None or cover < 12.5:
            return None
        elif cover < 37.5:
            return "FEW"
        elif cover < 62.5:
            return "SCT"
        elif cover < 87.5:
            return "BKN"

        return "OVC"

    def calculate_lcl_base_ft(self):
        spread = max(0, self._temperature - self._dew_point)
        base_m = spread * 125
        base_ft = base_m * 3.28084
        return max(0, int(base_ft // 100) * 100)

    def format_cloud_group(self, amount:str, base:int):
        if amount is None or base is None:
            return None
        hundreds = int(base / 100)
        hundreds = max(0, min(hundreds, 999))
        return f"{amount}{hundreds:03d}"

    def estimate_mid_base_ft(self, lowest_base_ft: int, mid_cover: int) -> int:
        if mid_cover >= 88:
            base = lowest_base_ft + 6000
        elif mid_cover >= 63:
            base = lowest_base_ft + 8000
        elif mid_cover >= 38:
            base = lowest_base_ft + 10000
        else:
            base = lowest_base_ft + 12000

        base = max(6500, base)
        base = min(20000, base)

        return int(base // 100) * 100

    def estimate_high_base_ft(self, mid_base_ft: int | None, lowest_base_ft: int, high_cover: int) -> int:
        anchor = mid_base_ft if mid_base_ft is not None else lowest_base_ft

        if high_cover >= 88:
            base = anchor + 12000
        elif high_cover >= 63:
            base = anchor + 14000
        elif high_cover >= 38:
            base = anchor + 16000
        else:
            base = anchor + 18000

        base = max(20000, base)
        base = min(40000, base)

        return int(base // 100) * 100

    @property
    def visibility(self):
        #meters always
        return self._visibility // 100 * 100

    @property
    def temperature(self):
        return self._temperature

    @property
    def dewpoint(self):
        return self._dew_point

    @property
    def wind_speed(self):
        return self._wind_speed

    @property
    def wind_direction(self):
        return self._wind_direction

    @property
    def wind_gusts(self):
        return self._wind_gusts

    @property
    def weather_code(self):
        return self._weather_code

    @property
    def rain(self):
        return self._rain

    #Basic precipitations for now. Will be improved later.
    @property
    def precipitation(self):
        weather = self._weather_codes.get(self.weather_code, None)

        if weather is None:
            print("[OPEN METEO] No sig weather weather code.")
        else:
            print("[OPEN METEO] Weather code: " + weather)

        return weather

    @property
    def snow(self):
        return self._snow

    @property
    def qnh(self):
        return self._qnh

    @property
    def clouds_low(self):
        return self._clouds_low

    @property
    def clouds_mid(self):
        return self._clouds_mid

    @property
    def clouds_high(self):
        return self._clouds_high
    #001, 010, 100

    @property
    def low_base(self):
        return convert_clouds_to_base(self._clouds_low)

    @property
    def mid_base(self):
        return convert_clouds_to_base(self._clouds_mid)

    @property
    def high_base(self):
        return convert_clouds_to_base(self._clouds_high)

    @property
    def low_type(self):
        return convert_clouds_to_type(self._clouds_low)

    @property
    def mid_type(self):
        return convert_clouds_to_type(self._clouds_mid)

    @property
    def high_type(self):
        return convert_clouds_to_type(self._clouds_high)

def convert_clouds_to_base(cloud):
    if cloud is None:
        return None

    alt = int(cloud[-3:])
    return alt * 100

def convert_clouds_to_type(cloud):
    if cloud is None:
        return None

    return cloud[:3]