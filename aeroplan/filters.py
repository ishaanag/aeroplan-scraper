"""Post-capture filtering and sorting of flight itineraries."""
from __future__ import annotations

import logging

from aeroplan.models import CabinClass, FlightItinerary, SearchParams

logger = logging.getLogger(__name__)


def apply_filters(itineraries: list[FlightItinerary], params: SearchParams) -> list[FlightItinerary]:
    """Filter and sort itineraries according to search params.

    Filter order:
    1. Max points
    2. Cabin class
    3. Trip duration (round trips only)
    4. Passenger availability

    Sort: points ASC → taxes ASC → duration ASC
    """
    results = list(itineraries)
    before = len(results)

    if params.max_points is not None:
        results = [r for r in results if r.points <= params.max_points]
        logger.debug("After max_points filter (%d): %d → %d", params.max_points, before, len(results))

    if params.cabin != CabinClass.ANY:
        target_cabins = _cabin_names(params.cabin)
        results = [r for r in results if r.cabin.lower() in target_cabins]
        logger.debug("After cabin filter (%s): %d", params.cabin, len(results))

    if params.min_days is not None:
        results = [r for r in results if r.trip_days is None or r.trip_days >= params.min_days]
        logger.debug("After min_days filter (%d): %d", params.min_days, len(results))

    if params.max_days is not None:
        results = [r for r in results if r.trip_days is None or r.trip_days <= params.max_days]
        logger.debug("After max_days filter (%d): %d", params.max_days, len(results))

    if params.passengers > 1:
        results = [
            r for r in results
            if r.availability is None or r.availability >= params.passengers
        ]
        logger.debug("After passengers filter (%d): %d", params.passengers, len(results))

    # Sort: cheapest points first, then lowest taxes, then shortest flight
    results.sort(key=lambda r: (r.points, r.taxes_cad, r.duration_minutes))

    logger.info("Filtered: %d → %d itineraries", before, len(results))
    return results


def _cabin_names(cabin: CabinClass) -> set[str]:
    mapping = {
        CabinClass.ECONOMY: {"economy", "eco", "y", "coach"},
        CabinClass.PREMIUM: {"premium economy", "premiumeconomy", "premium_economy", "w", "premium"},
        CabinClass.BUSINESS: {"business", "business class", "j", "biz"},
        CabinClass.FIRST: {"first", "first class", "f"},
    }
    return mapping.get(cabin, set())
