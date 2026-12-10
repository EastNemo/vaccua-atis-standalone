import os
from datetime import datetime, timezone

from flask import request, render_template

from application.security import (
    MAX_INFO_LENGTH,
    VALID_APPROACHES,
    VALID_RUNWAY_CONDITIONS,
    is_supported_icao,
    is_valid_atis_code,
    normalize_icao,
)
from application.server_application import response, generate_atis
from database import get_runways
from services.active_atis_service import active_atis_service
from services.request_service import RequestsService

request_service = RequestsService()


def _valid_runway_idents(icao):
    idents = set()

    for runway in get_runways(icao):
        if runway.le_ident:
            idents.add(runway.le_ident.upper())
        if runway.he_ident:
            idents.add(runway.he_ident.upper())

    return idents


def get_atis():
    icao = normalize_icao(request.args.get("icao"))
    code = (request.args.get("code") or "").strip().upper()
    appr = (request.args.get("appr") or "").strip().lower()
    runway = (request.args.get("rwy") or "").strip().upper()
    runway_condition = (request.args.get("rwycond") or "dry").strip().lower()
    info = (request.args.get("info") or "").strip()

    if not icao or not code:
        print("[SERVER_APPLICATION] No icao or code provided")
        return response("Invalid request: missing icao or code")

    if icao == "$ATISAIRPORT" or code == "$ATISCODE":
        print("icao or code were not entered, an error will be thrown")
        return response("Invalid request: invalid icao or code")

    # EuroScope is intentionally public, but it only needs the six airports
    # supported by the server-side weather cache. Reject anything else before
    # any database/operational lookup.
    if not is_supported_icao(icao):
        return response("Invalid request: unsupported airport")

    if not is_valid_atis_code(code):
        print("[SERVER_APPLICATION] Invalid ATIS code")
        return response("Invalid request: ATIS code must be A-Z")

    if appr and appr not in VALID_APPROACHES:
        return response("Invalid request: invalid approach")

    if runway_condition not in VALID_RUNWAY_CONDITIONS:
        return response("Invalid request: invalid runway condition")

    if len(info) > MAX_INFO_LENGTH:
        return response("Invalid request: info line is too long")

    if runway and runway not in _valid_runway_idents(icao):
        return response("Invalid request: runway is not stored for this airport")

    # The fixed EuroScope URL supplies only ICAO + code. If the controller has
    # configured this airport in the portal, that server-side state becomes the
    # source of truth for both EuroScope and the web preview.
    active_configuration = active_atis_service.get_configuration(icao)

    if active_configuration is not None:
        print(
            f'[SERVER_APPLICATION] Using portal ATIS configuration for {icao}: '
            f'runway={active_configuration.runway}, '
            f'approach={active_configuration.approach}, '
            f'condition={active_configuration.runway_condition}'
        )

        # A portal ATIS letter overrides EuroScope so the text returned by /
        # matches the text currently shown in Dynamic ATIS. If the portal letter
        # is still blank, EuroScope's own $atiscode value remains usable.
        if active_configuration.code:
            code = active_configuration.code

        appr = active_configuration.approach or ""
        runway = active_configuration.runway or ""
        runway_condition = active_configuration.runway_condition
        info = active_configuration.info

        # Active state is normally written only by the validated API, but check
        # it again before using it on the public EuroScope endpoint.
        if not is_valid_atis_code(code):
            return response("Invalid active ATIS configuration")
        if appr and appr not in VALID_APPROACHES:
            return response("Invalid active ATIS configuration")
        if runway_condition not in VALID_RUNWAY_CONDITIONS:
            return response("Invalid active ATIS configuration")
        if len(info) > MAX_INFO_LENGTH:
            return response("Invalid active ATIS configuration")
        if runway and runway not in _valid_runway_idents(icao):
            return response("Invalid active ATIS configuration")

    if info:
        info = info.upper() + " "
    else:
        info = ""

    if not appr:
        print(
            "[SERVER_APPLICATION] Preferred approach was NOT specified, "
            "shared automatic runway/approach recommendation will be used"
        )
    else:
        print(
            f"[SERVER_APPLICATION] Preferred approach {appr} was specified "
            "and will be checked against the shared operational state"
        )

    current_request_time = datetime.now(timezone.utc)
    print('=========================================================================================')
    print(f'Request received at: {str(current_request_time)}')

    # Weather/API rate limiting is no longer done here. Requests from EuroScope
    # do not refresh METAR. They only render the latest 30-minute server cache.
    generated = generate_atis(
        request_service,
        icao,
        code,
        current_request_time,
        appr,
        info,
        runway=runway,
        runway_condition=runway_condition,
    )

    if generated is not None:
        return response(generated)

    # If the background cache is still warming up or an initial upstream
    # refresh failed, keep the old rendered ATIS as a last-resort fallback.
    previous = request_service.get_previous_request(icao)
    if previous is not None:
        print(
            '[SERVER_APPLICATION] Cached METAR is not available; '
            'previous rendered ATIS will be returned.'
        )
        return response(previous.atis)

    return response(
        'Weather data is not cached for this airport yet. '
        'The server refreshes METAR automatically; try again shortly.'
    )


def generate_link():
    return render_template(
        "generate.html",
        atis_url=(os.getenv("ATIS_PUBLIC_BASE_URL") or request.url_root).rstrip("/") + "/?icao=$atisairport&code=$atiscode"
    )
