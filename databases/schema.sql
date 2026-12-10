PRAGMA foreign_keys = ON;

CREATE TABLE airports (
        icao TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        latitude REAL NOT NULL,
        longitude REAL NOT NULL,
        municipality TEXT NOT NULL,
        has_atis INTEGER NOT NULL CHECK (has_atis IN (0, 1))
    ) STRICT;

CREATE TABLE runways (
        airport_icao TEXT NOT NULL,
        le_ident TEXT NOT NULL,
        he_ident TEXT NOT NULL,
        le_heading INTEGER NOT NULL CHECK (le_heading BETWEEN 0 AND 360),
        le_has_ils INTEGER NOT NULL CHECK (le_has_ils IN (0, 1)),
        he_has_ils INTEGER NOT NULL CHECK (he_has_ils IN (0, 1)), le_has_vor INTEGER NOT NULL DEFAULT 0, he_has_vor INTEGER NOT NULL DEFAULT 0, le_has_ndb INTEGER NOT NULL DEFAULT 0, he_has_ndb INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (airport_icao, le_ident, he_ident),
        FOREIGN KEY (airport_icao)
            REFERENCES airports(icao)
            ON UPDATE CASCADE
            ON DELETE CASCADE
    ) STRICT;
