import math
from datetime import datetime, timezone


WEATHER_PRIORITY = {
    'FEW': 1,
    'SCT': 2,
    'BKN': 3,
    'OVC': 4
}


# =========================================================
# PRESSURE
# =========================================================

class AirPressureComponent:
    def __init__(self, basic_weather_data, open_meteo_data):
        self.__basic_weather_data = basic_weather_data
        self.__open_meteo_info = open_meteo_data

    def generate_component(self):
        qnh = self.__basic_weather_data.pressure

        print(
            f"\n[MetarGenerator.AirPressureComponent] "
            f"main qnh was defined as {qnh}"
        )

        if qnh is None or qnh == 0:
            qnh = self.__open_meteo_info.qnh

            print(
                f"[MetarGenerator.AirPressureComponent] "
                f"secondary qnh was defined as {qnh}"
            )

        if qnh is None:
            print(
                "[MetarGenerator.AirPressureComponent] "
                "QNH could not be determined"
            )
            return ''

        # METAR QNH is reported in whole hPa,
        # rounded down.
        qnh = math.floor(float(qnh))

        result = f'Q{qnh:04d}'

        print(
            f"[MetarGenerator.AirPressureComponent] "
            f"final QNH: {result}"
        )

        return result


# =========================================================
# TEMPERATURE / DEW POINT
# =========================================================

def format_temp(value):
    value = math.floor(float(value) + 0.5)
    prefix = "M" if value < 0 else ""
    value = abs(value)

    return f'{prefix}{value:02d}'


class AirTemperatureComponent:
    def __init__(self, basic_weather_data, open_meteo_data):
        self.__basic_weather_data = basic_weather_data
        self.__open_meteo_data = open_meteo_data

    def generate_component(self):
        temp = self.__basic_weather_data.temperature
        dew = self.__open_meteo_data.dewpoint

        if temp is None:
            temp = getattr(
                self.__open_meteo_data,
                "temperature",
                None
            )

            print(
                f'[MetarGenerator.AirTemperatureComponent] '
                f'temperature was not defined by main source, '
                f'secondary source will define it ({temp})'
            )

        if dew is None:
            dew = self.__basic_weather_data.dewpoint

            print(
                f'[MetarGenerator.AirTemperatureComponent] '
                f'dew point was not defined by main source, '
                f'secondary source will define it ({dew})'
            )

        print(
            f'[MetarGenerator.AirTemperatureComponent] '
            f'main temp was defined as {temp}/{dew}'
        )

        if temp is None or dew is None:
            print(
                '[MetarGenerator.AirTemperatureComponent] '
                'temperature/dew point could not be determined'
            )

            return ''

        result = f'{format_temp(temp)}/{format_temp(dew)}'

        print(
            f'[MetarGenerator.AirTemperatureComponent] '
            f'final temperature component: {result}'
        )

        return result


# =========================================================
# CLOUDS
# =========================================================

class CloudsComponent:
    def __init__(self, basic_weather_data, open_meteo_info):
        self.__basic_weather_data = basic_weather_data
        self.__open_meteo_info = open_meteo_info

    def generate_component(self):
        clouds = self.__basic_weather_data.clouds

        print(
            f'[MetarGenerator.CloudsComponent] '
            f'Clouds were defined as {clouds}'
        )

        clouds_low = self.__open_meteo_info.clouds_low
        clouds_mid = self.__open_meteo_info.clouds_mid
        clouds_high = self.__open_meteo_info.clouds_high

        if clouds_low is None and clouds_mid is None and clouds_high is None:
            print(
                '[MetarGenerator.CloudsComponent] '
                'clouds were not defined, no clouds'
            )
            return ''

        low_base = self.__open_meteo_info.low_base
        mid_base = self.__open_meteo_info.mid_base
        high_base = self.__open_meteo_info.high_base

        low_type = self.__open_meteo_info.low_type
        mid_type = self.__open_meteo_info.mid_type
        high_type = self.__open_meteo_info.high_type

        print(
            f'Cloud base was defined as '
            f'low: {low_base}, '
            f'mid: {mid_base}, '
            f'high: {high_base}'
        )

        print("Checking worthy low")
        low_worthy = self.check_if_worthy(low_base, low_type, clouds_low)

        print("Checking worthy mid")
        mid_worthy = self.check_if_worthy(mid_base, mid_type, clouds_mid)

        print("Checking worthy high")
        high_worthy = self.check_if_worthy(high_base, high_type, clouds_high)

        result = ""

        if low_worthy:
            result += f"{clouds_low} "

        if mid_worthy and clouds_mid != clouds_low:
            result += f"{clouds_mid} "

        if high_worthy and clouds_high != clouds_low and clouds_high != clouds_mid:
            result += f"{clouds_high} "

        result = result.strip()

        print(
            f"[MetarGenerator.CloudsComponent] "
            f"Clouds result is: {result}"
        )

        return result

    def check_if_worthy(self, cloud_base, cloud_type, cloud_code=None):
        """
        Operationally significant cloud:

        - below 5000 ft by default
        - or below highest MSA, whichever is higher
        - CB/TCU at any altitude

        At the moment this generator does not receive airport MSA,
        so 5000 ft is used as the default significance ceiling.
        """

        SIGNIFICANT_CLOUD_LIMIT = 14000

        if cloud_base is None:
            return False

        cloud_description = (
            f"{cloud_type or ''} "
            f"{cloud_code or ''}"
        ).upper()

        # CB and TCU are significant at any altitude.
        if "CB" in cloud_description or "TCU" in cloud_description:
            print(
                '[MetarGenerator.CloudsComponent] '
                'CB/TCU detected, cloud is significant'
            )

            return True

        if cloud_type is None and cloud_code is None:
            return False

        if cloud_base < SIGNIFICANT_CLOUD_LIMIT:
            print(
                '[MetarGenerator.CloudsComponent] '
                'cloud is operationally significant'
            )
            return True

        print(
            '[MetarGenerator.CloudsComponent] '
            'Clouds are not considered operationally significant'
        )
        return False


# =========================================================
# WEATHER
# =========================================================

class WeatherComponent:
    def __init__(self, open_meteo_data, precipitations_finder):

        self.__precipitations_finder = precipitations_finder
        self.__open_meteo_data = open_meteo_data

    def generate_component(self):
        main_precipitations = (self.__open_meteo_data.precipitation)

        secondary_precipitations = (self.__precipitations_finder.get_precipitation_code)

        print(
            f'[MetarGenerator.WeatherComponent] '
            f'main_precipitations: {main_precipitations}'
        )

        print(
            f'[MetarGenerator.WeatherComponent] '
            f'secondary_precipitations: '
            f'{secondary_precipitations}'
        )

        # Neither source reports significant weather.
        if main_precipitations is None and secondary_precipitations is None:
            print(
                '[MetarGenerator.WeatherComponent] '
                'No significant weather data'
            )

            return ''

        # Both sources agree.
        if main_precipitations == secondary_precipitations:
            print(
                '[MetarGenerator.WeatherComponent] '
                f'Both sources agree: '
                f'{main_precipitations}'
            )

            return main_precipitations or ''

        # Open-Meteo is treated as the primary source.
        if main_precipitations is not None:
            print(
                '[MetarGenerator.WeatherComponent] '
                f'Sources disagree. Primary weather source '
                f'will be used: {main_precipitations}'
            )

            return main_precipitations

        # Primary source has nothing, use fallback.
        if secondary_precipitations is not None:
            print(
                '[MetarGenerator.WeatherComponent] '
                f'Primary source has no weather. '
                f'Using secondary source: '
                f'{secondary_precipitations}'
            )

            return secondary_precipitations

        return ''


# =========================================================
# VISIBILITY
# =========================================================

class VisibilityComponent:
    def __init__(self, open_meteo_info):
        self.__open_meteo_info = open_meteo_info

    def generate_component(self):
        visibility = self.__open_meteo_info.visibility

        print(
            f'[MetarGenerator.VisibilityComponent] '
            f'Initially received visibility: {visibility}'
        )

        if visibility is None:
            print(
                '[MetarGenerator.VisibilityComponent] '
                'visibility is None, empty string will be returned'
            )

            return ''

        visibility = int(float(visibility))

        # 10 km or more.
        if visibility >= 10000:
            print(
                '[MetarGenerator.VisibilityComponent] '
                'Visibility >= 10000m, 9999 will be returned'
            )
            return '9999'

        # Below 800 m:
        # report in 50 m increments.
        if visibility < 800:
            visibility = (visibility // 50) * 50

        # 800 m to below 5000 m:
        # report in 100 m increments.
        elif visibility < 5000:
            visibility = (visibility // 100) * 100

        # 5000 m to below 10000 m:
        # report in 1000 m increments.
        else:
            visibility = (visibility // 1000) * 1000

        visibility_str = f'{visibility:04d}'

        print(
            f'[MetarGenerator.VisibilityComponent] '
            f'Final visibility is {visibility_str}'
        )

        return visibility_str


# =========================================================
# VISIBILITY + WEATHER + CLOUD
# =========================================================

class CloudsVisibilityCombinedComponent:
    def __init__(self, basic_weather_data, precipitations_finder, open_meteo_info):
        self.__basic_weather_data = basic_weather_data
        self.__precipitations_finder = precipitations_finder
        self.__open_meteo_info = open_meteo_info

    def generate_component(self):
        visibility_component = VisibilityComponent(self.__open_meteo_info)

        weather_component = WeatherComponent(self.__open_meteo_info, self.__precipitations_finder)

        clouds_component = CloudsComponent(self.__basic_weather_data, self.__open_meteo_info)

        visibility = visibility_component.generate_component()

        weather = weather_component.generate_component()

        clouds = clouds_component.generate_component()

        # CAVOK can be used when:
        # visibility is at least 10 km,
        # no significant present weather,
        # no significant cloud.
        if visibility == '9999' and weather == '' and clouds == '':
            print(
                '[MetarGenerator] '
                'CAVOK conditions detected'
            )

            return 'CAVOK'

        # If CAVOK cannot be used but there are no
        # operationally significant clouds, report NSC.
        if clouds == '':
            clouds = 'NSC'

        return ' '.join(
            filter(
                None,
                [
                    visibility,
                    weather,
                    clouds
                ]
            )
        )


# =========================================================
# SURFACE WIND
# =========================================================

class SurfaceWindComponent:
    def __init__(self, basic_weather_data, open_meteo_data):
        self.__basic_weather_data = basic_weather_data
        self.__open_meteo_data = open_meteo_data

    def generate_component(self):
        wind = str(self.__basic_weather_data.wind).upper()

        # In case upstream code already added MPS.
        if wind.endswith("MPS"):
            wind = wind[:-3]

        print(
            f'[MetarGenerator.SurfaceWindComponent] '
            f'initial wind is: {wind}'
        )

        raw_wind_speed = getattr(self.__basic_weather_data, "wind_speed", None)

        # Wind below 0.5 m/s is calm.
        if raw_wind_speed is not None:
            try:
                if float(raw_wind_speed) < 0.5:
                    print(
                        '[MetarGenerator.SurfaceWindComponent] '
                        'wind speed < 0.5 m/s, wind is CALM'
                    )
                    return "00000MPS"

            except (ValueError, TypeError):
                pass

        if wind == "00000":
            print(
                '[MetarGenerator.SurfaceWindComponent] '
                'wind is CALM, 00000MPS will be returned'
            )
            return "00000MPS"

        if len(wind) < 5:
            print(
                '[MetarGenerator.SurfaceWindComponent] '
                f'invalid wind value: {wind}'
            )
            return ''

        try:
            mean_speed = int(wind[-2:])

        except ValueError:
            print(
                '[MetarGenerator.SurfaceWindComponent] '
                f'could not decode wind speed from {wind}'
            )

            return ''

        # -------------------------------------------------
        # WIND DIRECTION
        # -------------------------------------------------

        if wind.startswith("VRB"):
            direction_code = "VRB"

        else:
            raw_direction = getattr(self.__basic_weather_data, "wind_direction", None)

            if raw_direction is not None:
                try:
                    direction = float(raw_direction)
                    rounded_direction = int(math.floor((direction + 5) / 10) * 10)

                    if rounded_direction <= 0:
                        rounded_direction = 360

                    if rounded_direction > 360:
                        rounded_direction = 360

                    direction_code = (f'{rounded_direction:03d}')

                except (ValueError, TypeError):
                    direction_code = wind[:3]

            else:
                # The raw direction is unavailable.
                # Preserve the direction already created
                # by BasicWeatherInfo.
                direction_code = wind[:3]

        # WIND SPEED

        # 50 m/s or more is represented as P49.
        if mean_speed >= 50:
            speed_code = "P49"
        else:
            speed_code = f"{mean_speed:02d}"

        final_wind = f"{direction_code}{speed_code}"

        # GUSTS

        gusts = self.__open_meteo_data.wind_gusts

        print(
            f'[MetarGenerator.SurfaceWindComponent] '
            f'wind gusts: {gusts}'
        )

        if gusts is not None:
            try:
                # Whole m/s for METAR reporting.
                gust_value = math.floor(
                    float(gusts) + 0.5
                )

                # Gust is significant only when the
                # maximum exceeds mean speed by >=5 m/s.
                if gust_value - mean_speed >= 5:

                    if gust_value >= 50:
                        gust_code = "P49"

                    else:
                        gust_code = (
                            f"{gust_value:02d}"
                        )

                    final_wind += (
                        f"G{gust_code}"
                    )

                    print(
                        '[MetarGenerator.SurfaceWindComponent] '
                        f'significant gust detected: '
                        f'{gust_value} m/s'
                    )

                else:
                    print(
                        '[MetarGenerator.SurfaceWindComponent] '
                        f'gust difference is only '
                        f'{gust_value - mean_speed} m/s, '
                        f'gust will not be reported'
                    )

            except (ValueError, TypeError):
                print(
                    '[MetarGenerator.SurfaceWindComponent] '
                    f'invalid gust value: {gusts}'
                )

        final_wind += "MPS"

        print(
            f'[MetarGenerator.SurfaceWindComponent] '
            f'final wind: {final_wind}'
        )

        return final_wind


# =========================================================
# METAR GENERATOR
# =========================================================

class MetarGenerator:
    def __init__(self, icao, basic_weather_info, precipitations_finder, open_meteo_info):
        print('[MetarGenerator] initializing...')

        self.__basic_weather_info = basic_weather_info

        self.__precipitations_finder = precipitations_finder

        self.__open_meteo_info = open_meteo_info

        self.__metar = ''

        self.__icao = icao

        self.__date_time = self.date_and_time_set_up()

    def build(self):
        print('Building METAR...\n')

        components = [
            SurfaceWindComponent(self.__basic_weather_info, self.__open_meteo_info),
            CloudsVisibilityCombinedComponent(self.__basic_weather_info, self.__precipitations_finder,self.__open_meteo_info),
            AirTemperatureComponent(self.__basic_weather_info, self.__open_meteo_info),
            AirPressureComponent(self.__basic_weather_info, self.__open_meteo_info)
        ]

        parts = [
            self.__icao,
            self.__date_time
        ]

        for component in components:
            part = component.generate_component()

            if part:
                parts.append(part)

        self.__metar = ' '.join(filter(None, parts))

        print(
            f'[MetarGenerator] Final METAR: '
            f'{self.__metar}'
        )

        return self.__metar

    def date_and_time_set_up(self):
        utcnow = datetime.now(timezone.utc)
        return utcnow.strftime("%d%H%MZ")

    # =========== GETTERS ===========

    @property
    def metar(self):
        return self.__metar