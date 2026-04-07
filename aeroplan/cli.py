"""CLI entry point for the Aeroplan flight scraper."""
from __future__ import annotations

import asyncio
import logging
from datetime import date
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console

from aeroplan.models import CabinClass, SearchParams

app = typer.Typer(
    name="aeroplan",
    help="Scrape Air Canada Aeroplan award flight availability.",
    add_completion=False,
)
console = Console()


def _setup_logging(debug: bool) -> None:
    level = logging.DEBUG if debug else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    # Quiet noisy third-party loggers
    logging.getLogger("playwright").setLevel(logging.WARNING)
    logging.getLogger("asyncio").setLevel(logging.WARNING)


def _parse_csv(value: Optional[str]) -> list[str]:
    if not value:
        return []
    return [v.strip().upper() for v in value.split(",") if v.strip()]


def _parse_date(value: Optional[str], name: str) -> Optional[date]:
    if not value:
        return None
    try:
        from dateutil import parser as du
        return du.parse(value).date()
    except Exception:
        raise typer.BadParameter(f"Invalid date for {name}: {value!r}. Use YYYY-MM-DD format.")


@app.command()
def search(
    origin: Optional[str] = typer.Option(None, "--origin", "-o", help="Comma-separated origin IATA codes (e.g. YYZ,YUL)"),
    dest: Optional[str] = typer.Option(None, "--dest", "-d", help="Comma-separated destination IATA codes or region name (e.g. LHR,europe)"),
    depart_start: Optional[str] = typer.Option(None, "--depart-start", help="Earliest departure date (YYYY-MM-DD)"),
    depart_end: Optional[str] = typer.Option(None, "--depart-end", help="Latest departure date (defaults to --depart-start)"),
    return_start: Optional[str] = typer.Option(None, "--return-start", help="Earliest return date for round trips"),
    return_end: Optional[str] = typer.Option(None, "--return-end", help="Latest return date for round trips"),
    cabin: CabinClass = typer.Option(CabinClass.ANY, "--cabin", "-c", help="Cabin class filter"),
    passengers: int = typer.Option(1, "--passengers", "-p", min=1, max=9, help="Number of passengers"),
    max_points: Optional[int] = typer.Option(None, "--max-points", help="Exclude results above this points cost"),
    min_days: Optional[int] = typer.Option(None, "--min-days", help="Minimum trip length in nights (round trips)"),
    max_days: Optional[int] = typer.Option(None, "--max-days", help="Maximum trip length in nights (round trips)"),
    top: int = typer.Option(20, "--top", help="Number of results to display in terminal table"),
    output: Optional[Path] = typer.Option(None, "--output", help="Output JSON file path"),
    headless: bool = typer.Option(False, "--headless", help="Run browser in headless mode"),
    debug: bool = typer.Option(False, "--debug", help="Log all intercepted URLs and dump raw payloads"),
    batch: bool = typer.Option(False, "--batch", help="Skip confirmation prompts (for non-interactive use)"),
) -> None:
    """Search for Aeroplan award flights and display the best deals.
    
    Requires Chrome to be running with remote debugging enabled and logged into Aeroplan:
        open -na "Google Chrome" --args --remote-debugging-port=9222 --no-first-run
    """
    _setup_logging(debug)

    # Parse parameters
    depart_start_d = _parse_date(depart_start, "--depart-start")
    depart_end_d = _parse_date(depart_end, "--depart-end") or depart_start_d
    return_start_d = _parse_date(return_start, "--return-start")
    return_end_d = _parse_date(return_end, "--return-end") or return_start_d

    origins = _parse_csv(origin)
    destinations = _parse_csv(dest)

    # Warn about large date ranges
    if depart_start_d and depart_end_d:
        depart_days = (depart_end_d - depart_start_d).days + 1
        if depart_days > 30 and not batch:
            confirm = typer.confirm(
                f"Date range spans {depart_days} days — this will run {depart_days} (or more) searches. Continue?",
                default=False,
            )
            if not confirm:
                raise typer.Abort()

    params = SearchParams(
        origins=origins,
        destinations=destinations,
        depart_start=depart_start_d,
        depart_end=depart_end_d,
        return_start=return_start_d,
        return_end=return_end_d,
        cabin=cabin,
        passengers=passengers,
        max_points=max_points,
        min_days=min_days,
        max_days=max_days,
    )

    # Determine output path
    from aeroplan.output import auto_output_path
    out_path = output or auto_output_path(params)

    console.print(f"\n[bold cyan]Aeroplan Scraper[/bold cyan]")
    console.print(f"Origins: [bold]{', '.join(origins) or 'not set'}[/bold]")
    console.print(f"Destinations: [bold]{', '.join(destinations) or 'not set'}[/bold]")
    if depart_start_d:
        console.print(f"Depart: [bold]{depart_start_d}[/bold]" + (f" → {depart_end_d}" if depart_end_d != depart_start_d else ""))
    if return_start_d:
        console.print(f"Return: [bold]{return_start_d}[/bold]" + (f" → {return_end_d}" if return_end_d != return_start_d else ""))
    console.print(f"Cabin: [bold]{cabin.value}[/bold]  Passengers: [bold]{passengers}[/bold]")
    if max_points:
        console.print(f"Max points: [bold]{max_points:,}[/bold]")
    console.print()

    asyncio.run(_run_search(params, out_path, headless, debug, top))


async def _run_search(
    params: SearchParams,
    out_path: Path,
    headless: bool,
    debug: bool,
    top: int,
) -> None:
    from aeroplan.filters import apply_filters
    from aeroplan.output import print_table, save_json
    from aeroplan.searcher import run_search
    from aeroplan.session import browser_session

    async with browser_session(headless=headless) as (ctx, page):
        console.print("[dim]Using existing Chrome session (log in manually if needed).[/dim]\n")
        console.print("[cyan]Starting flight search...[/cyan]")
        raw_results = await run_search(page, params, debug=debug)

    # Filter and sort
    filtered = apply_filters(raw_results, params)

    # Output
    print_table(filtered, top=top)

    # Save to SQLite database
    from aeroplan.db import save_results as db_save
    inserted = db_save(raw_results, params)
    console.print(f"[dim]Saved {inserted} new itineraries to results.db[/dim]")

    # Also save JSON for backward compat
    saved = save_json(filtered, params, out_path)
    console.print(f"[dim]JSON backup saved to: {saved}[/dim]")


@app.command("import-db")
def import_db(
    results_dir: Path = typer.Option(Path("results"), "--dir", help="Directory containing result JSON files"),
    db_path: Path = typer.Option(Path("results.db"), "--db", help="SQLite database file"),
) -> None:
    """Import all JSON result files into the SQLite database."""
    _setup_logging(False)
    from aeroplan.db import import_all_jsons
    total = import_all_jsons(results_dir, db_path)
    console.print(f"[green]Imported {total} itineraries into {db_path}[/green]")


@app.command("view")
def view(
    port: int = typer.Option(8501, "--port", help="Port for the Streamlit server"),
) -> None:
    """Open the flight results browser GUI in your browser."""
    import subprocess
    import sys

    viewer_path = Path(__file__).parent / "viewer.py"
    db_path = Path("results.db")
    if not db_path.exists():
        console.print("[red]No results database found.[/red]")
        console.print("Run a search first to generate results.")
        raise typer.Exit(1)

    console.print(f"[cyan]Launching results viewer on port {port}...[/cyan]")
    subprocess.run([
        sys.executable, "-m", "streamlit", "run", str(viewer_path),
        "--server.port", str(port),
    ])


if __name__ == "__main__":
    app()
