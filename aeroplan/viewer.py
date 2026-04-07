"""Streamlit GUI for browsing Aeroplan flight search results."""
from __future__ import annotations

import json

import pandas as pd
import streamlit as st
from streamlit_tree_select import tree_select

from aeroplan.db import DEFAULT_DB_PATH, load_all_itineraries
from aeroplan.rewards_chart import deal_label, get_chart_floor
from aeroplan.utils import GEOGRAPHY, format_duration


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------


@st.cache_data(show_spinner="Loading flights…")
def load_results(_version: int = 2) -> pd.DataFrame:
    """Load all itineraries from SQLite and return a DataFrame."""
    raw_rows = load_all_itineraries(DEFAULT_DB_PATH)

    if not raw_rows:
        return pd.DataFrame()

    rows = []
    for r in raw_rows:
        segments = json.loads(r["segments_json"]) if r["segments_json"] else []
        seg_summary = " | ".join(
            f"{s.get('flight_number', '?')} {s.get('origin', '?')}\u2192{s.get('destination', '?')}"
            for s in segments
        )
        pts_no_tax = r.get("points_all_miles")
        floor = get_chart_floor(r["origin"], r["destination"], r["cabin"] or "")
        rows.append({
            "Route": f"{r['origin']} \u2192 {r['destination']}",
            "Origin": r["origin"],
            "Destination": r["destination"],
            "Departure": r["depart"],
            "Arrival": r["arrive"],
            "Return": r.get("return_depart"),
            "Cabin": (r["cabin"] or "").title(),
            "Fare": r["fare_family"],
            "Pts + Tax": r["points"],
            "Tax (CAD)": round(r["taxes_cad"], 2),
            "Pts (no tax)": pts_no_tax,
            "Chart Floor": floor,
            "Deal": deal_label(pts_no_tax, floor),
            "Stops": r["stops"],
            "Duration": r["duration_minutes"],
            "Duration_Fmt": format_duration(r["duration_minutes"]),
            "Seats": r.get("availability"),
            "Segments": seg_summary,
        })

    df = pd.DataFrame(rows)
    df["Departure"] = pd.to_datetime(df["Departure"], utc=True)
    df["Arrival"] = pd.to_datetime(df["Arrival"], utc=True)
    df["Return"] = pd.to_datetime(df["Return"], utc=True, errors="coerce")
    return df


# ---------------------------------------------------------------------------
# Page setup
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="Aeroplan Flight Catalog",
    layout="wide",
    page_icon="\u2708\ufe0f",
)

st.title("\u2708\ufe0f Aeroplan Flight Catalog")

df = load_results()

if df.empty:
    st.warning("No flights in database. Run a search first:\n\n```\naeroplan search --origin YYZ --dest LHR --depart-start 2026-08-01\n```")
    st.stop()

# ---------------------------------------------------------------------------
# Sidebar filters
# ---------------------------------------------------------------------------

st.sidebar.header("Filters")

# ---------------------------------------------------------------------------
# Origin / Destination — grouped tree dropdown
# ---------------------------------------------------------------------------

# Collect all airports in GEOGRAPHY for uncategorized detection
_all_geo_airports: set[str] = set()
for _countries in GEOGRAPHY.values():
    for _codes in _countries.values():
        _all_geo_airports.update(_codes)


def _build_tree_nodes(airports_in_data: set[str]) -> list[dict]:
    """Build tree nodes for streamlit-tree-select, filtered to airports in data."""
    nodes = []
    for continent, countries in GEOGRAPHY.items():
        country_nodes = []
        for country, codes in countries.items():
            airport_nodes = [
                {"label": apt, "value": apt}
                for apt in codes if apt in airports_in_data
            ]
            if airport_nodes:
                country_nodes.append({
                    "label": country,
                    "value": f"_country_{continent}_{country}",
                    "children": airport_nodes,
                })
        if country_nodes:
            nodes.append({
                "label": continent,
                "value": f"_continent_{continent}",
                "children": country_nodes,
            })

    # Uncategorized airports
    uncategorized = sorted(airports_in_data - _all_geo_airports)
    if uncategorized:
        nodes.append({
            "label": "Other",
            "value": "_continent_other",
            "children": [{"label": apt, "value": apt} for apt in uncategorized],
        })
    return nodes


def _extract_airports(checked: list[str]) -> set[str]:
    """Extract only airport codes from checked values (skip internal group keys)."""
    return {v for v in checked if not v.startswith("_")}


all_origins = set(df["Origin"].unique())
all_dests = set(df["Destination"].unique())

origin_nodes = _build_tree_nodes(all_origins)
dest_nodes = _build_tree_nodes(all_dests)

with st.sidebar:
    st.markdown("**Origin**")
    origin_result = tree_select(
        origin_nodes,
        check_model="all",
        checked=sorted(all_origins),
        expanded=[],
        key="origin_tree",
    )
    selected_origins = _extract_airports(origin_result.get("checked", [])) or all_origins

    st.markdown("**Destination**")
    dest_result = tree_select(
        dest_nodes,
        check_model="all",
        checked=sorted(all_dests),
        expanded=[],
        key="dest_tree",
    )
    selected_dests = _extract_airports(dest_result.get("checked", [])) or all_dests

# Departure date range
dep_min = df["Departure"].min().date()
dep_max = df["Departure"].max().date()
if dep_min < dep_max:
    dep_range = st.sidebar.date_input(
        "Departure date range",
        value=(dep_min, dep_max),
        min_value=dep_min,
        max_value=dep_max,
        help="Filter by departure date",
    )
else:
    dep_range = (dep_min, dep_max)

# Points range
pts_min, pts_max = int(df["Pts + Tax"].min()), int(df["Pts + Tax"].max())
if pts_min < pts_max:
    points_range = st.sidebar.slider(
        "Points range",
        min_value=pts_min,
        max_value=pts_max,
        value=(pts_min, pts_max),
        step=1000,
        format="%,d",
    )
else:
    points_range = (pts_min, pts_max)

# Taxes range
tax_min, tax_max = float(df["Tax (CAD)"].min()), float(df["Tax (CAD)"].max())
if tax_min < tax_max:
    tax_range = st.sidebar.slider(
        "Tax (CAD)",
        min_value=tax_min,
        max_value=tax_max,
        value=(tax_min, tax_max),
        step=5.0,
        format="$%.0f",
    )
else:
    tax_range = (tax_min, tax_max)

# Stops
max_stops_opt = st.sidebar.selectbox(
    "Max stops",
    options=["Any", 0, 1, 2, 3],
    index=0,
)

# Cabin
all_cabins = sorted(df["Cabin"].unique())
selected_cabins = st.sidebar.multiselect(
    "Cabin class",
    options=all_cabins,
    default=all_cabins,
)

# Fare family
all_fares = sorted(df["Fare"].unique())
selected_fares = st.sidebar.multiselect(
    "Fare family",
    options=all_fares,
    default=all_fares,
)

# Duration range (hours)
dur_min_h = df["Duration"].min() / 60
dur_max_h = df["Duration"].max() / 60
if dur_min_h < dur_max_h:
    dur_range_h = st.sidebar.slider(
        "Duration (hours)",
        min_value=float(int(dur_min_h)),
        max_value=float(int(dur_max_h) + 1),
        value=(float(int(dur_min_h)), float(int(dur_max_h) + 1)),
        step=0.5,
    )
else:
    dur_range_h = (dur_min_h, dur_max_h + 1)

# Min seats
min_seats = st.sidebar.number_input(
    "Min available seats",
    min_value=0,
    max_value=9,
    value=0,
    step=1,
)

# Sort
st.sidebar.markdown("---")
st.sidebar.header("Sort")
sort_col = st.sidebar.selectbox(
    "Sort by",
    options=["Pts + Tax", "Tax (CAD)", "Duration", "Departure", "Stops"],
    index=0,
)
sort_asc = st.sidebar.radio("Order", ["Ascending", "Descending"], index=0) == "Ascending"


# ---------------------------------------------------------------------------
# Apply filters
# ---------------------------------------------------------------------------

mask = (
    df["Origin"].isin(selected_origins)
    & df["Destination"].isin(selected_dests)
    & (df["Departure"].dt.date >= dep_range[0])
    & (df["Departure"].dt.date <= dep_range[1] if len(dep_range) == 2 else True)
    & df["Pts + Tax"].between(points_range[0], points_range[1])
    & df["Tax (CAD)"].between(tax_range[0], tax_range[1])
    & df["Cabin"].isin(selected_cabins)
    & df["Fare"].isin(selected_fares)
    & (df["Duration"] >= dur_range_h[0] * 60)
    & (df["Duration"] <= dur_range_h[1] * 60)
)

if max_stops_opt != "Any":
    mask = mask & (df["Stops"] <= int(max_stops_opt))

if min_seats > 0:
    mask = mask & ((df["Seats"].isna()) | (df["Seats"] >= min_seats))

filtered = df[mask].sort_values(sort_col, ascending=sort_asc).reset_index(drop=True)


# ---------------------------------------------------------------------------
# Summary metrics
# ---------------------------------------------------------------------------

st.markdown(f"**{len(filtered)}** of {len(df)} flights shown")

if not filtered.empty:
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Cheapest (pts + tax)", f"{filtered['Pts + Tax'].min():,} pts")
    m2.metric("Lowest Tax", f"${filtered['Tax (CAD)'].min():.2f}")
    m3.metric("Shortest", format_duration(int(filtered["Duration"].min())))
    m4.metric("Fewest Stops", int(filtered["Stops"].min()))


# ---------------------------------------------------------------------------
# Results table
# ---------------------------------------------------------------------------

if filtered.empty:
    st.info("No flights match your filters. Try widening the ranges.")
    st.stop()

display_cols = [
    "Route", "Departure", "Cabin", "Fare", "Pts + Tax",
    "Tax (CAD)", "Pts (no tax)", "Stops", "Duration_Fmt", "Seats", "Deal", "Chart Floor", "Segments",
]

# Row highlight colours keyed on Deal value
_DEAL_COLORS: dict[str, str] = {
    "Floor price": "#1a6b2e",   # dark green
    "Great deal":  "#2e7d32",   # medium green
    "Good deal":   "#5d4037",   # warm brown
}
_DEAL_TEXT: dict[str, str] = {
    "Floor price": "#d4edda",
    "Great deal":  "#c8e6c9",
    "Good deal":   "#fff9c4",
}


def _highlight_deals(row: "pd.Series") -> list[str]:
    deal = row.get("Deal", "")
    bg = _DEAL_COLORS.get(deal, "")
    fg = _DEAL_TEXT.get(deal, "")
    if bg:
        return [f"background-color: {bg}; color: {fg}"] * len(row)
    return [""] * len(row)


display_df = filtered[display_cols].rename(columns={"Duration_Fmt": "Duration"})
styled = display_df.style.apply(_highlight_deals, axis=1)

st.dataframe(
    styled,
    width="stretch",
    height=600,
    column_config={
        "Deal": st.column_config.TextColumn(
            help="Compared against the official Aeroplan rewards chart 'starting at' floor for this route/cabin",
        ),
        "Pts + Tax": st.column_config.NumberColumn(
            help="Points cost when paying taxes in cash",
            format="%,d",
        ),
        "Tax (CAD)": st.column_config.NumberColumn(
            help="Cash taxes (only applies to Pts + Tax option)",
            format="$%.2f",
        ),
        "Pts (no tax)": st.column_config.NumberColumn(
            help="Points cost when paying entirely with miles ($0 cash)",
            format="%,d",
        ),
        "Chart Floor": st.column_config.NumberColumn(
            help="'Starting at' floor from the official 2026-02 Aeroplan rewards chart",
            format="%,d",
        ),
        "Seats": st.column_config.NumberColumn(format="%d"),
        "Departure": st.column_config.DatetimeColumn(format="MMM DD HH:mm"),
    },
    hide_index=True,
)


# ---------------------------------------------------------------------------
# Flight detail expanders
# ---------------------------------------------------------------------------

st.markdown("---")
st.subheader("Flight Details")

# Show details for top 50 to avoid performance issues
detail_limit = min(50, len(filtered))
if len(filtered) > detail_limit:
    st.caption(f"Showing details for top {detail_limit} flights. Narrow filters to see more.")

for idx, row in filtered.head(detail_limit).iterrows():
    pts_no_tax = f" or {row['Pts (no tax)']:,.0f} pts (no tax)" if pd.notna(row["Pts (no tax)"]) else ""
    deal_tag = f"  [{row['Deal']}]" if row.get("Deal") else ""
    label = (
        f"{row['Route']}  |  {row['Departure'].strftime('%b %d %H:%M')}  |  "
        f"{row['Pts + Tax']:,} pts + ${row['Tax (CAD)']:.2f}{pts_no_tax}  |  "
        f"{row['Duration_Fmt']}  |  {row['Stops']} stop(s)  |  {row['Cabin']} {row['Fare']}{deal_tag}"
    )
    with st.expander(label):
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**Outbound Segments**")
            st.text(row["Segments"].replace(" | ", "\n"))
        with c2:
            st.markdown(f"**Option A:** {row['Pts + Tax']:,} pts + ${row['Tax (CAD)']:.2f} CAD")
            if pd.notna(row["Pts (no tax)"]):
                st.markdown(f"**Option B:** {row['Pts (no tax)']:,.0f} pts (no cash)")
            if pd.notna(row.get("Chart Floor")):
                floor_val = int(row["Chart Floor"])
                deal = row.get("Deal", "")
                deal_str = f" — **{deal}**" if deal else ""
                st.markdown(f"**Chart Floor:** {floor_val:,} pts{deal_str}")
            st.markdown(f"**Availability:** {row['Seats'] if pd.notna(row['Seats']) else 'Unknown'} seat(s)")
            if pd.notna(row["Return"]):
                st.markdown(f"**Return:** {row['Return'].strftime('%b %d %H:%M')}")
