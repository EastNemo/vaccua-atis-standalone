from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe
from threading import RLock


LEASE_SECONDS = 90
IDLE_SECONDS = 10 * 60


@dataclass
class AirportControlLease:
    icao: str
    controller_id: str
    token: str
    acquired_at: datetime
    last_seen: datetime
    last_activity: datetime
    expires_at: datetime

    def public_dict(self, controlled_by_you=False, idle_seconds=IDLE_SECONDS):
        now = datetime.now(timezone.utc)
        idle_expires_at = self.last_activity + timedelta(seconds=idle_seconds)
        return {
            "icao": self.icao,
            "controlled": True,
            "controlled_by_you": controlled_by_you,
            "expires_at": self.expires_at.isoformat(),
            "seconds_remaining": max(0, int((self.expires_at - now).total_seconds())),
            "idle_expires_at": idle_expires_at.isoformat(),
            "idle_seconds_remaining": max(
                0,
                int((idle_expires_at - now).total_seconds())
            ),
            "idle_timeout_seconds": idle_seconds,
        }


class AirportControlService:
    """Short-lived edit leases for shared per-airport ATIS configuration.

    The service deliberately stores no identity beyond a random browser/session
    identifier. A lease only answers one question: which browser session may
    modify a given airport's shared ATIS configuration right now?
    """

    def __init__(self, lease_seconds=LEASE_SECONDS, idle_seconds=IDLE_SECONDS):
        self._lease_seconds = lease_seconds
        self._idle_seconds = idle_seconds
        self._leases: dict[str, AirportControlLease] = {}
        self._lock = RLock()

    @staticmethod
    def _normalize_icao(icao):
        return (icao or "").strip().upper()

    @staticmethod
    def _normalize_controller_id(controller_id):
        return (controller_id or "").strip()

    @staticmethod
    def _normalize_token(token):
        return (token or "").strip()

    def _purge_if_expired_locked(self, icao, now=None):
        now = now or datetime.now(timezone.utc)
        lease = self._leases.get(icao)

        if lease is None:
            return None

        technical_expired = lease.expires_at <= now
        idle_expired = (
            lease.last_activity + timedelta(seconds=self._idle_seconds)
            <= now
        )

        if technical_expired or idle_expired:
            self._leases.pop(icao, None)
            return None

        return lease

    def status(self, icao, controller_id=None, token=None):
        icao = self._normalize_icao(icao)
        controller_id = self._normalize_controller_id(controller_id)
        token = self._normalize_token(token)
        now = datetime.now(timezone.utc)

        with self._lock:
            lease = self._purge_if_expired_locked(icao, now)
            if lease is None:
                return {
                    "icao": icao,
                    "controlled": False,
                    "controlled_by_you": False,
                    "expires_at": None,
                    "seconds_remaining": 0,
                    "idle_expires_at": None,
                    "idle_seconds_remaining": 0,
                    "idle_timeout_seconds": self._idle_seconds,
                }

            owned = bool(
                controller_id
                and token
                and lease.controller_id == controller_id
                and lease.token == token
            )
            return lease.public_dict(
                controlled_by_you=owned,
                idle_seconds=self._idle_seconds,
            )

    def acquire(self, icao, controller_id, existing_token=None):
        icao = self._normalize_icao(icao)
        controller_id = self._normalize_controller_id(controller_id)
        existing_token = self._normalize_token(existing_token)
        now = datetime.now(timezone.utc)

        if not controller_id:
            raise ValueError("controller_id is required")

        with self._lock:
            current = self._purge_if_expired_locked(icao, now)

            # A page refresh can resume the same lease when it still possesses
            # the token previously issued by the server.
            if current is not None:
                if current.controller_id == controller_id and existing_token and current.token == existing_token:
                    current.last_seen = now
                    current.last_activity = now
                    current.expires_at = now + timedelta(seconds=self._lease_seconds)
                    return current, False

                return None, False

            lease = AirportControlLease(
                icao=icao,
                controller_id=controller_id,
                token=token_urlsafe(32),
                acquired_at=now,
                last_seen=now,
                last_activity=now,
                expires_at=now + timedelta(seconds=self._lease_seconds),
            )
            self._leases[icao] = lease
            return lease, True

    def heartbeat(self, icao, controller_id, token, user_activity=False):
        icao = self._normalize_icao(icao)
        controller_id = self._normalize_controller_id(controller_id)
        token = self._normalize_token(token)
        now = datetime.now(timezone.utc)

        with self._lock:
            lease = self._purge_if_expired_locked(icao, now)
            if lease is None:
                return None

            if lease.controller_id != controller_id or lease.token != token:
                return None

            lease.last_seen = now
            if user_activity:
                lease.last_activity = now
            lease.expires_at = now + timedelta(seconds=self._lease_seconds)
            return lease

    def mark_activity(self, icao, controller_id, token):
        icao = self._normalize_icao(icao)
        controller_id = self._normalize_controller_id(controller_id)
        token = self._normalize_token(token)
        now = datetime.now(timezone.utc)

        with self._lock:
            lease = self._purge_if_expired_locked(icao, now)
            if lease is None:
                return None

            if lease.controller_id != controller_id or lease.token != token:
                return None

            lease.last_activity = now
            lease.last_seen = now
            lease.expires_at = now + timedelta(seconds=self._lease_seconds)
            return lease

    def release(self, icao, controller_id, token):
        icao = self._normalize_icao(icao)
        controller_id = self._normalize_controller_id(controller_id)
        token = self._normalize_token(token)
        now = datetime.now(timezone.utc)

        with self._lock:
            lease = self._purge_if_expired_locked(icao, now)
            if lease is None:
                return True

            if lease.controller_id != controller_id or lease.token != token:
                return False

            self._leases.pop(icao, None)
            return True

    def owns_control(self, icao, controller_id, token):
        status = self.status(icao, controller_id, token)
        return bool(status["controlled_by_you"])


airport_control_service = AirportControlService()
