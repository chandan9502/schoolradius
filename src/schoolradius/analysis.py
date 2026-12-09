"""Match casualties to the schools within a radius and summarise them.

Schools (Get Information about Schools) and collisions (STATS19) both carry British
National Grid coordinates in metres, so distances are straight-line distances on the grid,
found with a k-d tree.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

RADIUS = 500.0
ACTIVE_MODES = ("pedestrian", "cyclist")


def match(schools: pd.DataFrame, points: pd.DataFrame, radius: float = RADIUS) -> pd.DataFrame:
    """Pairs (school_row, point_row) for every point within ``radius`` metres of a school."""
    if schools.empty or points.empty:
        return pd.DataFrame({"school": np.empty(0, int), "point": np.empty(0, int)})
    tree = cKDTree(schools[["easting", "northing"]].to_numpy(dtype=float))
    neighbours = tree.query_ball_point(points[["easting", "northing"]].to_numpy(dtype=float), r=radius)
    lengths = np.fromiter((len(found) for found in neighbours), dtype=int, count=len(neighbours))
    school_rows = np.fromiter(
        (row for found in neighbours for row in found), dtype=int, count=int(lengths.sum())
    )
    point_rows = np.repeat(np.arange(len(points)), lengths)
    return pd.DataFrame({"school": school_rows, "point": point_rows})


def nearest_age_appropriate(schools: pd.DataFrame, casualties: pd.DataFrame) -> np.ndarray:
    """Distance in metres from each casualty to the nearest school whose age range includes their age.

    NaN where no school takes children of that age.
    """
    distances = np.full(len(casualties), np.nan)
    for age in sorted(set(casualties["age"].tolist())):
        if age < 0:
            continue
        eligible = schools[(schools["low"] <= age) & (schools["high"] >= age)]
        rows = np.flatnonzero(casualties["age"].to_numpy() == age)
        if eligible.empty or rows.size == 0:
            continue
        tree = cKDTree(eligible[["easting", "northing"]].to_numpy(dtype=float))
        found, _ = tree.query(casualties.iloc[rows][["easting", "northing"]].to_numpy(dtype=float))
        distances[rows] = found
    return distances


def competition_rank(values: list[tuple]) -> list[int]:
    """1-based "1224" ranking where higher tuples rank first and ties share a rank."""
    order = sorted(range(len(values)), key=lambda index: values[index], reverse=True)
    ranks = [0] * len(values)
    previous, previous_rank = None, 0
    for position, index in enumerate(order, start=1):
        if values[index] != previous:
            previous, previous_rank = values[index], position
        ranks[index] = previous_rank
    return ranks


def school_metrics(
    schools: pd.DataFrame, active: pd.DataFrame, pairs: pd.DataFrame, years: list[int]
) -> pd.DataFrame:
    """Per-school counts of pedestrian and cyclist casualties within the radius."""
    joined = pairs.join(active.reset_index(drop=True), on="point")
    child = joined[joined["child"]]
    group = child.groupby("school")
    metrics = pd.DataFrame(index=pd.RangeIndex(len(schools)))
    metrics["c"] = group.size()
    metrics["k"] = group["ksi"].sum()
    metrics["f"] = group["fatal"].sum()
    metrics["sr"] = group["school_run"].sum()
    metrics["cp"] = child[child["mode"] == "pedestrian"].groupby("school").size()
    metrics["cb"] = child[child["mode"] == "cyclist"].groupby("school").size()
    everyone = joined.groupby("school")
    metrics["a"] = everyone.size()
    metrics["ak"] = everyone["ksi"].sum()
    metrics = metrics.fillna(0).astype(int)
    by_year = (
        child.groupby(["school", "year"]).size().unstack(fill_value=0).reindex(columns=years, fill_value=0)
    )
    metrics["y"] = [
        by_year.loc[row].astype(int).tolist() if row in by_year.index else [0] * len(years)
        for row in metrics.index
    ]
    roads = child.dropna(subset=["road"]).groupby(["school", "road"]).size()
    road_lists = {school: [] for school in metrics.index}
    for (school, road), count in roads.sort_values(ascending=False).items():
        if len(road_lists[school]) < 3:
            road_lists[school].append([road, int(count)])
    metrics["roads"] = [road_lists[row] for row in metrics.index]
    speeds = child.assign(
        band=np.where(child["speed_limit"] >= 40, 40, np.where(child["speed_limit"] >= 30, 30, 20))
    )
    speeds = speeds[child["speed_limit"] > 0].groupby(["school", "band"]).size().unstack(fill_value=0)
    speeds = speeds.reindex(columns=[20, 30, 40], fill_value=0)
    metrics["speed"] = [
        speeds.loc[row].astype(int).tolist() if row in speeds.index else [0, 0, 0] for row in metrics.index
    ]
    return metrics


def national_summary(schools: pd.DataFrame, casualties: pd.DataFrame, radius: float = RADIUS) -> dict:
    """England-wide figures for the home page: totals, time of day, deprivation."""
    england = casualties[casualties["england"] & casualties["located"]].reset_index(drop=True)
    active_children = england[england["child"] & england["mode"].isin(ACTIVE_MODES)].reset_index(drop=True)
    pairs = match(schools, active_children, radius)
    near = active_children.iloc[np.unique(pairs["point"].to_numpy())]
    weekday = near[near["weekday"] & (near["hour"] >= 0)]
    hourly = weekday.groupby("hour").size().reindex(range(24), fill_value=0).astype(int).tolist()
    deciles = near[near["imd_decile"].between(1, 10)].groupby("imd_decile").size()
    deciles = deciles.reindex(range(1, 11), fill_value=0)
    total = int(deciles.sum())
    return {
        "children_hurt": int(len(active_children)),
        "children_hurt_near_schools": int(len(near)),
        "children_ksi": int(active_children["ksi"].sum()),
        "children_ksi_near_schools": int(near["ksi"].sum()),
        "children_killed_near_schools": int(near["fatal"].sum()),
        "pedestrians_near_schools": int((near["mode"] == "pedestrian").sum()),
        "cyclists_near_schools": int((near["mode"] == "cyclist").sum()),
        "school_run_near_schools": int(near["school_run"].sum()),
        "weekday_near_schools": int(len(weekday)),
        "hourly_weekday": hourly,
        "deprivation": [round(100 * count / total, 1) if total else None for count in deciles.tolist()],
        "deprivation_known": total,
    }


def dft_proximity_check(schools: pd.DataFrame, casualties: pd.DataFrame) -> list[dict]:
    """Share of child KSI casualties within 500 m of an age-appropriate school, as in DfT's factsheet."""
    england = casualties[casualties["england"] & casualties["located"] & casualties["ksi"]].reset_index(
        drop=True
    )
    results = []
    for low, high, published in ((6, 11, 70), (12, 15, 36)):
        group = england[(england["age"] >= low) & (england["age"] <= high)].reset_index(drop=True)
        distances = nearest_age_appropriate(schools, group)
        known = ~np.isnan(distances)
        share = 100 * float((distances[known] <= RADIUS).mean()) if known.any() else None
        results.append(
            {
                "ages": f"{low} to {high}",
                "casualties": int(len(group)),
                "published": published,
                "computed": None if share is None else round(share, 1),
            }
        )
    return results


def totals_check(casualties: pd.DataFrame, year: int, anchors: dict) -> list[dict]:
    """Compare Great Britain totals for one year with DfT's published figures."""
    rows = casualties[casualties["year"] == year]
    computed = {
        "casualties": len(rows),
        "fatalities": int(rows["fatal"].sum()),
        "ksi_adjusted": float(rows["ksi_adjusted"].sum()),
        "child_ksi_adjusted": float(rows.loc[rows["child"], "ksi_adjusted"].sum()),
    }
    labels = {
        "casualties": "Casualties of all severities",
        "fatalities": "People killed",
        "ksi_adjusted": "Killed or seriously injured (adjusted)",
        "child_ksi_adjusted": "Children killed or seriously injured (adjusted)",
    }
    checks = []
    for key, label in labels.items():
        if key not in anchors:
            continue
        published = anchors[key]
        value = computed[key]
        gap = abs(value - published)
        status = (
            "match"
            if gap <= max(1.0, 0.002 * published)
            else ("close" if gap <= 0.01 * published else "differs")
        )
        checks.append({"measure": label, "published": published, "computed": round(value), "status": status})
    return checks
