from dataclasses import dataclass
from datetime import datetime


@dataclass
class PreviousRequest:
    time: datetime
    atis: str


@dataclass
class Airport:
    icao: str
    name: str
    latitude: float
    longitude: float
    municipality: str
    has_atis: bool


@dataclass
class Runway:
    airport_icao: str
    le_ident: str
    he_ident: str
    le_heading: int
    le_has_ils: bool
    he_has_ils: bool
    le_has_vor: bool
    he_has_vor: bool
    le_has_ndb: bool
    he_has_ndb: bool


@dataclass(frozen=True)
class WeatherSnapshot:
    icao: str
    metar: str
    generated_at: datetime
    source_observation_time: str | None = None
