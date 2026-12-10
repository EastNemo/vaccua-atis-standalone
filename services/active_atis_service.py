from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from threading import RLock


class ActiveAtisRevisionConflict(Exception):
    def __init__(self, current_revision):
        super().__init__("ATIS configuration revision is stale")
        self.current_revision = current_revision


@dataclass
class ActiveAtisConfiguration:
    icao: str
    code: str | None
    runway: str | None
    approach: str | None
    runway_condition: str
    info: str
    updated_at: datetime
    revision: int

    def to_dict(self):
        data = asdict(self)
        data["updated_at"] = self.updated_at.isoformat()
        return data


class ActiveAtisService:
    """In-memory shared ATIS configuration, keyed by ICAO.

    Each successful write increments a revision number. Portal clients include
    the revision they last observed, preventing an old/stale tab from silently
    overwriting a newer configuration.
    """

    def __init__(self):
        self.__configurations = {}
        self.__lock = RLock()

    @staticmethod
    def _normalize_icao(icao):
        return (icao or "").strip().upper()

    def set_configuration(self, icao, code=None, runway=None, approach=None, runway_condition="dry", info="", expected_revision=None,):
        icao = self._normalize_icao(icao)
        code = (code or "").strip().upper() or None
        runway = (runway or "").strip().upper() or None
        approach = (approach or "").strip().lower() or None
        runway_condition = (runway_condition or "dry").strip().lower()
        info = (info or "").strip()

        with self.__lock:
            current = self.__configurations.get(icao)
            current_revision = current.revision if current is not None else 0

            if expected_revision is not None and expected_revision != current_revision:
                raise ActiveAtisRevisionConflict(current_revision)

            configuration = ActiveAtisConfiguration(
                icao=icao,
                code=code,
                runway=runway,
                approach=approach,
                runway_condition=runway_condition,
                info=info,
                updated_at=datetime.now(timezone.utc),
                revision=current_revision + 1,
            )
            self.__configurations[icao] = configuration
            return configuration

    def get_configuration(self, icao):
        icao = self._normalize_icao(icao)
        with self.__lock:
            return self.__configurations.get(icao)

    def get_revision(self, icao):
        configuration = self.get_configuration(icao)
        return configuration.revision if configuration is not None else 0

    def clear_configuration(self, icao, expected_revision=None):
        icao = self._normalize_icao(icao)

        with self.__lock:
            current = self.__configurations.get(icao)
            current_revision = current.revision if current is not None else 0

            if expected_revision is not None and expected_revision != current_revision:
                raise ActiveAtisRevisionConflict(current_revision)

            return self.__configurations.pop(icao, None)


active_atis_service = ActiveAtisService()
