from database import get_airport
from metar import metar_decoder
from services.operational_service import operational_service
from services.weather_service import weather_service


def get_atis(icao, code, appr, info, runway=None, runway_condition="dry"):
    airport = get_airport(icao)

    print(
        f'[ATIS_GENERATOR] Looking for {icao} in the DB and using '
        f'the server-side cached METAR...'
    )

    if airport is None:
        print(f'[ATIS_GENERATOR] Airport {icao} not in the DB')
        return None

    snapshot = weather_service.get_snapshot(icao)

    if snapshot is None:
        print(
            f'[ATIS_GENERATOR] No cached METAR is available for {icao} yet.'
        )
        return None

    metar = snapshot.metar

    if airport.has_atis:
        state = operational_service.get_airport_state(icao, requested_approach=appr, requested_runway=runway, runway_condition=runway_condition,)

        recommendation = (
            state.get("recommendation") if state is not None else None
        )

        print(
            f'[ATIS_GENERATOR] {icao} has ATIS, generating ATIS from '
            f'cached METAR {metar}...'
        )

        return metar_decoder.decode(metar, code, appr, info, recommendation=recommendation,)

    print(
        f'[ATIS_GENERATOR] {icao} does not have ATIS, '
        f'returning cached METAR {metar}...'
    )

    return metar
