"""Read the Department for Transport's road casualty data (STATS19) and derive the fields SchoolRadius uses.

Codes follow the DfT open data guide: casualty_class 3 is a pedestrian, casualty_type 0 a
pedestrian and 1 a pedal cyclist, casualty_severity 1 fatal, 2 serious and 3 slight, and
day_of_week runs from 1 (Sunday) to 7 (Saturday).
"""

from __future__ import annotations

import pandas as pd

COLLISION_COLUMNS = {
    "collision_index": ("collision_index", "accident_index"),
    "year": ("collision_year", "accident_year"),
    "easting": ("location_easting_osgr",),
    "northing": ("location_northing_osgr",),
    "lat": ("latitude",),
    "lon": ("longitude",),
    "date": ("date",),
    "day_of_week": ("day_of_week",),
    "time": ("time",),
    "ons_district": ("local_authority_ons_district",),
    "road_class": ("first_road_class",),
    "road_number": ("first_road_number",),
    "speed_limit": ("speed_limit",),
}
CASUALTY_COLUMNS = {
    "collision_index": ("collision_index", "accident_index"),
    "casualty_class": ("casualty_class",),
    "casualty_type": ("casualty_type",),
    "age": ("age_of_casualty",),
    "severity": ("casualty_severity",),
    "imd_decile": ("casualty_imd_decile",),
    "adjusted_serious": ("casualty_adjusted_severity_serious",),
}
OPTIONAL = {
    "ons_district",
    "road_class",
    "road_number",
    "speed_limit",
    "imd_decile",
    "adjusted_serious",
    "lat",
    "lon",
}

#: Weekday school-run windows, in minutes after midnight: 07:30-09:30 and 14:30-17:30.
SCHOOL_RUN = ((7 * 60 + 30, 9 * 60 + 30), (14 * 60 + 30, 17 * 60 + 30))
ROAD_PREFIX = {1: "M", 2: "A", 3: "A", 4: "B"}


def _pick(columns, wanted: dict[str, tuple[str, ...]], what: str) -> dict[str, str]:
    lookup = {str(column).strip().lower(): column for column in columns}
    found, missing = {}, []
    for key, aliases in wanted.items():
        name = next((lookup[alias] for alias in aliases if alias in lookup), None)
        if name is None:
            if key not in OPTIONAL:
                missing.append(aliases[0])
            continue
        found[key] = name
    if missing:
        raise ValueError(
            f"The {what} file is missing columns: {', '.join(missing)}. Found: {', '.join(columns)}"
        )
    return found


def _read(source, wanted, what) -> pd.DataFrame:
    header = pd.read_csv(source, nrows=0)
    if hasattr(source, "seek"):
        source.seek(0)
    names = _pick(list(header.columns), wanted, what)
    frame = pd.read_csv(
        source, usecols=list(names.values()), dtype=str, keep_default_na=False, low_memory=False
    )
    return frame.rename(columns={name: key for key, name in names.items()})


def road_label(road_class, road_number) -> str | None:
    """ "A61", "B6157" or "M62" for numbered roads; None for C and unclassified roads."""
    try:
        cls, number = int(road_class), int(road_number)
    except (TypeError, ValueError):
        return None
    if cls not in ROAD_PREFIX or number <= 0:
        return None
    return f"{ROAD_PREFIX[cls]}{number}" + ("(M)" if cls == 2 else "")


def read_casualties(casualties_source, collisions_source) -> pd.DataFrame:
    """One row per casualty, with the collision's place and time attached."""
    collisions = _read(collisions_source, COLLISION_COLUMNS, "collision")
    casualties = _read(casualties_source, CASUALTY_COLUMNS, "casualty")
    merged = casualties.merge(collisions, on="collision_index", how="inner", validate="many_to_one")

    def number(column, default=-1):
        if column not in merged:
            return pd.Series(default, index=merged.index, dtype=float)
        return pd.to_numeric(merged[column], errors="coerce").fillna(default)

    out = pd.DataFrame({"collision_index": merged["collision_index"]})
    out["year"] = number("year").astype(int)
    out["easting"] = number("easting")
    out["northing"] = number("northing")
    out["lat"] = number("lat", float("nan"))
    out["lon"] = number("lon", float("nan"))
    out["age"] = number("age").astype(int)
    out["severity"] = number("severity", 3).astype(int)
    out["casualty_class"] = number("casualty_class").astype(int)
    out["casualty_type"] = number("casualty_type").astype(int)
    out["imd_decile"] = number("imd_decile").astype(int)
    adjusted = number("adjusted_serious", float("nan"))
    unadjusted = (out["severity"] == 2).astype(float)
    serious = adjusted.where(adjusted.notna(), unadjusted)
    out["ksi_adjusted"] = (out["severity"] == 1).astype(float) + serious.where(out["severity"] != 1, 0.0)
    out["ksi"] = out["severity"] <= 2
    out["fatal"] = out["severity"] == 1

    out["mode"] = "other"
    out.loc[out["casualty_type"] == 1, "mode"] = "cyclist"
    out.loc[(out["casualty_class"] == 3) | (out["casualty_type"] == 0), "mode"] = "pedestrian"
    out["child"] = (out["age"] >= 0) & (out["age"] <= 15)

    dates = pd.to_datetime(merged["date"], format="%d/%m/%Y", errors="coerce")
    out["month"] = dates.dt.month.fillna(0).astype(int)
    weekday = number("day_of_week").astype(int)
    out["weekday"] = weekday.between(2, 6)
    times = merged["time"].str.extract(r"^(\d{1,2}):(\d{2})")
    minutes = pd.to_numeric(times[0], errors="coerce") * 60 + pd.to_numeric(times[1], errors="coerce")
    out["hour"] = (minutes // 60).fillna(-1).astype(int)
    run = pd.Series(False, index=out.index)
    for start, end in SCHOOL_RUN:
        run |= (minutes >= start) & (minutes < end)
    out["school_run"] = out["weekday"] & run.fillna(False)

    district = merged["ons_district"] if "ons_district" in merged else pd.Series("", index=merged.index)
    out["england"] = district.str.startswith("E")
    out["speed_limit"] = number("speed_limit").astype(int)
    out["road"] = [
        road_label(cls, num)
        for cls, num in zip(
            merged.get("road_class", pd.Series("", index=merged.index)),
            merged.get("road_number", pd.Series("", index=merged.index)),
            strict=True,
        )
    ]
    out["located"] = (out["easting"] > 0) & (out["northing"] > 0)
    return out.reset_index(drop=True)
