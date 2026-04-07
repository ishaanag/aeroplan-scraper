"""Network response interceptor for capturing Air Canada award search API responses."""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any

from patchright.async_api import Page, Response

from aeroplan.models import FlightItinerary, FlightSegment

logger = logging.getLogger(__name__)

# Known AC award search API endpoint URL patterns (update after first --debug run).
# These are matched as substrings against the full response URL.
KNOWN_ENDPOINT_PATTERNS: list[str] = [
    "/awd/",
    "/award/",
    "/loyalty/",
    "/redeem/",
    "/points/",
    "aeroplan/search",
    "/aco/flights/",
    "flightsearch",
    "flight-search",
    "searchFlights",
    "availabilitySearch",
    "rewardSearch",
]

# Heuristic keys: if a response JSON contains any of these at any depth,
# it's likely flight data.
FLIGHT_DATA_KEYS: set[str] = {
    "itineraries",
    "itinerary",
    "fareOptions",
    "pointsCost",
    "pointsRequired",
    "boundOptions",
    "outboundFlights",
    "flights",
    "flightLegs",
    "segments",
    "availableFlights",
    "awardFlights",
    "rewardFlights",
    "cabinOptions",
}


class Interceptor:
    """Registers a response listener on a Playwright page and collects flight data."""

    def __init__(self, page: Page, debug: bool = False) -> None:
        self.page = page
        self.debug = debug
        self._captured: list[dict[str, Any]] = []
        self._all_json_urls: list[str] = []  # for --debug mode
        self._active = False

    def start(self) -> None:
        self.page.on("response", self._handle_response)
        self._active = True
        logger.debug("Interceptor started")

    def stop(self) -> None:
        self.page.remove_listener("response", self._handle_response)
        self._active = False
        logger.debug("Interceptor stopped. Captured %d payload(s)", len(self._captured))

    @property
    def captured(self) -> list[dict[str, Any]]:
        return list(self._captured)

    @property
    def debug_urls(self) -> list[str]:
        return list(self._all_json_urls)

    async def _handle_response(self, response: Response) -> None:
        content_type = response.headers.get("content-type", "")
        if "json" not in content_type:
            return

        url = response.url

        # Only look at aircanada.com or aeroplan-related domains
        if "aircanada.com" not in url and "aeroplan" not in url.lower():
            return

        # Exclude static content CDN — these are config/translation files, not flight data
        if "content.aircanada.com" in url:
            return
        if any(url.endswith(ext) for ext in (".webmanifest", ".xml", ".html", ".txt")):
            return
        # Exclude known non-flight API endpoints
        if any(skip in url for skip in ["adbedge", "privacy", "consent", "favicon", "site.webmanifest"]):
            return

        if self.debug:
            self._all_json_urls.append(url)
            logger.info("[DEBUG] JSON response from: %s", url)

        try:
            body = await response.json()
        except Exception:
            return

        # Check known patterns first for efficiency
        is_known = any(pat in url.lower() for pat in KNOWN_ENDPOINT_PATTERNS)
        # Also always capture from the Aeroplan API gateway
        is_aeroplan_api = "akamai-gw.dbaas.aircanada.com" in url

        if is_known or is_aeroplan_api or _looks_like_flight_data(body):
            logger.info("Captured from: %s", url)
            self._captured.append({"url": url, "data": body, "captured_at": datetime.now(timezone.utc).isoformat()})


def _looks_like_flight_data(obj: Any, depth: int = 0) -> bool:
    """Recursively check if a JSON object looks like award flight data."""
    if depth > 4:
        return False
    if isinstance(obj, dict):
        if obj.keys() & FLIGHT_DATA_KEYS:
            return True
        for v in obj.values():
            if _looks_like_flight_data(v, depth + 1):
                return True
    elif isinstance(obj, list) and obj:
        return _looks_like_flight_data(obj[0], depth + 1)
    return False


def parse_raw_responses(payloads: list[dict[str, Any]]) -> list[FlightItinerary]:
    """Parse all captured raw API payloads into FlightItinerary objects.

    Tries multiple known schema shapes. Unknown schemas are logged for debugging.
    Returns an empty list on total failure rather than crashing.
    """
    results: list[FlightItinerary] = []
    for payload in payloads:
        url = payload.get("url", "unknown")
        data = payload.get("data", {})
        try:
            parsed = _parse_single_payload(data)
            logger.info("Parsed %d itineraries from %s", len(parsed), url)
            results.extend(parsed)
        except Exception as e:
            logger.warning("Failed to parse payload from %s: %s", url, e)
            _dump_debug_payload(data, url)
    return results


def _parse_single_payload(data: dict[str, Any]) -> list[FlightItinerary]:
    """Attempt to parse a single API response into FlightItinerary objects.

    Air Canada's API schema is discovered empirically. This function tries
    multiple known shapes and falls back gracefully.
    """
    itineraries: list[FlightItinerary] = []

    # Shape 1: {"itineraries": [...]}
    raw_list = (
        data.get("itineraries")
        or data.get("outboundFlights")
        or data.get("availableFlights")
        or data.get("awardFlights")
        or data.get("rewardFlights")
        or data.get("flights")
        or []
    )

    # Shape 2: nested under a wrapper key
    if not raw_list and isinstance(data, dict):
        for v in data.values():
            if isinstance(v, dict):
                raw_list = (
                    v.get("itineraries")
                    or v.get("outboundFlights")
                    or v.get("availableFlights")
                    or []
                )
                if raw_list:
                    break

    if not raw_list:
        logger.debug("No recognizable flight list in payload; keys: %s", list(data.keys()) if isinstance(data, dict) else type(data))
        return []

    for item in raw_list:
        try:
            itin = _parse_itinerary(item)
            if itin:
                itineraries.append(itin)
        except Exception as e:
            logger.debug("Skipping unparseable itinerary: %s", e)

    return itineraries


def _parse_itinerary(item: dict[str, Any]) -> FlightItinerary | None:
    """Parse a single raw itinerary dict into a FlightItinerary.

    The field names below cover the most common AC API response schemas.
    If parsing fails entirely, returns None.
    """
    # Points — try multiple field names
    points = (
        _deep_get(item, "pointsCost")
        or _deep_get(item, "pointsRequired")
        or _deep_get(item, "points")
        or _deep_get(item, "totalPoints")
        or _deep_get(item, "awardCost", "points")
        or 0
    )
    if isinstance(points, dict):
        points = points.get("amount") or points.get("value") or 0

    # Taxes
    taxes = (
        _deep_get(item, "taxesFees")
        or _deep_get(item, "taxes")
        or _deep_get(item, "totalFees")
        or _deep_get(item, "surcharges")
        or 0.0
    )
    if isinstance(taxes, dict):
        taxes = taxes.get("amount") or taxes.get("value") or 0.0

    # Cabin
    cabin = (
        _deep_get(item, "cabin")
        or _deep_get(item, "cabinClass")
        or _deep_get(item, "bookingClass")
        or "economy"
    )

    # Segments
    raw_segments = (
        item.get("segments")
        or item.get("flightLegs")
        or item.get("legs")
        or []
    )
    segments = [_parse_segment(s) for s in raw_segments if s]
    segments = [s for s in segments if s is not None]

    if not segments:
        return None

    first_seg = segments[0]
    last_seg = segments[-1]

    # Duration
    duration = (
        item.get("duration")
        or item.get("totalDuration")
        or item.get("durationMinutes")
        or _sum_segment_durations(segments)
    )
    if isinstance(duration, str):
        duration = _parse_iso_duration(duration)

    # Return segments
    return_raw = (
        item.get("returnSegments")
        or item.get("returnLegs")
        or item.get("inboundSegments")
        or []
    )
    return_segments = [_parse_segment(s) for s in return_raw if s]
    return_segments = [s for s in return_segments if s is not None]

    return_depart = return_segments[0].depart if return_segments else None
    return_arrive = return_segments[-1].arrive if return_segments else None

    return FlightItinerary(
        origin=first_seg.origin,
        destination=last_seg.destination,
        depart=first_seg.depart,
        arrive=last_seg.arrive,
        return_depart=return_depart,
        return_arrive=return_arrive,
        cabin=str(cabin).lower(),
        points=int(points),
        taxes_cad=float(taxes),
        stops=max(0, len(segments) - 1),
        duration_minutes=int(duration) if duration else 0,
        segments=segments,
        return_segments=return_segments,
        availability=item.get("availability") or item.get("seatsAvailable"),
    )


def _parse_segment(seg: dict[str, Any]) -> FlightSegment | None:
    try:
        flight_num = (
            seg.get("flightNumber")
            or seg.get("flight")
            or seg.get("flightNum")
            or ""
        )
        origin = seg.get("origin") or seg.get("departureAirport") or seg.get("from") or ""
        destination = seg.get("destination") or seg.get("arrivalAirport") or seg.get("to") or ""
        depart_raw = seg.get("departureTime") or seg.get("departs") or seg.get("departure") or ""
        arrive_raw = seg.get("arrivalTime") or seg.get("arrives") or seg.get("arrival") or ""
        aircraft = seg.get("aircraft") or seg.get("aircraftType")
        carrier = seg.get("operatingCarrier") or seg.get("carrier") or seg.get("airline")

        duration_raw = seg.get("duration") or seg.get("durationMinutes") or 0
        if isinstance(duration_raw, str):
            duration_raw = _parse_iso_duration(duration_raw)

        return FlightSegment(
            flight_number=str(flight_num),
            origin=str(origin).upper(),
            destination=str(destination).upper(),
            depart=_parse_datetime(depart_raw),
            arrive=_parse_datetime(arrive_raw),
            aircraft=aircraft,
            operating_carrier=carrier,
            duration_minutes=int(duration_raw) if duration_raw else None,
        )
    except Exception as e:
        logger.debug("Failed to parse segment: %s — %s", seg, e)
        return None


def _parse_datetime(raw: Any) -> datetime:
    if isinstance(raw, datetime):
        return raw
    if isinstance(raw, (int, float)):
        return datetime.fromtimestamp(raw / 1000, tz=timezone.utc)
    if isinstance(raw, str):
        # Try common formats
        for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M"):
            try:
                return datetime.strptime(raw, fmt)
            except ValueError:
                continue
        # Fallback: use dateutil
        try:
            from dateutil import parser as du_parser
            return du_parser.parse(raw)
        except Exception:
            pass
    raise ValueError(f"Cannot parse datetime: {raw!r}")


def _parse_iso_duration(s: str) -> int:
    """Convert ISO 8601 duration string (e.g. PT2H30M) to total minutes."""
    import re
    match = re.match(r"PT?(?:(\d+)H)?(?:(\d+)M)?", s.upper())
    if match:
        hours = int(match.group(1) or 0)
        minutes = int(match.group(2) or 0)
        return hours * 60 + minutes
    # Try "2:30" format
    parts = s.split(":")
    if len(parts) == 2:
        return int(parts[0]) * 60 + int(parts[1])
    return 0


def _sum_segment_durations(segments: list[FlightSegment]) -> int:
    total = 0
    for seg in segments:
        if seg.duration_minutes:
            total += seg.duration_minutes
    if total:
        return total
    # Compute from first/last segment times
    if segments:
        delta = segments[-1].arrive - segments[0].depart
        return int(delta.total_seconds() / 60)
    return 0


def _deep_get(obj: Any, *keys: str) -> Any:
    """Navigate nested dicts by a sequence of keys, returning None if missing."""
    for key in keys:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(key)
    return obj


def _dump_debug_payload(data: Any, url: str) -> None:
    """Save an unrecognized payload to the results directory for debugging."""
    from pathlib import Path
    debug_dir = Path(__file__).parent.parent / "results"
    debug_dir.mkdir(exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_url = url.replace("/", "_").replace(":", "")[-60:]
    path = debug_dir / f"debug_{ts}_{safe_url}.json"
    try:
        with open(path, "w") as f:
            json.dump(data, f, indent=2, default=str)
        logger.info("Unknown payload dumped to %s", path)
    except Exception as e:
        logger.warning("Failed to dump debug payload: %s", e)
