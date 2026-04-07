"""Aeroplan flight rewards chart data and deal scoring.

Compares actual Pts (no tax) against the 'starting at' floor from the
official 2026-02 rewards chart to identify good deals.
"""
from __future__ import annotations

import math
from typing import Optional

# Maps GEOGRAPHY continent keys → Aeroplan zone
CONTINENT_TO_ZONE: dict[str, str] = {
    "North America": "north_america",
    "South America": "south_america",
    "Europe": "atlantic",
    "Middle East": "atlantic",
    "Africa": "atlantic",
    "Asia": "pacific",
    "Oceania": "pacific",
}

# Airport (lat, lon) for great-circle distance calculation
AIRPORT_COORDS: dict[str, tuple[float, float]] = {
    # North America — Canada
    "YYZ": (43.677, -79.630), "YVR": (49.194, -123.184), "YUL": (45.457, -73.745),
    "YOW": (45.322, -75.669), "YEG": (53.309, -113.579), "YYC": (51.128, -114.020),
    "YWG": (49.910, -97.239), "YHZ": (44.880, -63.509),
    # North America — USA
    "JFK": (40.639, -73.778), "LAX": (33.943, -118.410), "ORD": (41.979, -87.905),
    "SFO": (37.619, -122.375), "MIA": (25.796, -80.288), "BOS": (42.365, -71.007),
    "SEA": (47.450, -122.309), "ATL": (33.641, -84.427), "DFW": (32.896, -97.037),
    "DEN": (39.856, -104.673), "LAS": (36.084, -115.152), "IAD": (38.944, -77.456),
    # North America — Mexico
    "MEX": (19.436, -99.072), "CUN": (21.037, -86.878), "GDL": (20.522, -103.311),
    "MTY": (25.775, -100.107),
    # North America — Caribbean
    "MBJ": (18.504, -77.913), "NAS": (25.039, -77.467), "PUJ": (18.567, -68.363),
    "SJU": (18.439, -66.004), "BGI": (13.075, -59.493), "AUA": (12.502, -70.015),
    # North America — Central America
    "GUA": (14.583, -90.528), "SJO": (9.994, -84.209), "SAL": (13.441, -89.056),
    "MGA": (12.141, -86.169),
    # North America — Hawaii
    "HNL": (21.320, -157.922), "OGG": (20.900, -156.430), "KOA": (19.739, -156.045),
    "ITO": (19.721, -155.048),
    # South America
    "GRU": (-23.432, -46.469), "GIG": (-22.809, -43.251), "EZE": (-34.822, -58.536),
    "BOG": (4.702, -74.147), "MDE": (6.165, -75.423), "CLO": (3.543, -76.382),
    "CTG": (10.443, -75.513), "BAQ": (10.889, -74.782),
    "SCL": (-33.393, -70.786), "LIM": (-12.022, -77.114),
    # Europe — UK
    "LHR": (51.470, -0.454), "LGW": (51.148, -0.190), "MAN": (53.354, -2.275),
    "EDI": (55.951, -3.373),
    # Europe — France
    "CDG": (49.013, 2.550), "ORY": (48.725, 2.359), "NCE": (43.665, 7.215),
    "LYS": (45.721, 5.081),
    # Europe — Germany
    "FRA": (50.033, 8.570), "MUC": (48.354, 11.786), "DUS": (51.289, 6.767),
    "BER": (52.366, 13.503),
    # Europe — Italy
    "FCO": (41.800, 12.239), "MXP": (45.630, 8.723), "VCE": (45.505, 12.352),
    "NAP": (40.886, 14.291),
    # Europe — Spain
    "MAD": (40.472, -3.561), "BCN": (41.297, 2.078), "AGP": (36.675, -4.499),
    "PMI": (39.551, 2.739),
    # Europe — Other
    "AMS": (52.309, 4.764), "ZRH": (47.458, 8.548), "GVA": (46.238, 6.109),
    "VIE": (48.110, 16.570), "LIS": (38.774, -9.134), "OPO": (41.237, -8.670),
    "DUB": (53.421, -6.270), "CPH": (55.618, 12.650), "ARN": (59.652, 17.919),
    "HEL": (60.317, 24.963), "ATH": (37.937, 23.945), "IST": (41.275, 28.752),
    "WAW": (52.166, 20.967), "BRU": (50.901, 4.484),
    # Middle East
    "DXB": (25.253, 55.365), "AUH": (24.433, 54.651), "DOH": (25.273, 51.608),
    "AMM": (31.723, 35.993), "BEY": (33.821, 35.491), "TLV": (32.011, 34.888),
    # Asia — Japan
    "NRT": (35.765, 140.386), "HND": (35.550, 139.780), "KIX": (34.427, 135.244),
    "NGO": (34.858, 136.805),
    # Asia — Korea / China
    "ICN": (37.448, 126.451), "PVG": (31.143, 121.805), "PEK": (40.072, 116.588),
    "CAN": (23.393, 113.299), "HKG": (22.309, 113.915),
    # Asia — India
    "DEL": (28.556, 77.100), "BOM": (19.089, 72.868), "BLR": (13.199, 77.706),
    "MAA": (12.994, 80.179), "CCU": (22.655, 88.447),
    # Asia — Southeast
    "SIN": (1.359, 103.989), "BKK": (13.691, 100.750), "KUL": (2.745, 101.710),
    "CGK": (-6.126, 106.654), "MNL": (14.511, 121.020),
    "SGN": (10.819, 106.652), "HAN": (21.221, 105.807), "TPE": (25.077, 121.233),
    # Africa
    "CPT": (-33.969, 18.602), "JNB": (-26.133, 28.241), "CAI": (30.121, 31.406),
    "CMN": (33.368, -7.590), "NBO": (-1.319, 36.925), "LOS": (6.577, 3.321),
    # Oceania
    "SYD": (-33.946, 151.177), "MEL": (-37.673, 144.843), "BNE": (-27.384, 153.118),
    "PER": (-31.940, 115.967), "AKL": (-37.008, 174.792),
}

# Rewards chart: keyed by sorted zone-pair tuple.
# Each cabin maps to list of (max_distance_miles, starting_at_ac_pts, starting_at_other_pts).
# None for starting_at_other means same as AC or not published.
# Source: Air Canada Flight Reward Chart 2026-02.
_INF = float("inf")

REWARDS_CHART: dict[tuple[str, str], dict[str, list[tuple[float, int, int]]]] = {
    # Within North America (page 3)
    ("north_america", "north_america"): {
        "economy":         [(500, 6_000, 6_000), (1500, 10_000, 10_000), (2750, 12_500, 12_500), (_INF, 17_500, 22_500)],
        "premium_economy": [(500, 10_000, 10_000), (1500, 15_000, 15_000), (2750, 20_000, 20_000), (_INF, 30_000, 30_000)],
        "business":        [(500, 15_000, 15_000), (1500, 20_000, 20_000), (2750, 25_000, 25_000), (_INF, 35_000, 35_000)],
        "first":           [(_INF, _INF, _INF)],  # Not offered within NA
    },
    # North America ↔ Atlantic (page 4)
    ("atlantic", "north_america"): {
        "economy":         [(4000, 35_000, 35_000), (6000, 40_000, 40_000), (8000, 55_000, 55_000), (_INF, 70_000, 70_000)],
        "premium_economy": [(4000, 50_000, 60_000), (6000, 60_000, 70_000), (8000, 70_000, 90_000), (_INF, 85_000, 110_000)],
        "business":        [(4000, 60_000, 90_000), (6000, 70_000, 100_000), (8000, 85_000, 130_000), (_INF, 100_000, 140_000)],
        "first":           [(4000, 90_000, 90_000), (6000, 100_000, 100_000), (8000, 120_000, 130_000), (_INF, 130_000, 140_000)],
    },
    # North America ↔ Pacific (page 5)
    ("north_america", "pacific"): {
        "economy":         [(5000, 35_000, 35_000), (7500, 45_000, 50_000), (11000, 50_000, 60_000), (_INF, 65_000, 75_000)],
        "premium_economy": [(5000, 45_000, 55_000), (7500, 60_000, 75_000), (11000, 70_000, 87_500), (_INF, 80_000, 115_000)],
        "business":        [(5000, 55_000, 90_000), (7500, 75_000, 110_000), (11000, 85_000, 130_000), (_INF, 105_000, 150_000)],
        "first":           [(5000, 90_000, 90_000), (7500, 110_000, 110_000), (11000, 130_000, 130_000), (_INF, 150_000, 150_000)],
    },
    # North America ↔ South America (page 6)
    ("north_america", "south_america"): {
        "economy":         [(2500, 20_000, 20_000), (4500, 30_000, 30_000), (_INF, 40_000, 40_000)],
        "premium_economy": [(2500, 35_000, 40_000), (4500, 45_000, 50_000), (_INF, 55_000, 60_000)],
        "business":        [(2500, 40_000, 60_000), (4500, 50_000, 80_000), (_INF, 60_000, 100_000)],
        "first":           [(2500, 60_000, 60_000), (4500, 80_000, 80_000), (_INF, 100_000, 100_000)],
    },
    # Within Atlantic (page 7)
    ("atlantic", "atlantic"): {
        "economy":         [(1000, 7_500, 7_500), (2000, 12_500, 12_500), (4000, 25_000, 25_000), (6000, 35_500, 35_500), (_INF, 50_000, 50_000)],
        "premium_economy": [(_INF, _INF, _INF)],  # Not listed
        "business":        [(1000, 15_000, 15_000), (2000, 25_000, 25_000), (4000, 45_000, 45_000), (6000, 60_000, 60_000), (_INF, 80_000, 80_000)],
        "first":           [(1000, 25_000, 25_000), (2000, 40_000, 40_000), (4000, 65_000, 65_000), (6000, 90_000, 90_000), (_INF, 130_000, 130_000)],
    },
    # Within Pacific (page 8)
    ("pacific", "pacific"): {
        "economy":         [(1000, 8_000, 8_000), (2000, 12_500, 12_500), (5000, 25_000, 25_000), (7000, 37_500, 37_500), (_INF, 55_000, 55_000)],
        "premium_economy": [(_INF, _INF, _INF)],  # Not listed
        "business":        [(1000, 20_000, 20_000), (2000, 30_000, 30_000), (5000, 45_000, 45_000), (7000, 60_000, 60_000), (_INF, 90_000, 90_000)],
        "first":           [(1000, 25_000, 25_000), (2000, 50_000, 50_000), (5000, 60_000, 60_000), (7000, 80_000, 80_000), (_INF, 130_000, 130_000)],
    },
    # Atlantic ↔ Pacific (page 9)
    ("atlantic", "pacific"): {
        "economy":         [(2500, 25_000, 25_000), (5000, 30_000, 40_000), (7000, 40_000, 50_000), (_INF, 40_000, 65_000)],
        "premium_economy": [(_INF, _INF, _INF)],  # Not listed
        "business":        [(2500, 40_000, 40_000), (5000, 50_000, 60_000), (7000, 60_000, 80_000), (_INF, 60_000, 110_000)],
        "first":           [(2500, 50_000, 50_000), (5000, 80_000, 80_000), (7000, 100_000, 100_000), (_INF, 100_000, 140_000)],
    },
    # Within South America (page 10)
    ("south_america", "south_america"): {
        "economy":         [(1600, 10_000, 10_000), (_INF, 20_000, 20_000)],
        "premium_economy": [(_INF, _INF, _INF)],
        "business":        [(1600, 20_000, 20_000), (_INF, 35_000, 35_000)],
        "first":           [(1600, 30_000, 30_000), (_INF, 50_000, 50_000)],
    },
    # Atlantic ↔ South America (page 11)
    ("atlantic", "south_america"): {
        "economy":         [(7000, 45_000, 45_000), (_INF, 60_000, 60_000)],
        "premium_economy": [(_INF, _INF, _INF)],
        "business":        [(7000, 80_000, 80_000), (_INF, 100_000, 100_000)],
        "first":           [(7000, 100_000, 100_000), (_INF, 130_000, 130_000)],
    },
    # Pacific ↔ South America (page 12)
    ("pacific", "south_america"): {
        "economy":         [(11000, 60_000, 60_000), (_INF, 80_000, 80_000)],
        "premium_economy": [(_INF, _INF, _INF)],
        "business":        [(11000, 90_000, 90_000), (_INF, 140_000, 140_000)],
        "first":           [(11000, 130_000, 130_000), (_INF, 200_000, 200_000)],
    },
}

# Normalize DB cabin values → chart keys
_CABIN_MAP: dict[str, str] = {
    "economy": "economy",
    "premium": "premium_economy",
    "premium economy": "premium_economy",
    "business": "business",
    "first": "first",
}


def _haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return great-circle distance in statute miles between two lat/lon points."""
    R = 3_958.8  # Earth radius in miles
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _airport_zone(iata: str) -> Optional[str]:
    """Return the Aeroplan zone for an IATA code, or None if unknown."""
    from aeroplan.utils import GEOGRAPHY
    for continent, countries in GEOGRAPHY.items():
        for airports in countries.values():
            if iata in airports:
                return CONTINENT_TO_ZONE.get(continent)
    return None


def _chart_key(zone1: str, zone2: str) -> tuple[str, str]:
    """Return canonical (sorted) key for REWARDS_CHART lookup."""
    return tuple(sorted([zone1, zone2]))  # type: ignore[return-value]


def get_chart_floor(
    origin: str,
    destination: str,
    cabin_raw: str,
) -> Optional[int]:
    """Return the 'starting at' floor points for a given route and cabin.

    Uses actual great-circle distance and zone lookup. Returns None if
    the route or cabin isn't in our chart data.
    """
    zone_o = _airport_zone(origin)
    zone_d = _airport_zone(destination)
    if zone_o is None or zone_d is None:
        return None

    cabin = _CABIN_MAP.get(cabin_raw.lower())
    if cabin is None:
        return None

    key = _chart_key(zone_o, zone_d)
    tiers = REWARDS_CHART.get(key, {}).get(cabin)
    if not tiers:
        return None

    # Calculate distance if coordinates are available
    coords_o = AIRPORT_COORDS.get(origin)
    coords_d = AIRPORT_COORDS.get(destination)
    if coords_o and coords_d:
        dist = _haversine_miles(coords_o[0], coords_o[1], coords_d[0], coords_d[1])
    else:
        # Fall back to the lowest distance bracket (most optimistic / smallest floor)
        dist = 0.0

    # Find the applicable distance bracket (use AC/select partner starting-at)
    for max_dist, starting_at_ac, _starting_at_other in tiers:
        if dist <= max_dist:
            if starting_at_ac == _INF:
                return None
            return starting_at_ac

    return None


def deal_label(pts_no_tax: Optional[float], floor: Optional[int]) -> str:
    """Return a human-readable deal label given actual points and chart floor.

    Categories:
      Floor     — at or below the 'starting at' price
      Great     — 1–20% above the floor
      Good      — 21–50% above the floor
      (blank)   — more than 50% above the floor or no comparison available
    """
    if pts_no_tax is None or floor is None or floor <= 0:
        return ""
    ratio = pts_no_tax / floor
    if ratio <= 1.0:
        return "Floor price"
    if ratio <= 1.20:
        return "Great deal"
    if ratio <= 1.50:
        return "Good deal"
    return ""
