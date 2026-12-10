import os
import sqlite3
from pathlib import Path

from domain.models import Airport, Runway


database_path = Path(os.getenv("ATIS_DATABASE_PATH") or Path(__file__).resolve().parent / "databases" / "atis.sqlite").expanduser().resolve()


def get_readonly_connection():
    """Open the application database in SQLite read-only/query-only mode.

    The current application only reads airport/runway data. Keeping this
    connection read-only prevents an accidental write statement from changing
    the database even if one is introduced later.
    """
    database_uri = f"{database_path.as_uri()}?mode=ro"
    conn = sqlite3.connect(database_uri, uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# Backwards-compatible name used by the existing project.
def get_connection():
    return get_readonly_connection()


def get_airport(icao):
    with get_readonly_connection() as connection:
        row = connection.execute(
            """
            SELECT
                icao,
                name,
                latitude,
                longitude,
                municipality,
                has_atis
            FROM airports
            WHERE icao = ?
            """,
            ((icao or "").upper(),)
        ).fetchone()

    if row is None:
        return None

    return Airport(
        icao=row["icao"],
        name=row["name"],
        latitude=row["latitude"],
        longitude=row["longitude"],
        municipality=row["municipality"],
        has_atis=bool(row["has_atis"])
    )


def get_airports():
    """Return all configured airports, ATIS airports first for cache warm-up."""
    with get_readonly_connection() as connection:
        rows = connection.execute(
            """
            SELECT
                icao,
                name,
                latitude,
                longitude,
                municipality,
                has_atis
            FROM airports
            ORDER BY has_atis DESC, icao ASC
            """
        ).fetchall()

    return [
        Airport(
            icao=row["icao"],
            name=row["name"],
            latitude=row["latitude"],
            longitude=row["longitude"],
            municipality=row["municipality"],
            has_atis=bool(row["has_atis"])
        )
        for row in rows
    ]


def get_runways(icao):
    with get_readonly_connection() as connection:
        rows = connection.execute(
            """
            SELECT
                airport_icao,
                le_ident,
                he_ident,
                le_heading,
                le_has_ils,
                he_has_ils,
                le_has_vor,
                he_has_vor,
                le_has_ndb,
                he_has_ndb
            FROM runways
            WHERE airport_icao = ?
            """,
            ((icao or "").upper(),)
        ).fetchall()

    return [
        Runway(
            airport_icao=row["airport_icao"],
            le_ident=row["le_ident"],
            he_ident=row["he_ident"],
            le_heading=row["le_heading"],
            le_has_ils=bool(row["le_has_ils"]),
            he_has_ils=bool(row["he_has_ils"]),
            le_has_vor=bool(row["le_has_vor"]),
            he_has_vor=bool(row["he_has_vor"]),
            le_has_ndb=bool(row["le_has_ndb"]),
            he_has_ndb=bool(row["he_has_ndb"]),
        )
        for row in rows
    ]


# airports
# ├── icao
# ├── name
# ├── latitude
# ├── longitude
# ├── municipality
# └── has_atis

# runways
# ├── airport_icao
# ├── le_ident
# ├── he_ident
# ├── le_heading
# ├── le_has_ils
# └── he_has_ils
