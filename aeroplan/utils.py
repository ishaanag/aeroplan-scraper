from __future__ import annotations

import asyncio
import random
from datetime import date, timedelta
from typing import Iterator

# Hierarchical: Continent → Country → [airports]
GEOGRAPHY: dict[str, dict[str, list[str]]] = {
    "North America": {
        "Canada": ["YYZ", "YVR", "YUL", "YOW", "YEG", "YYC", "YWG", "YHZ"],
        "USA": ["JFK", "LAX", "ORD", "SFO", "MIA", "BOS", "SEA", "ATL", "DFW", "DEN", "LAS", "IAD"],
        "Mexico": ["MEX", "CUN", "GDL", "MTY"],
        "Caribbean": ["MBJ", "NAS", "PUJ", "SJU", "BGI", "AUA"],
        "Central America": ["GUA", "SJO", "SAL", "MGA"],
        "Hawaii": ["HNL", "OGG", "KOA", "ITO"],
    },
    "South America": {
        "Brazil": ["GRU", "GIG"],
        "Argentina": ["EZE"],
        "Colombia": ["BOG", "MDE", "CLO", "CTG", "BAQ"],
        "Chile": ["SCL"],
        "Peru": ["LIM"],
    },
    "Europe": {
        "UK": ["LHR", "LGW", "MAN", "EDI"],
        "France": ["CDG", "ORY", "NCE", "LYS"],
        "Germany": ["FRA", "MUC", "DUS", "BER"],
        "Italy": ["FCO", "MXP", "VCE", "NAP"],
        "Spain": ["MAD", "BCN", "AGP", "PMI"],
        "Netherlands": ["AMS"],
        "Switzerland": ["ZRH", "GVA"],
        "Austria": ["VIE"],
        "Portugal": ["LIS", "OPO"],
        "Ireland": ["DUB"],
        "Denmark": ["CPH"],
        "Sweden": ["ARN"],
        "Finland": ["HEL"],
        "Greece": ["ATH"],
        "Turkey": ["IST"],
        "Poland": ["WAW"],
        "Belgium": ["BRU"],
    },
    "Asia": {
        "Japan": ["NRT", "HND", "KIX", "NGO"],
        "South Korea": ["ICN"],
        "China": ["PVG", "PEK", "CAN"],
        "Hong Kong": ["HKG"],
        "India": ["DEL", "BOM", "BLR", "MAA", "CCU"],
        "Singapore": ["SIN"],
        "Thailand": ["BKK"],
        "Malaysia": ["KUL"],
        "Indonesia": ["CGK"],
        "Philippines": ["MNL"],
        "Vietnam": ["SGN", "HAN"],
        "Taiwan": ["TPE"],
    },
    "Middle East": {
        "UAE": ["DXB", "AUH"],
        "Qatar": ["DOH"],
        "Jordan": ["AMM"],
        "Lebanon": ["BEY"],
        "Israel": ["TLV"],
    },
    "Oceania": {
        "Australia": ["SYD", "MEL", "BNE", "PER"],
        "New Zealand": ["AKL"],
    },
    "Africa": {
        "South Africa": ["CPT", "JNB"],
        "Egypt": ["CAI"],
        "Morocco": ["CMN"],
        "Kenya": ["NBO"],
        "Nigeria": ["LOS"],
    },
}

# Flat aliases for CLI use (backward-compatible with expand_destination)
REGION_ALIASES: dict[str, list[str]] = {}
for _continent, _countries in GEOGRAPHY.items():
    continent_airports: list[str] = []
    for _country, _airports in _countries.items():
        REGION_ALIASES[_country.lower().replace(" ", "_")] = _airports
        continent_airports.extend(_airports)
    REGION_ALIASES[_continent.lower().replace(" ", "_")] = continent_airports


def expand_destination(dest: str) -> list[str]:
    """Return list of IATA codes for a destination string.

    If the string is a known region alias, returns the associated airports.
    Otherwise returns the string as-is (assumed to be a valid IATA code).
    """
    normalized = dest.lower().replace(" ", "_").replace("-", "_")
    if normalized in REGION_ALIASES:
        return REGION_ALIASES[normalized]
    return [dest.upper()]


def expand_date_range(start: date, end: date | None = None) -> list[date]:
    """Return every date from start to end (inclusive)."""
    if end is None or end <= start:
        return [start]
    dates = []
    current = start
    while current <= end:
        dates.append(current)
        current += timedelta(days=1)
    return dates


def iter_search_combinations(
    origins: list[str],
    destinations: list[str],
    depart_dates: list[date],
    return_dates: list[date] | None,
) -> Iterator[tuple[str, str, date, date | None]]:
    """Yield (origin, destination, depart_date, return_date) tuples for all combinations."""
    for origin in origins:
        for destination in destinations:
            for depart in depart_dates:
                if return_dates:
                    for ret in return_dates:
                        if ret > depart:
                            yield origin, destination, depart, ret
                else:
                    yield origin, destination, depart, None


async def random_delay(min_s: float = 3.0, max_s: float = 7.0) -> None:
    """Async sleep for a random duration between min_s and max_s seconds."""
    await asyncio.sleep(random.uniform(min_s, max_s))


def short_delay_sync(min_s: float = 0.5, max_s: float = 1.5) -> float:
    """Return a random short delay value (for use with page.type delay param)."""
    return random.uniform(min_s, max_s)


def format_points(points: int) -> str:
    return f"{points:,}"


def format_duration(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    return f"{h}h {m:02d}m"
