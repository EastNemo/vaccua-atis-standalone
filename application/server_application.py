from atis import atis_generator


# Needed in case text/plain will be needed, not needed by default
def response(info):
    return info


def generate_atis(request_service, icao, code, time, appr, info, runway=None, runway_condition="dry",):

    atis = atis_generator.get_atis(
        icao,
        code,
        appr,
        info,
        runway=runway,
        runway_condition=runway_condition,
    )

    if atis is not None:
        request_service.set_last_request_time(time)
        request_service.add_previous_request(icao, time, atis)
        return atis

    return None
