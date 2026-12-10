from flask import jsonify, request

from application.security import (
    MAX_INFO_LENGTH,
    VALID_APPROACHES,
    VALID_RUNWAY_CONDITIONS,
    is_supported_icao,
    is_valid_atis_code,
    normalize_icao,
    worker_only,
)
from atis import atis_generator
from database import get_airport, get_runways
from services.active_atis_service import (
    ActiveAtisRevisionConflict,
    active_atis_service,
)
from services.airport_control_service import airport_control_service
from services.operational_service import operational_service


CONTROLLER_ID_HEADER = "X-ATIS-Controller-ID"
CONTROL_TOKEN_HEADER = "X-ATIS-Control-Token"


def _valid_runway_idents(icao):
    idents = set()

    for runway in get_runways(icao):
        if runway.le_ident:
            idents.add(runway.le_ident.upper())
        if runway.he_ident:
            idents.add(runway.he_ident.upper())

    return idents


def _validate_operational_inputs(icao, approach, runway, runway_condition):
    """Validate all user-controlled values before operational/DB logic."""
    icao = normalize_icao(icao)
    approach = (approach or "").strip().lower()
    runway = (runway or "").strip().upper()
    runway_condition = (runway_condition or "dry").strip().lower()

    if not is_supported_icao(icao):
        return None, (jsonify({
            "status": "error",
            "message": "Unsupported airport."
        }), 404)

    if approach and approach not in VALID_APPROACHES:
        return None, (jsonify({
            "status": "error",
            "message": "Invalid approach type."
        }), 400)

    if runway_condition not in VALID_RUNWAY_CONDITIONS:
        return None, (jsonify({
            "status": "error",
            "message": "Invalid runway condition."
        }), 400)

    if runway and runway not in _valid_runway_idents(icao):
        return None, (jsonify({
            "status": "error",
            "message": f"RWY {runway} is not stored for {icao}."
        }), 400)

    return {
        "icao": icao,
        "approach": approach,
        "runway": runway,
        "runway_condition": runway_condition,
    }, None


def _control_credentials():
    return (
        (request.headers.get(CONTROLLER_ID_HEADER) or "").strip(),
        (request.headers.get(CONTROL_TOKEN_HEADER) or "").strip(),
    )


def _control_status(icao):
    controller_id, token = _control_credentials()
    return airport_control_service.status(icao, controller_id, token)


def _require_control(icao):
    controller_id, token = _control_credentials()

    if not controller_id or not token:
        return None, (jsonify({
            "status": "control_required",
            "message": "Take control of this airport before changing its ATIS."
        }), 409)

    if not airport_control_service.owns_control(icao, controller_id, token):
        return None, (jsonify({
            "status": "control_conflict",
            "message": f"{icao} ATIS is currently controlled by another session."
        }), 409)

    return {
        "controller_id": controller_id,
        "token": token,
    }, None


def _parse_revision(value):
    if value is None or value == "":
        return None

    try:
        revision = int(value)
    except (TypeError, ValueError):
        return None

    return revision if revision >= 0 else None


def _shared_configuration_payload(icao):
    configuration = active_atis_service.get_configuration(icao)
    if configuration is None:
        return None, 0
    return configuration.to_dict(), configuration.revision


def health():
    return jsonify({"status": "ok"}), 200


@worker_only
def get_airport_approach(icao):
    icao = normalize_icao(icao)
    requested_runway_condition = (request.args.get("rwycond") or "dry").lower()

    values, error = _validate_operational_inputs(
        icao,
        "",
        "",
        requested_runway_condition,
    )
    if error:
        return error

    shared_configuration = active_atis_service.get_configuration(icao)

    if shared_configuration is not None:
        active_approach = shared_configuration.approach or ""
        active_runway = shared_configuration.runway or ""
        active_runway_condition = shared_configuration.runway_condition
    else:
        active_approach = ""
        active_runway = ""
        active_runway_condition = values["runway_condition"]

    effective_values, error = _validate_operational_inputs(
        icao,
        active_approach,
        active_runway,
        active_runway_condition,
    )
    if error:
        return error

    # The active configuration shown to every browser is the shared server
    # configuration used by EuroScope. If no shared configuration exists yet,
    # it naturally falls back to the automatic recommendation.
    state = operational_service.get_airport_state(
        icao,
        requested_approach=effective_values["approach"] or None,
        requested_runway=effective_values["runway"] or None,
        runway_condition=effective_values["runway_condition"],
    )

    if state is None:
        return jsonify({
            "status": "error",
            "message": "Airport operational state is unavailable."
        }), 404

    automatic_state = operational_service.get_airport_state(
        icao,
        requested_approach=None,
        requested_runway=None,
        runway_condition=effective_values["runway_condition"],
    )

    if automatic_state is not None:
        state["automatic_recommendation"] = automatic_state["recommendation"]

    state["active_configuration"] = state["recommendation"]
    state["shared_configuration"] = (
        shared_configuration.to_dict() if shared_configuration is not None else None
    )
    state["configuration_revision"] = (
        shared_configuration.revision if shared_configuration is not None else 0
    )
    state["control"] = _control_status(icao)

    return jsonify(state), 200


@worker_only
def acquire_airport_control(icao):
    icao = normalize_icao(icao)

    if not is_supported_icao(icao):
        return jsonify({
            "status": "error",
            "message": "Unsupported airport."
        }), 404

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "status": "error",
            "message": "A JSON object is required."
        }), 400

    controller_id = (data.get("controller_id") or "").strip()
    existing_token = (data.get("lease_token") or "").strip()

    if not controller_id or len(controller_id) > 128:
        return jsonify({
            "status": "error",
            "message": "A valid controller session ID is required."
        }), 400

    lease, created = airport_control_service.acquire(
        icao,
        controller_id,
        existing_token=existing_token,
    )

    if lease is None:
        return jsonify({
            "status": "control_conflict",
            "message": f"{icao} ATIS is currently controlled by another session.",
            "control": airport_control_service.status(icao, controller_id, existing_token),
        }), 409

    shared_configuration, revision = _shared_configuration_payload(icao)

    return jsonify({
        "status": "ok",
        "created": created,
        "lease_token": lease.token,
        "control": airport_control_service.status(
            icao,
            controller_id,
            lease.token,
        ),
        "shared_configuration": shared_configuration,
        "configuration_revision": revision,
    }), 200


@worker_only
def heartbeat_airport_control(icao):
    icao = normalize_icao(icao)

    if not is_supported_icao(icao):
        return jsonify({
            "status": "error",
            "message": "Unsupported airport."
        }), 404

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "status": "error",
            "message": "A JSON object is required."
        }), 400

    controller_id = (data.get("controller_id") or "").strip()
    token = (data.get("lease_token") or "").strip()
    user_activity = data.get("user_activity") is True

    lease = airport_control_service.heartbeat(
        icao,
        controller_id,
        token,
        user_activity=user_activity,
    )
    if lease is None:
        return jsonify({
            "status": "control_lost",
            "message": f"Control of {icao} has expired or belongs to another session."
        }), 409

    return jsonify({
        "status": "ok",
        "control": airport_control_service.status(
            icao,
            controller_id,
            token,
        ),
    }), 200


@worker_only
def release_airport_control(icao):
    icao = normalize_icao(icao)

    if not is_supported_icao(icao):
        return jsonify({
            "status": "error",
            "message": "Unsupported airport."
        }), 404

    controller_id, token = _control_credentials()

    if not controller_id or not token:
        return jsonify({
            "status": "control_required",
            "message": "No control lease was supplied."
        }), 409

    released = airport_control_service.release(icao, controller_id, token)

    if not released:
        return jsonify({
            "status": "control_conflict",
            "message": f"{icao} ATIS is controlled by another session."
        }), 409

    return jsonify({
        "status": "ok",
        "icao": icao,
        "released": True,
    }), 200


@worker_only
def set_active_atis_configuration(icao):
    """Store the portal's active ATIS state for use by EuroScope requests.

    A valid per-airport edit lease is mandatory. The caller must also submit
    the revision it last observed so stale tabs cannot overwrite newer state.
    """
    icao = normalize_icao(icao)

    if not is_supported_icao(icao):
        return jsonify({
            "status": "error",
            "message": "Unsupported airport."
        }), 404

    control_credentials, control_error = _require_control(icao)
    if control_error:
        return control_error

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "status": "error",
            "message": "A JSON object is required."
        }), 400

    expected_revision = _parse_revision(data.get("expected_revision"))
    if expected_revision is None:
        return jsonify({
            "status": "error",
            "message": "A valid expected_revision is required."
        }), 400

    code = (data.get("code") or "").strip().upper()
    runway = (data.get("runway") or "").strip().upper()
    approach = (data.get("approach") or "").strip().lower()
    runway_condition = (data.get("runway_condition") or "dry").strip().lower()
    info = (data.get("info") or "").strip()

    if code and not is_valid_atis_code(code):
        return jsonify({
            "status": "error",
            "message": "ATIS letter must be one ASCII letter from A to Z."
        }), 400

    if len(info) > MAX_INFO_LENGTH:
        return jsonify({
            "status": "error",
            "message": f"Info line cannot exceed {MAX_INFO_LENGTH} characters."
        }), 400

    values, error = _validate_operational_inputs(
        icao,
        approach,
        runway,
        runway_condition,
    )
    if error:
        return error

    if get_airport(icao) is None:
        return jsonify({
            "status": "error",
            "message": "Airport is not present in the database."
        }), 404

    state = operational_service.get_airport_state(
        icao,
        requested_approach=values["approach"] or None,
        requested_runway=values["runway"] or None,
        runway_condition=values["runway_condition"],
    )

    if state is None:
        return jsonify({
            "status": "error",
            "message": "Airport operational state is unavailable."
        }), 404

    try:
        configuration = active_atis_service.set_configuration(
            icao=icao,
            code=code or None,
            runway=values["runway"] or None,
            approach=values["approach"] or None,
            runway_condition=values["runway_condition"],
            info=info,
            expected_revision=expected_revision,
        )
    except ActiveAtisRevisionConflict as conflict:
        current = active_atis_service.get_configuration(icao)
        return jsonify({
            "status": "revision_conflict",
            "message": "ATIS configuration changed in another request. Reloading current state is required.",
            "current_revision": conflict.current_revision,
            "configuration": current.to_dict() if current is not None else None,
        }), 409

    airport_control_service.mark_activity(
        icao,
        control_credentials["controller_id"],
        control_credentials["token"],
    )

    return jsonify({
        "status": "ok",
        "configuration": configuration.to_dict(),
        "configuration_revision": configuration.revision,
    }), 200


@worker_only
def clear_active_atis_configuration(icao):
    """Clear shared ATIS overrides while retaining the controller lease."""
    icao = normalize_icao(icao)

    if not is_supported_icao(icao):
        return jsonify({
            "status": "error",
            "message": "Unsupported airport."
        }), 404

    control_credentials, control_error = _require_control(icao)
    if control_error:
        return control_error

    data = request.get_json(silent=True) or {}
    expected_revision = _parse_revision(data.get("expected_revision"))
    if expected_revision is None:
        return jsonify({
            "status": "error",
            "message": "A valid expected_revision is required."
        }), 400

    try:
        removed = active_atis_service.clear_configuration(
            icao,
            expected_revision=expected_revision,
        )
    except ActiveAtisRevisionConflict as conflict:
        current = active_atis_service.get_configuration(icao)
        return jsonify({
            "status": "revision_conflict",
            "message": "ATIS configuration changed in another request.",
            "current_revision": conflict.current_revision,
            "configuration": current.to_dict() if current is not None else None,
        }), 409

    airport_control_service.mark_activity(
        icao,
        control_credentials["controller_id"],
        control_credentials["token"],
    )

    return jsonify({
        "status": "ok",
        "icao": icao,
        "cleared": removed is not None,
        "configuration_revision": 0,
    }), 200


@worker_only
def get_atis_preview():
    """Render the same active ATIS state that EuroScope will receive.

    Weather is never refreshed here. A shared portal configuration, when one
    exists, is authoritative. View-only browsers therefore see the same ATIS as
    the controller holding the edit lease and as EuroScope's root endpoint.
    """
    icao = normalize_icao(request.args.get("icao"))
    query_code = (request.args.get("code") or "").strip().upper()
    query_approach = (request.args.get("appr") or "").strip().lower()
    query_runway = (request.args.get("rwy") or "").strip().upper()
    query_runway_condition = (request.args.get("rwycond") or "dry").strip().lower()
    query_info = (request.args.get("info") or "").strip()

    if not icao:
        return jsonify({
            "status": "incomplete",
            "message": "Select an airport to generate ATIS."
        }), 400

    if len(query_info) > MAX_INFO_LENGTH:
        return jsonify({
            "status": "error",
            "message": f"Info line cannot exceed {MAX_INFO_LENGTH} characters."
        }), 400

    if query_code and not is_valid_atis_code(query_code):
        return jsonify({
            "status": "error",
            "message": "ATIS letter must be one ASCII letter from A to Z."
        }), 400

    values, error = _validate_operational_inputs(
        icao,
        query_approach,
        query_runway,
        query_runway_condition,
    )
    if error:
        return error

    active_configuration = active_atis_service.get_configuration(icao)

    if active_configuration is not None:
        code = active_configuration.code or query_code
        requested_approach = active_configuration.approach or ""
        requested_runway = active_configuration.runway or ""
        runway_condition = active_configuration.runway_condition
        info = active_configuration.info
    else:
        code = query_code
        requested_approach = values["approach"]
        requested_runway = values["runway"]
        runway_condition = values["runway_condition"]
        info = query_info

    if not code:
        return jsonify({
            "status": "incomplete",
            "message": "Enter an ATIS letter to generate ATIS."
        }), 400

    if not is_valid_atis_code(code):
        return jsonify({
            "status": "error",
            "message": "ATIS letter must be one ASCII letter from A to Z."
        }), 400

    effective_values, error = _validate_operational_inputs(
        icao,
        requested_approach,
        requested_runway,
        runway_condition,
    )
    if error:
        return error

    if len(info) > MAX_INFO_LENGTH:
        return jsonify({
            "status": "error",
            "message": f"Info line cannot exceed {MAX_INFO_LENGTH} characters."
        }), 400

    formatted_info = f"{info} " if info else ""

    atis = atis_generator.get_atis(
        icao,
        code,
        effective_values["approach"],
        formatted_info.upper(),
        runway=effective_values["runway"] or None,
        runway_condition=effective_values["runway_condition"],
    )

    if atis is None:
        return jsonify({
            "status": "warming",
            "message": (
                "ATIS cannot be generated yet. The server-side METAR cache "
                "may still be warming up for this airport."
            )
        }), 503

    return jsonify({
        "status": "ok",
        "icao": icao,
        "code": code,
        "atis": atis,
        "using_portal_configuration": active_configuration is not None,
        "configuration_revision": (
            active_configuration.revision if active_configuration is not None else 0
        ),
    }), 200
