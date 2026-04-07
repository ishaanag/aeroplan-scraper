"""JSON and terminal output for search results."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from rich.console import Console
from rich.table import Table
from rich import box

from aeroplan.models import FlightItinerary, SearchParams, SearchResult
from aeroplan.utils import format_duration, format_points

logger = logging.getLogger(__name__)
console = Console()


def save_json(
    results: list[FlightItinerary],
    params: SearchParams,
    output_path: Path,
) -> Path:
    """Write results to a JSON file and return the path."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    result = SearchResult(
        generated_at=datetime.now(timezone.utc),
        search_params=params,
        result_count=len(results),
        results=results,
    )

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(result.model_dump(mode="json"), f, indent=2, default=str)

    logger.info("Results saved to %s", output_path)
    return output_path


def print_table(results: list[FlightItinerary], top: int = 20) -> None:
    """Print a Rich terminal table showing the top N results."""
    if not results:
        console.print("\n[yellow]No flights found matching your criteria.[/yellow]\n")
        return

    display = results[:top]

    table = Table(
        title=f"Aeroplan Award Flights — Top {len(display)} of {len(results)} results",
        box=box.ROUNDED,
        show_header=True,
        header_style="bold cyan",
    )

    table.add_column("Route", style="dim", width=10)
    table.add_column("Depart", width=14)
    table.add_column("Return", width=14)
    table.add_column("Duration", width=9)
    table.add_column("Stops", justify="center", width=6)
    table.add_column("Cabin", width=9)
    table.add_column("Fare", width=10)
    table.add_column("Pts + Tax", justify="right", width=12)
    table.add_column("Pts (no tax)", justify="right", width=12)
    table.add_column("Tax (CAD)", justify="right", width=11)
    table.add_column("Seats", justify="center", width=6)

    cheapest_points = results[0].points if results else None

    for itin in display:
        is_cheapest = itin.points == cheapest_points
        row_style = "bold" if is_cheapest else ""

        return_str = (
            itin.return_depart.strftime("%b %d %H:%M")
            if itin.return_depart
            else "—"
        )

        pts_str = f"[green]{format_points(itin.points)}[/green]" if is_cheapest else format_points(itin.points)
        all_miles_str = format_points(itin.points_all_miles) if itin.points_all_miles else "—"
        seats_str = str(itin.availability) if itin.availability else "?"

        table.add_row(
            f"{itin.origin}→{itin.destination}",
            itin.depart.strftime("%b %d %H:%M"),
            return_str,
            format_duration(itin.duration_minutes),
            str(itin.stops),
            itin.cabin.title(),
            itin.fare_family.title(),
            pts_str,
            all_miles_str,
            f"${itin.taxes_cad:.2f}",
            seats_str,
            end_section=(itin == display[-1]),
        )

    console.print(table)

    # Summary line
    cheapest = results[0]
    all_miles_info = f"  or [green]{format_points(cheapest.points_all_miles)} pts (no tax)[/green]" if cheapest.points_all_miles else ""
    console.print(
        f"\n[bold]Cheapest:[/bold] [green]{format_points(cheapest.points)} pts[/green]"
        f" + [yellow]${cheapest.taxes_cad:.2f} CAD[/yellow]{all_miles_info}"
        f"  ({cheapest.origin} → {cheapest.destination}, "
        f"{cheapest.depart.strftime('%b %d')})"
    )
    console.print(f"[dim]{len(results)} total result(s). Showing top {len(display)}.[/dim]\n")


def auto_output_path(params: SearchParams) -> Path:
    """Generate an automatic output filename from search params."""
    from datetime import datetime

    origins = "_".join(params.origins) if params.origins else "ANY"
    dests = "_".join(params.destinations) if params.destinations else "ANY"
    if params.depart_start:
        depart = params.depart_start.strftime("%Y-%m-%d")
        if params.depart_end and params.depart_end != params.depart_start:
            depart += f"_to_{params.depart_end.strftime('%Y-%m-%d')}"
    else:
        depart = "any"
    ts = datetime.now().strftime("%H%M%S")

    filename = f"{origins}-{dests}_{depart}_{ts}.json"
    return Path("results") / filename
