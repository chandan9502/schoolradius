"""Assemble the JSON files read by the SchoolRadius site."""

from __future__ import annotations

import datetime as dt
import json
import math
from importlib import resources
from pathlib import Path

import numpy as np
import pandas as pd

from .analysis import (
    ACTIVE_MODES,
    RADIUS,
    competition_rank,
    dft_proximity_check,
    match,
    national_summary,
    school_metrics,
    totals_check,
)


def load_anchors() -> dict:
    """Figures published by the Department for Transport, used to check the pipeline."""
    text = resources.files("schoolradius").joinpath("data/published.json").read_text(encoding="utf-8")
    return json.loads(text)


def to_wgs84(easting: np.ndarray, northing: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """British National Grid (EPSG:27700) to latitude and longitude (EPSG:4326)."""
    from pyproj import Transformer

    transformer = Transformer.from_crs("EPSG:27700", "EPSG:4326", always_xy=True)
    lon, lat = transformer.transform(np.asarray(easting, dtype=float), np.asarray(northing, dtype=float))
    return np.asarray(lat), np.asarray(lon)


def _clean(value):
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return None if math.isnan(value) else float(value)
    return value


def build_outputs(
    schools: pd.DataFrame,
    casualties: pd.DataFrame,
    radius: float = RADIUS,
    anchors: dict | None = None,
    generated_at: str | None = None,
    sources: dict | None = None,
) -> dict[str, object]:
    """Return {relative path: payload} for the site."""
    anchors = anchors or {}
    schools = schools.reset_index(drop=True).copy()
    years = sorted(int(year) for year in casualties["year"].unique() if year > 0)
    lat, lon = to_wgs84(schools["easting"].to_numpy(), schools["northing"].to_numpy())
    schools["lat"], schools["lon"] = np.round(lat, 5), np.round(lon, 5)

    active = casualties[casualties["located"] & casualties["mode"].isin(ACTIVE_MODES)].reset_index(drop=True)
    pairs = match(schools, active, radius)
    metrics = school_metrics(schools, active, pairs, years)
    keys = list(zip(metrics["c"], metrics["k"], metrics["a"], strict=True))
    metrics["rank"] = competition_rank(keys)
    metrics["rank_la"] = 0
    metrics["n_la"] = 0
    for _, rows in schools.groupby("la_code").groups.items():
        rows = list(rows)
        ranks = competition_rank([keys[row] for row in rows])
        metrics.loc[rows, "rank_la"] = ranks
        metrics.loc[rows, "n_la"] = len(rows)

    outputs: dict[str, object] = {}
    index = []
    councils = []
    for code, rows in schools.groupby("la_code").groups.items():
        rows = sorted(rows)
        la_pairs = pairs[pairs["school"].isin(rows)]
        collisions = active.iloc[la_pairs["point"].unique()]
        incidents, incident_ids = _incidents(collisions)
        point_to_incident = {
            point: incident_ids[active.at[point, "collision_index"]] for point in la_pairs["point"].unique()
        }
        by_school: dict[int, set[int]] = {row: set() for row in rows}
        for school, point in zip(la_pairs["school"], la_pairs["point"], strict=True):
            by_school[school].add(point_to_incident[point])
        school_records = []
        for row in rows:
            school = schools.loc[row]
            metric = metrics.loc[row]
            record = {
                "urn": int(school["urn"]),
                "name": school["name"],
                "street": school["street"],
                "town": school["town"],
                "postcode": school["postcode"],
                "phase": school["label"],
                "sector": school["sector"],
                "low": _clean(school["low"]),
                "high": _clean(school["high"]),
                "pupils": _clean(school["pupils"]),
                "lat": float(school["lat"]),
                "lon": float(school["lon"]),
                "inc": sorted(by_school[row]),
            }
            for key in ("c", "k", "f", "sr", "cp", "cb", "a", "ak", "rank", "rank_la", "n_la"):
                record[key] = int(metric[key])
            record["y"], record["roads"], record["speed"] = metric["y"], metric["roads"], metric["speed"]
            school_records.append(record)
            index.append(
                [
                    record["urn"],
                    record["name"],
                    record["town"],
                    record["postcode"],
                    code,
                    record["phase"],
                    record["lat"],
                    record["lon"],
                    record["c"],
                    record["k"],
                    record["rank"],
                ]
            )
        name = schools.loc[rows[0], "la_name"]
        outputs[f"la/{code}.json"] = {
            "code": code,
            "name": name,
            "years": years,
            "schools": school_records,
            "incidents": incidents,
        }
        councils.append(
            {
                "code": code,
                "name": name,
                "schools": len(rows),
                "c": int(metrics.loc[rows, "c"].sum()),
                "with_any": int((metrics.loc[rows, "c"] > 0).sum()),
            }
        )

    top = metrics.sort_values(["rank", "k"], ascending=[True, False]).head(50).index
    national = national_summary(schools, casualties, radius)
    latest = max(years) if years else None
    meta = {
        "version": 1,
        "generated_at": generated_at or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "years": years,
        "radius": radius,
        "schools": len(schools),
        "schools_with_any": int((metrics["c"] > 0).sum()),
        "national": national,
        "councils": sorted(councils, key=lambda council: council["name"]),
        "top": [
            {
                "urn": int(schools.at[row, "urn"]),
                "name": schools.at[row, "name"],
                "la": schools.at[row, "la_name"],
                "la_code": schools.at[row, "la_code"],
                "phase": schools.at[row, "label"],
                "c": int(metrics.at[row, "c"]),
                "k": int(metrics.at[row, "k"]),
                "rank": int(metrics.at[row, "rank"]),
            }
            for row in top
        ],
        "checks": {
            "dft_proximity": dft_proximity_check(schools, casualties),
            "totals_year": latest,
            "totals": totals_check(casualties, latest, anchors.get(str(latest), {})) if latest else [],
            "sources": anchors.get(str(latest), {}).get("source"),
        },
        "sources": sources or {},
    }
    outputs["meta.json"] = meta
    outputs["schools.json"] = {
        "fields": ["urn", "name", "town", "postcode", "la", "phase", "lat", "lon", "c", "k", "rank"],
        "rows": index,
    }
    return outputs


def _incidents(collisions: pd.DataFrame) -> tuple[list, dict]:
    """One entry per collision.

    Fields: lat, lon, year, month, weekday, hour, worst severity, children, people, mode, road, speed limit.
    """
    incidents, ids = [], {}
    if collisions.empty:
        return incidents, ids
    grouped = collisions.groupby("collision_index", sort=True)
    for collision_index, rows in grouped:
        first = rows.iloc[0]
        modes = set(rows["mode"])
        mode = "both" if len(modes) > 1 else next(iter(modes))
        ids[collision_index] = len(incidents)
        incidents.append(
            [
                None if math.isnan(first["lat"]) else round(float(first["lat"]), 5),
                None if math.isnan(first["lon"]) else round(float(first["lon"]), 5),
                int(first["year"]),
                int(first["month"]),
                bool(first["weekday"]),
                int(first["hour"]),
                int(rows["severity"].min()),
                int(rows["child"].sum()),
                int(len(rows)),
                mode,
                first["road"] if isinstance(first["road"], str) else None,
                int(first["speed_limit"]) if first["speed_limit"] > 0 else None,
            ]
        )
    return incidents, ids


def write_outputs(outputs: dict[str, object], directory: Path) -> list[Path]:
    directory = Path(directory)
    written = []
    for relative, payload in outputs.items():
        path = directory / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(payload, separators=(",", ":"), ensure_ascii=False, allow_nan=False), encoding="utf-8"
        )
        written.append(path)
    return written
