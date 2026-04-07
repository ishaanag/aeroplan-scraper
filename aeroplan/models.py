from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class CabinClass(str, Enum):
    ANY = "any"
    ECONOMY = "economy"
    PREMIUM = "premium"
    BUSINESS = "business"
    FIRST = "first"


class SearchParams(BaseModel):
    origins: list[str] = Field(default_factory=list)
    destinations: list[str] = Field(default_factory=list)
    depart_start: Optional[date] = None
    depart_end: Optional[date] = None
    return_start: Optional[date] = None
    return_end: Optional[date] = None
    cabin: CabinClass = CabinClass.ANY
    passengers: int = 1
    max_points: Optional[int] = None
    min_days: Optional[int] = None
    max_days: Optional[int] = None

    @property
    def is_round_trip(self) -> bool:
        return self.return_start is not None or self.return_end is not None


class FlightSegment(BaseModel):
    flight_number: str
    origin: str
    destination: str
    depart: datetime
    arrive: datetime
    aircraft: Optional[str] = None
    operating_carrier: Optional[str] = None
    duration_minutes: Optional[int] = None


class FlightItinerary(BaseModel):
    origin: str
    destination: str
    depart: datetime
    arrive: datetime
    return_depart: Optional[datetime] = None
    return_arrive: Optional[datetime] = None
    cabin: str
    fare_family: str = "STANDARD"   # STANDARD, FLEX, LATITUDE, EXECLOW, etc.
    points: int  # points cost when paying taxes in cash (points + taxes_cad)
    points_all_miles: Optional[int] = None  # points cost when paying entirely with miles ($0 cash)
    taxes_cad: float  # cash taxes in CAD (only applies to the `points` option)
    stops: int
    duration_minutes: int
    segments: list[FlightSegment] = Field(default_factory=list)
    return_segments: list[FlightSegment] = Field(default_factory=list)
    availability: Optional[int] = None  # seats available

    @property
    def trip_days(self) -> Optional[int]:
        if self.return_depart is None:
            return None
        return (self.return_depart.date() - self.depart.date()).days


class SearchResult(BaseModel):
    generated_at: datetime
    search_params: SearchParams
    result_count: int
    results: list[FlightItinerary]
