import math
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from database import get_airport, get_runways
from services.weather_service import weather_service


WIND_PATTERN = re.compile(
    r'^(?P<direction>\d{3}|VRB)'
    r'(?P<speed>\d{2}|P49)'
    r'(?:G(?P<gust>\d{2}|P49))?MPS$'
)

RVR_PATTERN = re.compile(r'^R\d{2}[LRC]?/(?P<visibility>\d{4})')
VICINITY_WEATHER_PATTERN = re.compile(r'^(?:[+-])?VC[A-Z]{2,}$')

KYIV_TIMEZONE = ZoneInfo("Europe/Kyiv")
KNOTS_PER_MPS = 1.9438444924406

LVP_VISIBILITY_LIMITS = {
    "UKBB": 600,
    "UKLL": 600,
    "UKOO": 600,
    "UKKK": 600,
}

LVP_RUNWAYS = {
    "UKBB": "36R",
    "UKLL": "31",
    "UKOO": "34",
    "UKKK": "08",
}

# Times are local Kyiv time. The supplied "1700-192LT" entry is interpreted as
# 17:00-19:20 because the next published interval starts at 19:20.
PREFERENTIAL_RUNWAY_SCHEDULES = {
    "UKBB": [
        ((7, 0), (9, 30), "36R"),
        ((9, 30), (12, 30), "18L"),
        ((17, 0), (19, 20), "36R"),
        ((19, 20), (21, 30), "18L"),
    ],
}

# Tailwind limits supplied for the UKBB preferential runway system.
PREFERENTIAL_TAILWIND_LIMITS_KT = {
    "dry": 10.0,
    "wet": 5.0,
    "contaminated": 0.0,
}

PARALLEL_PAIRS = {
    "36R": "36L",
    "36L": "36R",
    "18L": "18R",
    "18R": "18L",
}


def _decode_speed(value):
    if value is None:
        return None
    if value == "P49":
        return 50
    return int(value)


def _angular_difference(first, second):
    diff = abs(first - second) % 360
    return min(diff, 360 - diff)


def _wind_components(runway_heading, wind_direction, wind_speed):
    if wind_direction is None or wind_speed is None:
        return None

    angle = _angular_difference(runway_heading, wind_direction)
    radians = math.radians(angle)

    signed_headwind = wind_speed * math.cos(radians)
    crosswind = abs(wind_speed * math.sin(radians))

    return {
        "angle_difference": round(angle, 1),
        "headwind": round(max(0, signed_headwind), 1),
        "tailwind": round(max(0, -signed_headwind), 1),
        "crosswind": round(crosswind, 1),
        "favorable": angle <= 90,
    }


def _minutes(hour_minute):
    hour, minute = hour_minute
    return hour * 60 + minute


class OperationalService:
    def __init__(self, weather_cache):
        self._weather_cache = weather_cache

    def _runway_end(self, ident, heading, has_ils, has_vor, has_ndb):
        approaches = {
            "ils": bool(has_ils),
            "vor": bool(has_vor),
            "ndb": bool(has_ndb),
        }

        return {
            "ident": ident,
            "heading": heading,
            "approaches": approaches,
            "available_approaches": [
                name.upper()
                for name, available in approaches.items()
                if available
            ],
        }

    def get_runway_ends(self, icao):
        runway_ends = []

        for runway in get_runways(icao):
            runway_ends.append(
                self._runway_end(
                    runway.le_ident,
                    runway.le_heading,
                    runway.le_has_ils,
                    runway.le_has_vor,
                    runway.le_has_ndb,
                )
            )

            he_heading = (runway.le_heading + 180) % 360
            if he_heading == 0:
                he_heading = 360

            runway_ends.append(
                self._runway_end(
                    runway.he_ident,
                    he_heading,
                    runway.he_has_ils,
                    runway.he_has_vor,
                    runway.he_has_ndb,
                )
            )

        return runway_ends

    def _parse_metar(self, metar):
        conditions = {
            "wind_direction": None,
            "wind_variable": False,
            "wind_speed": None,
            "wind_gust": None,
            "visibility": None,
            "minimum_rvr": None,
            "vicinity_weather": [],
        }

        if not metar:
            return conditions

        minimum_rvr = None

        for token in metar.split():
            upper_token = token.upper()

            match = WIND_PATTERN.fullmatch(upper_token)
            if match:
                direction = match.group("direction")
                conditions["wind_variable"] = direction == "VRB"
                conditions["wind_direction"] = (
                    None if direction == "VRB" else int(direction)
                )
                conditions["wind_speed"] = _decode_speed(match.group("speed"))
                conditions["wind_gust"] = _decode_speed(match.group("gust"))
                continue

            if upper_token == "CAVOK":
                conditions["visibility"] = 9999
                continue

            if VICINITY_WEATHER_PATTERN.fullmatch(upper_token):
                conditions["vicinity_weather"].append(upper_token)
                continue

            if re.fullmatch(r'\d{4}', token):
                value = int(token)
                if value != 0:
                    conditions["visibility"] = value
                continue

            rvr_match = RVR_PATTERN.match(upper_token)
            if rvr_match:
                value = int(rvr_match.group("visibility"))
                minimum_rvr = value if minimum_rvr is None else min(minimum_rvr, value)

        conditions["minimum_rvr"] = minimum_rvr
        return conditions

    def _automatic_approach(self, runway):
        if runway["approaches"]["ils"]:
            return "ILS"
        if runway["approaches"]["vor"]:
            return "VOR"
        if runway["approaches"]["ndb"]:
            return "NDB"
        return None

    def _approach_for_request(self, icao, runway, requested_approach):
        requested = (requested_approach or "").strip().lower()
        reasons = []

        if requested == "parallel" and icao == "UKBB":
            other_runway = PARALLEL_PAIRS.get(runway["ident"])
            if other_runway and runway["approaches"]["ils"]:
                return {
                    "approach": "PARALLEL ILS",
                    "atis_phrase": (
                        f'RUNWAY IN USE {runway["ident"]} AND RWY {other_runway}. '
                        'SIMULTANEOUS INDEPENDENT PARALLEL ILS APPROACHES IN OPERATION'
                    ),
                    "reasons": ["Parallel ILS was manually requested."],
                }

            reasons.append(
                "Parallel ILS was requested, but it is not available for the selected runway."
            )

        if requested in {"ils", "vor", "ndb"}:
            if runway["approaches"].get(requested):
                approach = requested.upper()
                return {
                    "approach": approach,
                    "atis_phrase": f'{approach} APPROACH RUNWAY {runway["ident"]}',
                    "reasons": [f'{approach} was manually requested and is available.'],
                }

            reasons.append(
                f'{requested.upper()} was requested but is not stored as available on RWY {runway["ident"]}.'
            )

        if requested == "visual":
            return {
                "approach": "VISUAL",
                "atis_phrase": f'VISUAL APPROACH RUNWAY {runway["ident"]}',
                "reasons": ["Visual approach was manually requested."],
            }

        automatic = self._automatic_approach(runway)

        if automatic is not None:
            reasons.append(
                f'{automatic} is the first available stored instrument approach for RWY {runway["ident"]}.'
            )
            return {
                "approach": automatic,
                "atis_phrase": f'{automatic} APPROACH RUNWAY {runway["ident"]}',
                "reasons": reasons,
            }

        reasons.append(
            f'No ILS, VOR or NDB approach is stored for RWY {runway["ident"]}.'
        )
        return {
            "approach": None,
            "atis_phrase": f'RUNWAY {runway["ident"]}',
            "reasons": reasons,
        }

    def preferential_runway_now(self, icao, now=None):
        schedule = PREFERENTIAL_RUNWAY_SCHEDULES.get(icao)
        if not schedule:
            return {
                "configured": False,
                "active": False,
                "runway": None,
                "local_time": None,
                "window": None,
            }

        local_now = now.astimezone(KYIV_TIMEZONE) if now else datetime.now(KYIV_TIMEZONE)
        minute_of_day = local_now.hour * 60 + local_now.minute

        for start, end, runway in schedule:
            if _minutes(start) <= minute_of_day < _minutes(end):
                return {
                    "configured": True,
                    "active": True,
                    "runway": runway,
                    "local_time": local_now.strftime("%H:%M"),
                    "window": (
                        f'{start[0]:02d}:{start[1]:02d}-'
                        f'{end[0]:02d}:{end[1]:02d} LT'
                    ),
                }

        return {
            "configured": True,
            "active": False,
            "runway": None,
            "local_time": local_now.strftime("%H:%M"),
            "window": None,
        }

    def _recommend(
        self,
        icao,
        runway_ends,
        conditions,
        requested_approach,
        requested_runway=None,
        runway_condition="dry",
        now=None,
    ):
        runway_condition = (runway_condition or "dry").strip().lower()
        if runway_condition not in PREFERENTIAL_TAILWIND_LIMITS_KT:
            runway_condition = "dry"

        preferential = self.preferential_runway_now(icao, now=now)
        preferential.update({
            "eligible": None,
            "blocked_by": [],
            "runway_condition": runway_condition,
            "tailwind_limit_kt": PREFERENTIAL_TAILWIND_LIMITS_KT[runway_condition],
        })

        recommendation = {
            "runway": None,
            "runways": [],
            "approach": None,
            "atis_phrase": "RUNWAY ASSIGNMENT AND APPROACH BY ATC",
            "reasons": [],
            "based_on": "none",
            "lvp_in_effect": False,
            "requested_approach": (requested_approach or "").lower() or None,
            "requested_runway": (requested_runway or "").upper() or None,
            "runway_condition": runway_condition,
            "preferential": preferential,
        }

        if not runway_ends:
            recommendation["reasons"].append(
                "No runway information is stored for this airport."
            )
            return recommendation

        wind_speed = conditions["wind_speed"]
        wind_direction = conditions["wind_direction"]

        # Calculate wind components once so every branch, including manual and
        # preferential selection, uses the same values.
        for runway in runway_ends:
            runway["wind"] = _wind_components(
                runway["heading"],
                wind_direction,
                wind_speed,
            )

        visibility = conditions["visibility"]
        minimum_rvr = conditions["minimum_rvr"]
        lvp_limit = LVP_VISIBILITY_LIMITS.get(icao)
        lvp_by_visibility = (
            lvp_limit is not None
            and visibility is not None
            and visibility <= lvp_limit
        )
        lvp_by_rvr = (
            lvp_limit is not None
            and minimum_rvr is not None
            and minimum_rvr <= lvp_limit
        )
        lvp_active = lvp_by_visibility or lvp_by_rvr

        # Manual runway choice has the highest priority. This is what makes a
        # click in the portal an actual ATIS override rather than a visual-only
        # selection. LVP still constrains the approach type: a visual approach
        # cannot be selected while the project's low-visibility logic is active.
        manual_runway = (requested_runway or "").strip().upper()
        if manual_runway:
            runway = next(
                (item for item in runway_ends if item["ident"] == manual_runway),
                None,
            )

            if runway is not None:
                effective_requested_approach = requested_approach
                visual_blocked_by_lvp = (
                    lvp_active
                    and (requested_approach or "").strip().lower() == "visual"
                )

                if visual_blocked_by_lvp:
                    effective_requested_approach = None

                approach = self._approach_for_request(
                    icao,
                    runway,
                    effective_requested_approach,
                )

                recommendation.update({
                    "runway": runway["ident"],
                    "runways": [runway["ident"]],
                    "approach": approach["approach"],
                    "atis_phrase": approach["atis_phrase"],
                    "based_on": "manual",
                    "lvp_in_effect": lvp_active,
                })
                recommendation["reasons"].append(
                    f'RWY {runway["ident"]} was manually selected by the controller.'
                )

                if runway.get("wind") is not None:
                    wind = runway["wind"]
                    if wind["tailwind"] > 0:
                        recommendation["reasons"].append(
                            f'Current calculated tailwind component is {wind["tailwind"]:.1f} m/s.'
                        )
                    else:
                        recommendation["reasons"].append(
                            f'Current calculated headwind component is {wind["headwind"]:.1f} m/s.'
                        )

                if visual_blocked_by_lvp:
                    recommendation["reasons"].append(
                        "Visual approach selection is not permitted while low visibility procedures are active."
                    )

                recommendation["reasons"].extend(approach["reasons"])
                return recommendation

            recommendation["reasons"].append(
                f'Manually requested RWY {manual_runway} is not stored for {icao}; automatic selection is used instead.'
            )

        # Existing low-visibility logic remains above the preferential runway
        # system. This also prevents the UKBB PRS from being used when the app's
        # CAT II/III/LVP condition is active.
        if lvp_limit is not None:
            if lvp_active:
                configured_runway = LVP_RUNWAYS.get(icao)
                runway = next(
                    (item for item in runway_ends if item["ident"] == configured_runway),
                    None,
                )

                if runway is not None:
                    approach = self._approach_for_request(
                        icao,
                        runway,
                        "ils",
                    )

                    recommendation.update({
                        "runway": runway["ident"],
                        "runways": [runway["ident"]],
                        "approach": approach["approach"],
                        "atis_phrase": approach["atis_phrase"],
                        "based_on": "lvp",
                        "lvp_in_effect": True,
                    })
                    recommendation["preferential"]["eligible"] = False
                    recommendation["preferential"]["blocked_by"].append(
                        "Low visibility/CAT II-III logic is active."
                    )
                    recommendation["reasons"].append(
                        f'Low visibility threshold of {lvp_limit} m is reached; preferential runway scheduling is not applied.'
                    )
                    recommendation["reasons"].extend(approach["reasons"])
                    return recommendation

        # UKBB time-based preferential runway system. Airports without supplied
        # preferential rules simply skip this block.
        if preferential["active"]:
            scheduled_runway = next(
                (item for item in runway_ends if item["ident"] == preferential["runway"]),
                None,
            )

            if scheduled_runway is None:
                preferential["eligible"] = False
                preferential["blocked_by"].append(f'Scheduled RWY {preferential["runway"]} is not stored in the database.')
            else:
                if conditions["vicinity_weather"]:
                    preferential["blocked_by"].append('Weather phenomena in the vicinity are present: '+ ", ".join(conditions["vicinity_weather"]))

                tailwind_limit = preferential["tailwind_limit_kt"]
                wind = scheduled_runway.get("wind")

                if wind_speed is not None and wind_speed <= 1:
                    tailwind_kt = 0.0
                elif wind is not None:
                    tailwind_kt = wind["tailwind"] * KNOTS_PER_MPS
                else:
                    tailwind_kt = None

                if tailwind_kt is None:
                    preferential["blocked_by"].append("Tailwind component cannot be verified from the cached METAR.")
                elif tailwind_kt > tailwind_limit + 1e-9:
                    preferential["blocked_by"].append(
                        f'Tailwind component {tailwind_kt:.1f} kt exceeds the '
                        f'{tailwind_limit:g} kt limit for a {runway_condition} runway.'
                    )

                preferential["eligible"] = not preferential["blocked_by"]

                if preferential["eligible"]:
                    approach = self._approach_for_request(
                        icao,
                        scheduled_runway,
                        requested_approach,
                    )

                    recommendation.update({
                        "runway": scheduled_runway["ident"],
                        "runways": [scheduled_runway["ident"]],
                        "approach": approach["approach"],
                        "atis_phrase": approach["atis_phrase"],
                        "based_on": "preferential",
                    })
                    recommendation["reasons"].append(
                        f'UKBB preferential runway schedule is active at '
                        f'{preferential["local_time"]} LT ({preferential["window"]}): '
                        f'RWY {scheduled_runway["ident"]}.'
                    )
                    if tailwind_kt is not None:
                        recommendation["reasons"].append(
                            f'Tailwind component {tailwind_kt:.1f} kt is within the '
                            f'{tailwind_limit:g} kt limit for a {runway_condition} runway.'
                        )
                    recommendation["reasons"].extend(approach["reasons"])
                    return recommendation

                recommendation["reasons"].append(
                    f'UKBB preferential schedule would use RWY {scheduled_runway["ident"]} '
                    f'at {preferential["local_time"]} LT, but the preferential system is not applied: '
                    + "; ".join(preferential["blocked_by"])
                )

        if wind_speed is None:
            recommendation["reasons"].append(
                "Cached METAR does not contain a usable wind group."
            )
            return recommendation

        if wind_speed <= 1:
            recommendation["reasons"].append(
                "Wind is calm; wind alone does not determine a runway."
            )
            return recommendation

        if conditions["wind_variable"] or wind_direction is None:
            recommendation["reasons"].append(
                "Wind direction is variable; wind alone does not determine a runway."
            )
            return recommendation

        best_angle = min(
            runway["wind"]["angle_difference"]
            for runway in runway_ends
            if runway.get("wind") is not None
        )

        candidates = [
            runway
            for runway in runway_ends
            if runway.get("wind") is not None
            and abs(runway["wind"]["angle_difference"] - best_angle) <= 1.0
        ]

        recommendation["runways"] = [runway["ident"] for runway in candidates]
        recommendation["based_on"] = "wind"

        if len(candidates) != 1:
            recommendation["runway"] = " / ".join(
                runway["ident"] for runway in candidates
            )
            recommendation["reasons"].append(
                f'Wind {wind_direction:03d}°/{wind_speed} m/s equally favours '
                f'{recommendation["runway"]}; no additional preferential runway rule is applied.'
            )
            return recommendation

        runway = candidates[0]
        approach = self._approach_for_request(
            icao,
            runway,
            requested_approach,
        )

        recommendation.update({
            "runway": runway["ident"],
            "approach": approach["approach"],
            "atis_phrase": approach["atis_phrase"],
        })

        recommendation["reasons"].append(
            f'Wind {wind_direction:03d}°/{wind_speed} m/s favours RWY {runway["ident"]} '
            f'({runway["wind"]["angle_difference"]:.0f}° from runway heading).'
        )
        recommendation["reasons"].extend(approach["reasons"])

        return recommendation

    def get_airport_state(
        self,
        icao,
        requested_approach=None,
        requested_runway=None,
        runway_condition="dry",
        now=None,
    ):
        icao = icao.upper()
        airport = get_airport(icao)

        if airport is None:
            return None

        snapshot = self._weather_cache.get_snapshot(icao)
        cache = self._weather_cache.get_cache_info(icao)
        runway_ends = self.get_runway_ends(icao)

        conditions = self._parse_metar(snapshot.metar if snapshot else None)
        recommendation = self._recommend(
            icao,
            runway_ends,
            conditions,
            requested_approach,
            requested_runway=requested_runway,
            runway_condition=runway_condition,
            now=now,
        )

        recommended_runways = set(recommendation["runways"])
        for runway in runway_ends:
            if "wind" not in runway:
                runway["wind"] = _wind_components(
                    runway["heading"],
                    conditions["wind_direction"],
                    conditions["wind_speed"],
                )
            runway["recommended"] = runway["ident"] in recommended_runways
            runway["recommendation_basis"] = (
                recommendation["based_on"] if runway["recommended"] else None
            )

        return {
            "status": "ok",
            "airport": {
                "icao": airport.icao,
                "name": airport.name,
                "municipality": airport.municipality,
                "has_atis": airport.has_atis,
            },
            "weather": {
                "metar": snapshot.metar if snapshot else None,
                "wind_direction": conditions["wind_direction"],
                "wind_variable": conditions["wind_variable"],
                "wind_speed": conditions["wind_speed"],
                "wind_gust": conditions["wind_gust"],
                "visibility": conditions["visibility"],
                "minimum_rvr": conditions["minimum_rvr"],
                "vicinity_weather": conditions["vicinity_weather"],
                "cache": cache,
            },
            "recommendation": recommendation,
            "runways": runway_ends,
        }


operational_service = OperationalService(weather_service)
