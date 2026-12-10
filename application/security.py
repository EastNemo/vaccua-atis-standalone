import hmac
import os
import re
import time
from collections import deque
from functools import wraps
from threading import Lock

from flask import jsonify, request


# Airports intentionally exposed by the ATIS portal/API.
SUPPORTED_AIRPORTS = frozenset({
    "UKBB",
    "UKKK",
    "UKLL",
    "UKOO",
    "UKHH",
    "UKDD",
})

VALID_APPROACHES = frozenset({"ils", "vor", "ndb", "visual", "parallel"})
VALID_RUNWAY_CONDITIONS = frozenset({"dry", "wet", "contaminated"})

ORIGIN_HEADER = "X-ATIS-Origin-Key"
MAX_INFO_LENGTH = 500
MAX_API_BODY_BYTES = 16 * 1024

DEFAULT_API_READ_LIMIT_PER_MINUTE = 120
DEFAULT_API_WRITE_LIMIT_PER_MINUTE = 30

ATIS_CODE_PATTERN = re.compile(r"^[A-Z]$")
RATE_LOCK = Lock()
RATE_BUCKETS = {}


def normalize_icao(value):
    return (value or "").strip().upper()


def is_supported_icao(value):
    return normalize_icao(value) in SUPPORTED_AIRPORTS


def is_valid_atis_code(value):
    return bool(ATIS_CODE_PATTERN.fullmatch((value or "").strip().upper()))


def positive_int_from_env(name, default):
    try:
        value = int(os.getenv(name, str(default)))
        return value if value > 0 else default
    except (TypeError, ValueError):
        return default


def client_ip():
    if os.getenv("ALLOW_DIRECT_API") == "1":
        return request.remote_addr or "unknown"
    return (
        request.headers.get("CF-Connecting-IP")
        or request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        or request.remote_addr
        or "unknown"
    )


def rate_limit_result():
    is_write = request.method in {"POST", "PUT", "PATCH", "DELETE"}
    bucket_type = "write" if is_write else "read"
    limit = positive_int_from_env(
        "API_WRITE_LIMIT_PER_MINUTE" if is_write else "API_READ_LIMIT_PER_MINUTE",
        DEFAULT_API_WRITE_LIMIT_PER_MINUTE if is_write else DEFAULT_API_READ_LIMIT_PER_MINUTE,
    )

    now = time.monotonic()
    cutoff = now - 60.0
    key = (client_ip(), bucket_type)

    with RATE_LOCK:
        bucket = RATE_BUCKETS.setdefault(key, deque())

        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

        if len(bucket) >= limit:
            retry_after = max(1, int(60 - (now - bucket[0])))
            return jsonify({
                "status": "error",
                "message": "Too many API requests."
            }), 429, {"Retry-After": str(retry_after)}

        bucket.append(now)


        if len(RATE_BUCKETS) > 5000:
            stale_keys = []
            for bucket_key, timestamps in RATE_BUCKETS.items():
                while timestamps and timestamps[0] <= cutoff:
                    timestamps.popleft()
                if not timestamps:
                    stale_keys.append(bucket_key)
            for stale_key in stale_keys:
                RATE_BUCKETS.pop(stale_key, None)

    return None


def worker_only(view_function):
    """Require the secret header injected by the Cloudflare Worker.

    Set ALLOW_DIRECT_API=1 only for deliberate local development/testing.
    The secret is read at request time so dotenv/environment setup may happen
    before Flask begins serving requests.
    """

    @wraps(view_function)
    def wrapped(*args, **kwargs):
        if os.getenv("ALLOW_DIRECT_API") != "1":
            expected = os.getenv("ORIGIN_SECRET", "")
            supplied = request.headers.get(ORIGIN_HEADER, "")

            if not expected:
                return jsonify({
                    "status": "error",
                    "message": "API origin authentication is not configured."
                }), 503

            if not supplied or not hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8")):
                return jsonify({
                    "status": "error",
                    "message": "Forbidden."
                }), 403

        rate_limited = rate_limit_result()
        if rate_limited is not None:
            return rate_limited

        return view_function(*args, **kwargs)

    return wrapped
