import random
import re
from database import get_runways, get_airport

weather_map = {
    # Visibility / obscuration
    "FU": "Smoke",
    "HZ": "Haze",
    "DU": "Widespread Dust",
    "SA": "Sand",
    "BLDU": "Blowing Dust",
    "BLSA": "Blowing sand",
    "PO": "Dust or sand whirls",
    "DS": "Duststorm",
    "+DS": "Heavy duststorm",
    "SS": "Sandstorm",
    "+SS": "Heavy sandstorm",

    # Mist / fog
    "BR": "Mist",
    "FG": "Fog",
    "VCFG": "Fog in the vicinity",
    "BCFG": "Patches of fog",
    "PRFG": "Partial fog",
    "MIFG": "Shallow fog",
    "FZFG": "Freezing fog",

    # Clouds / funnel / squall / thunder
    "LTG": "Lightning visible, no thunder heard",
    "TS": "Thunderstorm",
    "SQ": "Squalls",
    "FC": "Funnel cloud / tornado / waterspout",

    # Vicinity weather
    "VCSH": "Showers in the vicinity",
    "VCTS": "Thunderstorm in the vicinity",
    "VCRA": "Rain in the vicinity",
    "VCSN": "Snow in the vicinity",

    # Drizzle
    "-DZ": "Light drizzle",
    "DZ": "Drizzle",
    "+DZ": "Heavy drizzle",
    "-FZDZ": "Light freezing drizzle",
    "FZDZ": "Freezing drizzle",
    "+FZDZ": "Heavy freezing drizzle",

    # Rain
    "-RA": "Light rain",
    "RA": "Rain",
    "+RA": "Heavy rain",
    "-FZRA": "Light freezing rain",
    "FZRA": "Freezing rain",
    "+FZRA": "Heavy freezing rain",

    # Rain + drizzle
    "-RADZ": "Light rain and drizzle",
    "RADZ": "Rain and drizzle",
    "+RADZ": "Heavy rain and drizzle",

    # Snow / solid precipitation
    "-SN": "Light snow",
    "SN": "Snow",
    "+SN": "Heavy snow",
    "SG": "Snow grains",
    "IC": "Ice crystals / diamond dust",
    "PL": "Ice pellets",
    "-PL": "Light ice pellets",
    "+PL": "Heavy ice pellets",

    # Mixed precipitation
    "-RASN": "Light rain and snow",
    "RASN": "Rain and snow",
    "+RASN": "Heavy rain and snow",
    "-SNRA": "Light snow and rain",
    "SNRA": "Snow and rain",
    "+SNRA": "Heavy snow and rain",

    # Showers
    "-SHRA": "Light rain showers",
    "SHRA": "Rain showers",
    "+SHRA": "Heavy rain showers",
    "-SHSN": "Light snow showers",
    "SHSN": "Snow showers",
    "+SHSN": "Heavy snow showers",
    "-SHRASN": "Light rain and snow showers",
    "SHRASN": "Rain and snow showers",
    "+SHRASN": "Heavy rain and snow showers",

    # Hail / small hail / snow pellets
    "-SHGS": "Light showers of small hail or snow pellets",
    "SHGS": "Showers of small hail or snow pellets",
    "+SHGS": "Heavy showers of small hail or snow pellets",
    "-SHGR": "Light hail showers",
    "SHGR": "Hail showers",
    "+SHGR": "Heavy hail showers",
    "GR": "Hail",
    "GS": "Small hail or snow pellets",

    # Thunderstorm precipitation
    "TSRA": "Thunderstorm with rain",
    "-TSRA": "Thunderstorm with light rain",
    "+TSRA": "Thunderstorm with heavy rain",
    "TSSN": "Thunderstorm with snow",
    "-TSSN": "Thunderstorm with light snow",
    "+TSSN": "Thunderstorm with heavy snow",
    "TSRASN": "Thunderstorm with rain and snow",
    "TSGR": "Thunderstorm with hail",
    "+TSGR": "Heavy thunderstorm with hail",
    "TSGS": "Thunderstorm with small hail or snow pellets",
    "TSDS": "Thunderstorm with duststorm",
    "TSSS": "Thunderstorm with sandstorm",

    # Recent weather
    "REDZ": "Recent drizzle",
    "RERA": "Recent rain",
    "RESN": "Recent snow",
    "RERASN": "Recent rain and snow",
    "REFZRA": "Recent freezing rain",
    "REFZDZ": "Recent freezing drizzle",
    "RESHRA": "Recent rain showers",
    "RESHSN": "Recent snow showers",
    "RESHGR": "Recent hail showers",
    "RESHGS": "Recent small hail or snow pellet showers",
    "REFG": "Recent fog",
    "RETS": "Recent thunderstorm",
    "RETSRA": "Recent thunderstorm with rain",
    "RETSGR": "Recent thunderstorm with hail",

    # Blowing / drifting snow
    "DRSN": "Drifting snow",
    "+DRSN": "Heavy drifting snow",
    "BLSN": "Blowing snow",
    "+BLSN": "Heavy blowing snow",
}

from database import get_airport

def icao_to_name(icao):
    airport = get_airport(icao)

    if airport is None:
        return None

    return airport.name

def date_time_convertor(date_time):
    print('[METAR_DECODER] converting time...')
    return date_time[2:6]

def wind_direction_and_speed(wind):
    print(f'[METAR_DECODER] converting wind direction and speed... {wind}')
    wind_direction = wind[:3]
    print(f'[METAR_DECODER] Wind direction: {wind_direction} degrees')
    wind_speed = int(wind[3:5])
    print(f'[METAR_DECODER] Wind speed: {wind_speed} mps')
    wind_gusts = int(wind[-5:-3])
    print(f'[METAR_DECODER] Wind gusts: {wind_gusts} mps')
    return [wind_direction, wind_speed, wind_gusts]

def get_minimum_rvr(rvr):
    minimum = 9999
    if rvr is None:
        return minimum

    for r in rvr:
        visual = int(r.split('/')[1][:4])
        if visual < minimum:
            minimum = visual

    return minimum

def expected_approach(icao, wind_direction, wind_speed, visibility, rvr, appr): #in csv 0 - not capable ILS, 1 - capable
    #TODO: LVP for different airports for example UKBB=>36R mandatory and etc
    #TODO: Preferencial runway in use regarding time
        # The Preferential Runway System will not be effective under the following
        #circumstances:
        #- during CAT II or CAT III operations;
        #- in case of tail wind component more than 10kts for a dry RWY , 5kts for
        #a wet RWY or 0kts for a contaminated RWY;
        #- in case of weather phenomena in the vicinity of an aerodrome or
        #equipment failures that require RWY change.

    print(f'[METAR_DECODER] searching for available approaches...\n Wind: {wind_direction}DEG {wind_speed}MPS')
    print(f'[METAR_DECODER] wind direction: {wind_direction} at wind speed: {wind_speed}')

    lvp_visibility_chart = { #UKHH and UKDD doesn't have precision apps => LVP N/A
        "UKBB":600,
        "UKLL":600,
        "UKOO":600,
        "UKKK":600
    }

    lvp_rwy_operation = {#UKHH and UKDD doesn't have precision apps => LVP N/A
        "UKBB":["36R"],
        "UKLL":["31"], #rwy 13 is also equipped with CAT II
        "UKOO":["34"],
        "UKKK":["08"]
    }

    runways = get_runways(icao)
    ils_must = False
    lvp_in_effect = False

    if visibility == 'CAVOK':
        visibility = 9999
    elif int(visibility) < 4000:
        ils_must = True
        #Low visibility procedure in the specific airport

        lvp_limit = lvp_visibility_chart.get(icao)

        if lvp_limit is not None:
            if (int(visibility) <= lvp_limit or get_minimum_rvr(rvr) <= lvp_limit):
                print("[METAR_DECODER] low visibility procedures should be in use NOW")
                lvp_in_effect = True

    for runway in runways:
        if runway.airport_icao != icao:
            continue

        # Runway identifiers
        rnw1 = runway.le_ident
        rnw2 = runway.he_ident

        # ILS capability
        approaches_available ={
            "le_has_ils":runway.le_has_ils == 1,
            "he_has_ils":runway.he_has_ils == 1,
            "le_has_vor":runway.le_has_vor == 1,
            "he_has_vor":runway.he_has_vor == 1,
            "le_has_ndb":runway.le_has_ndb == 1,
            "he_has_ndb":runway.he_has_ndb == 1
        }

        print(f'[METAR_DECODER] {rnw1} of {runway.airport_icao} ILS: {approaches_available["le_has_ils"]}')
        print(f'[METAR_DECODER] {rnw2} of {runway.airport_icao} ILS: {approaches_available["he_has_ils"]}')

        # Calm / VRB wind
        calm_wind = wind_speed <= 1        # LVP in effect
        if lvp_in_effect:
            rwy = lvp_rwy_operation.get(icao, None)[0] #TODO: Here implement change of runway by wind or CAT II/III equipment
            if rwy is None:
                print(f'[METAR_DECODER] rwy appropriate for LVP was not found for {icao}. Continue with default thread.')
            else:
                result = f'CAT II or CAT III ILS APPROACH RUNWAY {rwy}'

        # Calm wind case
        elif calm_wind:
            print('[METAR_DECODER] wind calm/variable')

            if approaches_available["le_has_ils"]:
                result = f'ILS APPROACH RUNWAY {rnw1}'
            elif approaches_available["he_has_ils"]:
                result = f'ILS APPROACH RUNWAY {rnw2}'
            elif ils_must:
                result = f'RUNWAY {random.choice([rnw1, rnw2])}'
            else:
                result = f'VISUAL APPROACH RUNWAY {random.choice([rnw1, rnw2])}'

        else:
            # Runway heading logic
            h1 = runway.le_heading
            if wind_direction is None:
                wind_direction = 0
                wind_speed = 0
            wind = int(wind_direction)

            if is_wind_good_for_rwy(h1, wind):
                print('[METAR_DECODER] wind good for rwy_1')
                result = choose_approach("le", approaches_available, runway, appr)
            else:
                print('[METAR_DECODER] wind good for rwy_2')
                result = choose_approach("he", approaches_available, runway, appr)

        return result

    return 'RUNWAY ASSIGNMENT AND APPROACH BY ATC'


def build_parallel_ils_message(rwy1, rwy2):
    return (
        f"RUNWAY IN USE {rwy1} AND RWY {rwy2}. "
        f"SIMULTANEOUS INDEPENDENT PARALLEL ILS APPROACHES IN OPERATION"
    )

# Helper function for approach choice

# Helper for approach selection
def choose_approach(rwy_dir, approaches_available, runway, appr):
    if rwy_dir == "le":
        runway_ident = runway.le_ident
    else:
        runway_ident = runway.he_ident

    if appr:
        appr = appr.lower()

        if appr == "ils" and approaches_available[f"{rwy_dir}_has_ils"]:
            return f"ILS APPROACH RUNWAY {runway_ident}"

        elif appr == "parallel" and runway.airport_icao.upper() == "UKBB":
            if runway_ident == "36R":
                other_rwy = "36L"
            elif runway_ident == "18L":
                other_rwy = "18R"
            else:
                other_rwy = None

            if other_rwy is not None:
                return (
                    f"RUNWAY IN USE {runway_ident} AND RWY {other_rwy}. "
                    f"SIMULTANEOUS INDEPENDENT PARALLEL ILS APPROACHES IN OPERATION"
                )

        elif appr == "vor" and approaches_available[f"{rwy_dir}_has_vor"]:
            return f"VOR APPROACH RUNWAY {runway_ident}"

        elif appr == "ndb" and approaches_available[f"{rwy_dir}_has_ndb"]:
            return f"NDB APPROACH RUNWAY {runway_ident}"

        elif appr == "visual":
            return f"VISUAL APPROACH RUNWAY {runway_ident}"

    if approaches_available[f"{rwy_dir}_has_ils"]:
        return f"ILS APPROACH RUNWAY {runway_ident}"
    elif approaches_available[f"{rwy_dir}_has_vor"]:
        return f"VOR APPROACH RUNWAY {runway_ident}"
    elif approaches_available[f"{rwy_dir}_has_ndb"]:
        return f"NDB APPROACH RUNWAY {runway_ident}"

    return f"RUNWAY {runway_ident}"

def is_wind_good_for_rwy(rwy_heading, wind_dir):
    diff = abs(rwy_heading - wind_dir) % 360
    if diff > 180:
        diff = 360 - diff
    return diff <= 90

def transition_level_calculations(qnh):
    # modified so transition level was always %10.
    if qnh >= 1013:
        return '110'
    if qnh >= 977:
        return '120'
    else:
        return '130'

def set_full_weather(visibility, weather, clouds):
    if visibility == 'CAVOK':
        return 'CAVOK '
    line = 'VISIBILITY '

    #Visibility
    if visibility == '9999':
        line += '10 KILOMETERS OR MORE '
    else:
        if int(visibility) >= 5000:
            line += f'{round(int(visibility) / 1000)} KILOMETERS '
        else :
            line += f'{round(int(visibility))} METERS '

    #weather
    if not weather is None:
        for w in weather:
            line += f'{weather_map.get(w)} '

    if not len(clouds) == 0:
        print(f'[METAR_DECODER]Clouds were found, decoding {clouds}...')
        clouds_map = {
            'FEW': 'FEW CLOUDS',
            'SCT': 'SCATTERED CLOUDS',
            'BKN': 'BROKEN CLOUDS',
            'OVC': 'OVERCAST CLOUDS'
        }

        for cloud in clouds:
            print(f'Decoding cloud: {cloud}...')
            cloud_type = clouds_map.get(cloud[:3])
            print(f'Clouds v1 {cloud[3:]} Cloud v2 {cloud[4:]}')
            cloud_base = int(cloud[3:6]) * 100
            line += f'{cloud_type} AT {cloud_base} FEET '

    return line

def find_icao(metar):
    print(f'[METAR_DECODER] looking for ICAO in {metar}...')

    pattern = re.compile(r'(UK([A-Z]{2}))')

    for c in metar:
        if pattern.match(c.upper()):
            print(f'[METAR_DECODER] found ICAO: ({c})')
            return c
    print(f'[METAR_DECODER] no ICAO found')
    return None

def find_date(metar):
    print(f'[METAR_DECODER] looking for date in {metar}...')

    pattern = re.compile(r'\d{6}Z')

    for c in metar:
        if pattern.match(c.upper()):
            print(f'[METAR_DECODER] found date: ({c})')
            return c
    print(f'[METAR_DECODER] no date found')
    return None

def find_wind(metar):
    print(f'[METAR_DECODER] looking for wind in {metar}...')

    pattern = re.compile(
        r'^(?:\d{3}|VRB)(?:\d{2}|P49)(?:G(?:\d{2}|P49))?MPS$'
    )

    for c in metar:
        if pattern.fullmatch(c.upper()):
            print(f'[METAR_DECODER] found wind: ({c})')
            return c

    print(f'[METAR_DECODER] no wind found')
    return None

def find_variable_wind(metar):
    print(f'[METAR_DECODER] looking for variable wind in {metar}...')

    pattern = re.compile(r'(\d{3}V\d{3})')

    for c in metar:
        if pattern.match(c.upper()):
            print(f'[METAR_DECODER] found variable wind: ({c})')
            return c
    print(f'[METAR_DECODER] no variable wind found')
    return None


def find_visibility(metar):
    print(f'[METAR_DECODER] looking for visibility in {metar}...')

    pattern = re.compile(r'^(?!0000)\d{4}$|(CAVOK)')

    for c in metar:
        if pattern.match(c.upper()):
            print(f'[METAR_DECODER] found visibility: ({c})')
            if c == 'CAVOK':
                return 'CAVOK'
            else:
                return c[-4:]

    print(f'[METAR_DECODER] no visibility found')
    return None

def find_runway_visual_range(metar):
    print(f'[METAR_DECODER] looking for runway visual range in {metar}...')

    pattern = re.compile(r'(R\d{2}[LR]?/\d{4}[DU]?)')
    out = []
    for c in metar:
        if pattern.match(c.upper()):
            print(f'[METAR_DECODER] found runway visual range: ({c})')
            out.append(c)

    if len(out) > 0:
        return out

    print(f'[METAR_DECODER] no runway visual range found')
    return None

def find_precipitations(metar):
    print(f'[METAR_DECODER] looking for precipitations in {metar}')

    wx_keys = sorted(weather_map.keys(), key=len, reverse=True)

    out = []
    for c in metar:
        for k in wx_keys:
            if c.startswith(k):
                out.append(k)
                break

    return out


def find_clouds(metar):
    print(f'[METAR_DECODER] looking for clouds in {metar}')

    pattern = re.compile(r'(FEW|SCT|BKN|OVC)\d{3}([A-Z]+)?')

    all_clouds = []

    for c in metar:
        if pattern.match(c.upper()):
            print(f'[METAR_DECODER] found cloud: ({c})')
            all_clouds.append(c)
            print(f'[METAR_DECODER] searching for other clouds... ')

    print(f'Found {len(all_clouds)} clouds')
    return all_clouds

def find_temperature(metar):
    print(f'[METAR_DECODER] looking for temperature in {metar}')

    pattern = re.compile(r'(M)?\d{2}/(M)?\d{2}')

    for c in metar:
        if pattern.match(c.upper()):
            print(f'[METAR_DECODER] found temperature: ({c})')
            return c

    print(f'[Metar DECODER] no temperature found')
    return None

def find_pressure(metar):
    print(f'[METAR_DECODER] looking for pressure in {metar}')

    pattern = re.compile(r'Q\d{4}')

    for c in metar:
        if pattern.match(c.upper()):
            print(f'[METAR_DECODER] found pressure: ({c})')
            return c

    pattern = re.compile(r'Q\d{3}')
    for c in metar:
        if pattern.match(c.upper()):
            print(f'[METAR_DECODER] found pressure: ({c})')
            return c

    print(f'[Metar DECODER] no pressure found')
    return None

def find_trend(metar):
    print(f'[METAR_DECODER] looking for trend in {metar}')

    pattern = re.compile(r'NOSIG')
    for c in metar:
        if pattern.match(c.upper()):
            print(f'[METAR_DECODER] found trend: ({c})')
            return c

    print(f'[Metar DECODER] no trend found')
    return None

def wind_separated(wind):
    print(
        f'[METAR_DECODER] decoding wind to separate wind direction, speed, '
        f'gusts, and variable between from: {wind}'
    )

    separated_wind = {}

    if wind is None:
        print('[METAR_DECODER] No wind group received')
        return separated_wind

    wind_parts = str(wind).split(' ')
    pattern = re.compile(
        r'^(?P<direction>\d{3}|VRB)'
        r'(?P<speed>\d{2}|P49)'
        r'(?:G(?P<gusts>\d{2}|P49))?MPS$'
    )

    match = pattern.fullmatch(wind_parts[0].upper())

    if match:
        direction = match.group('direction')
        speed_code = match.group('speed')
        gust_code = match.group('gusts')

        speed = 50 if speed_code == 'P49' else int(speed_code)

        separated_wind.update({
            'direction': direction,
            'speed': speed
        })

        if gust_code is not None:
            gusts = 50 if gust_code == 'P49' else int(gust_code)
            separated_wind.update({'gusts': gusts})

    if len(wind_parts) >= 2:
        variable_pattern = re.compile(r'^(\d{3})V(\d{3})$')
        variable_match = variable_pattern.fullmatch(wind_parts[1])

        if variable_match:
            separated_wind.update({
                'variable_from': int(variable_match.group(1)),
                'variable_to': int(variable_match.group(2))
            })

    print(separated_wind)
    return separated_wind

def runway_visual_range_to_atis(rvr):
    if rvr is None:
        return ""
    line = ""

    trend_decode = {
        'U' : 'UPWARD',
        'N' : 'NO CHANGE',
        'D' : 'DOWNWARD'
    }

    for r in rvr:
        split = r.split('/')
        runway = split[0][1:]
        visibility = split[1][:4]
        trend = split[1][4]

        line += f" RUNWAY VISUAL RANGE RUNWAY {runway} {visibility} METERS {trend_decode[trend]}"

    return line

def decode(metar, code, appr=False, info="", recommendation=None): #metar = 'UKLL 080322Z 14504G05MPS CAVOK 13/09 Q1022'
    metar = metar.split(' ')

    icao = find_icao(metar)
    wind_std = find_wind(metar)
    wind_variable = find_variable_wind(metar)
    wind = wind_std

    if wind_variable is not None and wind is not None:
        wind += " " + wind_variable

    date = find_date(metar)
    visibility = find_visibility(metar)
    qnh = find_pressure(metar)
    weather = find_precipitations(metar) #array
    clouds = find_clouds(metar)
    temperature = find_temperature(metar)
    rwy_visual_range = find_runway_visual_range(metar)
    trend = find_trend(metar)

    qnh = int(qnh[1:])

    wind = wind_separated(wind)

    wind_direction = wind.get('direction', None)
    print(f'[DECODED] wind direction: {wind_direction}')
    wind_speed = wind.get('speed', 0)
    print(f'[DECODED] wind speed: {wind_speed}')
    wind_gusts = wind.get('gusts', 0)
    print(f'[DECODED] wind gusts: {wind_gusts}')
    wind_variable_from = wind.get('variable_from', None)
    print(f'[DECODED] wind variable_from: {wind_variable_from}')
    wind_variable_to = wind.get('variable_to', None)
    print(f'[DECODED] wind variable_to: {wind_variable_to}')

    if wind_speed == 0:
        wind_atis = 'WIND CALM '
    else:
        gusts = ''
        if wind_gusts > wind_speed:
            gusts = f'GUSTS {wind_gusts} METERS PER SECOND '

        if wind_direction == 'VRB':
            wind_atis = f'WIND VARIABLE {wind_speed} METERS PER SECOND {gusts}'
        else:
            wind_atis = f'WIND {wind_direction} DEGREES {wind_speed} METERS PER SECOND {gusts}'

        if wind_variable_from is not None:
            wind_atis += f'VARIABLE BETWEEN {wind_variable_from} AND {wind_variable_to} DEGREES '

    print(f'[METAR_DECODER] decoded wind: {wind_atis}')

    name = icao_to_name(icao)
    time = date_time_convertor(date)
    if recommendation is not None and recommendation.get("atis_phrase"):
        approach_type = recommendation["atis_phrase"]
        print(
            f'[METAR_DECODER] shared operational recommendation will be used: '
            f'{approach_type}'
        )
    else:
        approach_type = expected_approach(
            icao,
            wind_direction,
            wind_speed,
            visibility,
            rwy_visual_range,
            appr
        )
    transition_level = transition_level_calculations(qnh)
    visual_range = runway_visual_range_to_atis(rwy_visual_range)

    full_weather = set_full_weather(visibility, weather, clouds)

    remarks = ''
    #TODO: Determining if LVP is in effect IS REDUNDANT with runways and approaches. Make it one with global variable
    if visibility != 'CAVOK' and (int(visibility) <= 600 or int(get_minimum_rvr(rwy_visual_range)) <= 600):
        remarks = 'LOW VISIBILITY PROCEDURES IN EFFECT '

    return (f'{name} INFORMATION {code} AT TIME {time} EXPECT {approach_type}{visual_range} '
            f'TRANSITION LEVEL {transition_level} {wind_atis}'
            f'{full_weather}{temperature} QNH {qnh} {remarks}{info}ADVISE YOU HAVE INFORMATION '
            f'{code} ON FIRST CONTACT').upper()