"""Flight search for Air Canada Aeroplan award flights.

Direct URL approach: constructs the Aeroplan results URL and navigates to it,
then intercepts the polldapi JSON response which contains all flight data.
No form-filling required.
"""
from __future__ import annotations

import asyncio
import logging
import random
from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

from patchright.async_api import Page

from aeroplan.models import CabinClass, FlightItinerary, FlightSegment, SearchParams
from aeroplan.utils import expand_date_range, expand_destination, random_delay

logger = logging.getLogger(__name__)

RESULTS_BASE_URL = "https://www.aircanada.com/aeroplan/redeem/availability/outbound"
POLL_TIMEOUT_S = 45
MAX_RETRIES = 2

# Canadian airport prefix — used to determine domestic vs international
CANADIAN_PREFIXES = ("Y",)
CANADIAN_AIRPORTS = {
    "YYZ", "YUL", "YVR", "YYC", "YEG", "YOW", "YHZ", "YWG",
    "YXE", "YQB", "YYJ", "YXU", "YKF", "YHM", "YQT", "YAM",
}


def _build_results_url(
    origin: str,
    destination: str,
    depart_date: date,
    return_date: date | None,
    passengers: int,
) -> str:
    """Construct the Aeroplan award search results URL directly."""
    is_roundtrip = return_date is not None
    is_domestic = origin in CANADIAN_AIRPORTS and destination in CANADIAN_AIRPORTS
    market_code = "DOM" if is_domestic else "INT"

    params: dict[str, Any] = {
        "org0": origin,
        "dest0": destination,
        "departureDate0": depart_date.strftime("%Y-%m-%d"),
        "ADT": passengers,
        "YTH": 0, "CHD": 0, "INF": 0, "INS": 0,
        "lang": "en-CA",
        "tripType": "R" if is_roundtrip else "O",
        "marketCode": market_code,
    }

    if is_roundtrip and return_date:
        params["org1"] = destination
        params["dest1"] = origin
        params["departureDate1"] = return_date.strftime("%Y-%m-%d")

    return f"{RESULTS_BASE_URL}?{urlencode(params)}"


async def run_search(page: Page, params: SearchParams, debug: bool = False) -> list[FlightItinerary]:
    """Execute all search combinations and return combined, deduplicated results."""
    origins = params.origins or ["YYZ"]
    destinations: list[str] = []
    for d in (params.destinations or []):
        destinations.extend(expand_destination(d))

    depart_dates = expand_date_range(params.depart_start, params.depart_end)
    return_dates = (
        expand_date_range(params.return_start, params.return_end)
        if params.return_start else None
    )

    # Build all (origin, dest, depart, return) combinations
    combos = []
    for origin in origins:
        for dest in destinations:
            for dep in depart_dates:
                if return_dates:
                    for ret in return_dates:
                        if ret > dep:
                            combos.append((origin, dest, dep, ret))
                else:
                    combos.append((origin, dest, dep, None))

    total = len(combos)
    logger.info("Running %d search combination(s)", total)

    # Warn on large ranges
    if total > 30:
        logger.warning("Large search: %d combinations — this will take a while", total)

    all_results: list[FlightItinerary] = []
    seen: set[str] = set()

    for i, (origin, dest, dep, ret) in enumerate(combos, 1):
        logger.info("[%d/%d] %s → %s on %s (return: %s)", i, total, origin, dest, dep, ret)
        try:
            results = await _search_with_retry(page, origin, dest, dep, ret, params.passengers, debug)
        except Exception as e:
            logger.error("Failed %s→%s %s: %s", origin, dest, dep, e)
            results = []

        for itin in results:
            key = f"{itin.origin}-{itin.destination}-{itin.depart.isoformat()}-{itin.points}-{itin.cabin}-{itin.fare_family}"
            if key not in seen:
                seen.add(key)
                all_results.append(itin)

        if i < total:
            await random_delay(20.0, 30.0)

    logger.info("Total unique itineraries: %d", len(all_results))
    return all_results


async def _search_with_retry(
    page: Page,
    origin: str, dest: str,
    depart: date, ret: date | None,
    passengers: int,
    debug: bool,
) -> list[FlightItinerary]:
    for attempt in range(1, MAX_RETRIES + 2):
        try:
            return await _fetch_flights(page, origin, dest, depart, ret, passengers, debug)
        except asyncio.TimeoutError:
            if attempt <= MAX_RETRIES:
                logger.warning("Attempt %d timed out, retrying...", attempt)
                await asyncio.sleep(8)
            else:
                logger.error("All retries exhausted")
                return []
        except Exception as e:
            if attempt <= MAX_RETRIES:
                logger.warning("Attempt %d failed (%s), retrying...", attempt, e)
                await asyncio.sleep(5)
            else:
                return []
    return []


async def _fetch_flights(
    page: Page,
    origin: str, dest: str,
    depart: date, ret: date | None,
    passengers: int,
    debug: bool,
) -> list[FlightItinerary]:
    """Navigate to the results URL and capture the polldapi flight data."""
    url = _build_results_url(origin, dest, depart, ret, passengers)
    logger.debug("Results URL: %s", url)

    poll_data: list[dict] = []
    complete_no_flights_count = [0]  # mutable container so inner fn can mutate

    async def handle_response(response):
        if "polldapi" not in response.url:
            return
        try:
            body = await response.json()
        except Exception:
            return
        status = body.get("status")
        if debug:
            logger.info("[DEBUG] polldapi status=%s dapiCode=%s", status, body.get("dapiCode"))
        if status == "COMPLETE":
            data = body.get("data") or {}
            if "airBoundGroups" in data:
                poll_data.append(data)
            else:
                # First COMPLETE may be a session/token handshake with no flight data.
                # Only treat as "no flights" if we've already seen at least one
                # flight-bearing COMPLETE, or if this is the second+ bare COMPLETE.
                complete_no_flights_count[0] += 1
                if debug:
                    logger.info("[DEBUG] COMPLETE without airBoundGroups (count=%d), data keys: %s",
                                complete_no_flights_count[0], list(data.keys()))

    page.on("response", handle_response)
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=30_000)

        # Wait for a COMPLETE polldapi response with flight data.
        # The API may send an initial COMPLETE (session handshake) before the real one.
        deadline = asyncio.get_event_loop().time() + POLL_TIMEOUT_S
        while asyncio.get_event_loop().time() < deadline:
            if poll_data:
                await asyncio.sleep(1.0)  # Let any additional polls arrive
                break
            # Only give up after 2+ bare COMPLETEs with no flights (not just the first one)
            if complete_no_flights_count[0] >= 2:
                break
            await asyncio.sleep(0.5)
        else:
            raise asyncio.TimeoutError(f"No flight data received within {POLL_TIMEOUT_S}s")
    finally:
        page.remove_listener("response", handle_response)

    if not poll_data:
        logger.info("No flights available for %s → %s on %s", origin, dest, depart)
        return []

    if not poll_data:
        return []

    # Use the last complete response (most data)
    data = poll_data[-1]
    itineraries = _parse_air_bound_groups(data["airBoundGroups"], origin, dest, depart, ret)
    logger.info("Parsed %d itineraries", len(itineraries))
    return itineraries


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

def _parse_air_bound_groups(
    groups: list[dict],
    origin: str,
    dest: str,
    depart_date: date,
    return_date: date | None,
) -> list[FlightItinerary]:
    results = []
    for group in groups:
        bd = group.get("boundDetails", {})
        segments_meta = bd.get("segments", [])
        total_duration_min = bd.get("duration", 0) // 60
        stops = max(0, len(segments_meta) - 1)

        # Parse segment details from flightId strings
        segments = [_parse_segment_from_id(s["flightId"], s) for s in segments_meta]
        segments = [s for s in segments if s]

        if not segments:
            continue

        first_seg = segments[0]
        last_seg = segments[-1]

        # Each airBound = one fare family option for this itinerary
        for ab in group.get("airBounds", []):
            itin = _parse_air_bound(
                ab, first_seg, last_seg, segments,
                total_duration_min, stops, origin, dest,
                depart_date, return_date
            )
            if itin:
                results.append(itin)

    return results


def _parse_air_bound(
    ab: dict,
    first_seg: FlightSegment,
    last_seg: FlightSegment,
    segments: list[FlightSegment],
    duration_min: int,
    stops: int,
    origin: str,
    dest: str,
    depart_date: date,
    return_date: date | None,
) -> FlightItinerary | None:
    try:
        family = ab.get("fareFamilyCode", "STANDARD")

        # Cabin from availability details
        avail = ab.get("availabilityDetails", [])
        cabin_raw = avail[0].get("cabin", "eco") if avail else "eco"
        cabin = _map_cabin(cabin_raw)
        quota = avail[0].get("quota") if avail else None

        # Points and taxes from prices
        prices = ab.get("prices", {})
        mc = prices.get("milesConversion", {})
        cm = mc.get("convertedMiles", {})
        points = cm.get("base", 0)
        points_all_miles = cm.get("total", 0) or None  # all-miles, $0 cash
        taxes_cents = cm.get("totalTaxes", 0)
        taxes_cad = taxes_cents / 100.0

        if points == 0:
            return None

        return FlightItinerary(
            origin=first_seg.origin,
            destination=last_seg.destination,
            depart=first_seg.depart,
            arrive=last_seg.arrive,
            cabin=cabin,
            fare_family=family,
            points=int(points),
            points_all_miles=int(points_all_miles) if points_all_miles else None,
            taxes_cad=taxes_cad,
            stops=stops,
            duration_minutes=duration_min,
            segments=segments,
            availability=quota,
        )
    except Exception as e:
        logger.debug("Failed to parse airBound: %s", e)
        return None


def _parse_segment_from_id(flight_id: str, meta: dict) -> FlightSegment | None:
    """Parse a FlightSegment from a flightId string.

    Format: SEG-{FLIGHT_NUM}-{ORG}{DEST}-{YYYY}-{MM}-{DD}-{HHMM}
    Example: SEG-AC464-YYZYOW-2026-08-01-1805
    """
    try:
        parts = flight_id.split("-")
        # parts: ['SEG', 'AC464', 'YYZYOW', '2026', '08', '01', '1805']
        flight_num = parts[1]
        origin_dest = parts[2]
        seg_origin = origin_dest[:3]
        seg_dest = origin_dest[3:]
        date_str = f"{parts[3]}-{parts[4]}-{parts[5]}"
        time_str = parts[6]  # HHMM
        hour, minute = int(time_str[:2]), int(time_str[2:])

        depart_dt = datetime(
            int(parts[3]), int(parts[4]), int(parts[5]),
            hour, minute, tzinfo=timezone.utc
        )

        # Estimate arrival using connection time or leave it as depart (unknown)
        connection_s = meta.get("connectionTime", 0)
        arrival_days_diff = meta.get("arrivalDaysDifference", 0)

        # arrive = depart + segment duration (we approximate from connection if available)
        # For the last segment we can't easily know — use depart + 0 as placeholder
        arrive_dt = depart_dt  # placeholder; overridden below when possible

        # Carrier from flight number prefix
        carrier = "".join(c for c in flight_num if c.isalpha())

        return FlightSegment(
            flight_number=flight_num,
            origin=seg_origin,
            destination=seg_dest,
            depart=depart_dt,
            arrive=arrive_dt,
            operating_carrier=carrier,
        )
    except Exception as e:
        logger.debug("Failed to parse flightId %s: %s", flight_id, e)
        return None


def _map_cabin(raw: str) -> str:
    return {
        "eco": "economy",
        "ecoPremium": "premium",
        "business": "business",
        "first": "first",
    }.get(raw, raw.lower())
