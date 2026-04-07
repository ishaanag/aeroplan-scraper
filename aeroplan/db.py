"""SQLite storage for Aeroplan flight search results."""
from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from aeroplan.models import FlightItinerary, FlightSegment, SearchParams

logger = logging.getLogger(__name__)

DEFAULT_DB_PATH = Path("results.db")


def _connect(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path = DEFAULT_DB_PATH) -> None:
    """Create tables if they don't exist."""
    conn = _connect(db_path)
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS searches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            params_json TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS itineraries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            search_id INTEGER NOT NULL REFERENCES searches(id),
            origin TEXT NOT NULL,
            destination TEXT NOT NULL,
            depart TEXT NOT NULL,
            arrive TEXT NOT NULL,
            return_depart TEXT,
            return_arrive TEXT,
            cabin TEXT NOT NULL,
            fare_family TEXT NOT NULL,
            points INTEGER NOT NULL,
            points_all_miles INTEGER,
            taxes_cad REAL NOT NULL,
            stops INTEGER NOT NULL,
            duration_minutes INTEGER NOT NULL,
            availability INTEGER,
            segments_json TEXT NOT NULL,
            return_segments_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            UNIQUE(origin, destination, depart, points, cabin, fare_family)
        );

        CREATE INDEX IF NOT EXISTS idx_itin_origin ON itineraries(origin);
        CREATE INDEX IF NOT EXISTS idx_itin_dest ON itineraries(destination);
        CREATE INDEX IF NOT EXISTS idx_itin_depart ON itineraries(depart);
        CREATE INDEX IF NOT EXISTS idx_itin_points ON itineraries(points);
    """)
    conn.commit()
    conn.close()


def save_results(
    results: list[FlightItinerary],
    params: SearchParams,
    db_path: Path = DEFAULT_DB_PATH,
) -> int:
    """Save search results to the database. Returns number of new rows inserted."""
    init_db(db_path)
    conn = _connect(db_path)
    now = datetime.now(timezone.utc).isoformat()

    # Record the search
    cur = conn.execute(
        "INSERT INTO searches (created_at, params_json) VALUES (?, ?)",
        (now, params.model_dump_json()),
    )
    search_id = cur.lastrowid

    inserted = 0
    for itin in results:
        segments_json = json.dumps(
            [s.model_dump(mode="json") for s in itin.segments], default=str
        )
        return_segments_json = json.dumps(
            [s.model_dump(mode="json") for s in itin.return_segments], default=str
        )
        try:
            conn.execute(
                """INSERT OR IGNORE INTO itineraries (
                    search_id, origin, destination, depart, arrive,
                    return_depart, return_arrive, cabin, fare_family,
                    points, points_all_miles, taxes_cad, stops,
                    duration_minutes, availability, segments_json,
                    return_segments_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    search_id,
                    itin.origin,
                    itin.destination,
                    itin.depart.isoformat(),
                    itin.arrive.isoformat(),
                    itin.return_depart.isoformat() if itin.return_depart else None,
                    itin.return_arrive.isoformat() if itin.return_arrive else None,
                    itin.cabin,
                    itin.fare_family,
                    itin.points,
                    itin.points_all_miles,
                    itin.taxes_cad,
                    itin.stops,
                    itin.duration_minutes,
                    itin.availability,
                    segments_json,
                    return_segments_json,
                    now,
                ),
            )
            if conn.total_changes:
                inserted += 1
        except sqlite3.IntegrityError:
            pass  # duplicate — skip

    conn.commit()
    conn.close()
    logger.info("Saved %d new itineraries (%d duplicates skipped)", inserted, len(results) - inserted)
    return inserted


def load_all_itineraries(db_path: Path = DEFAULT_DB_PATH) -> list[dict]:
    """Load all itineraries as dicts for the viewer."""
    if not db_path.exists():
        return []
    conn = _connect(db_path)
    rows = conn.execute(
        """SELECT
            i.*, s.created_at as search_date, s.params_json
        FROM itineraries i
        JOIN searches s ON s.id = i.search_id
        ORDER BY i.points ASC"""
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def import_json_file(json_path: Path, db_path: Path = DEFAULT_DB_PATH) -> int:
    """Import a single JSON result file into the database. Returns rows inserted."""
    from aeroplan.models import SearchResult

    with open(json_path, encoding="utf-8") as f:
        raw = json.load(f)

    try:
        sr = SearchResult.model_validate(raw)
    except Exception:
        return 0  # skip malformed files

    if sr.result_count == 0:
        return 0

    return save_results(sr.results, sr.search_params, db_path)


def import_all_jsons(results_dir: Path = Path("results"), db_path: Path = DEFAULT_DB_PATH) -> int:
    """Import all JSON files from results/ into the database."""
    init_db(db_path)
    total = 0
    for path in sorted(results_dir.glob("*.json")):
        count = import_json_file(path, db_path)
        if count > 0:
            logger.info("Imported %d itineraries from %s", count, path.name)
        total += count
    return total
