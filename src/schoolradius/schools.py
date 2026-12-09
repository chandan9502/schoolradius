"""Read open schools in England from the Department for Education's Get Information about Schools file."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pandas as pd

#: Establishment groups that teach school-age children. Colleges, universities,
#: Welsh establishments, online providers and "other types" are left out.
SCHOOL_GROUPS = {
    "Local authority maintained schools",
    "Academies",
    "Free Schools",
    "Independent schools",
    "Special schools",
}
OPEN_STATUSES = {"Open", "Open, but proposed to close"}
EXCLUDED_PHASES = {"Nursery", "16 plus"}

COLUMNS = {
    "urn": "URN",
    "name": "EstablishmentName",
    "la_code": "LA (code)",
    "la_name": "LA (name)",
    "type": "TypeOfEstablishment (name)",
    "group": "EstablishmentTypeGroup (name)",
    "status": "EstablishmentStatus (name)",
    "phase": "PhaseOfEducation (name)",
    "low": "StatutoryLowAge",
    "high": "StatutoryHighAge",
    "pupils": "NumberOfPupils",
    "postcode": "Postcode",
    "easting": "Easting",
    "northing": "Northing",
}
OPTIONAL = {"street": "Street", "town": "Town"}


def phase_label(phase: str, type_name: str, low: float, high: float) -> str:
    """A short, plain description: Primary, Secondary, All-through, Special or Alternative provision."""
    kind = type_name.lower()
    if "special" in kind:
        return "Special school"
    if "pupil referral" in kind or "alternative provision" in kind:
        return "Alternative provision"
    if phase in ("Primary", "Middle deemed primary"):
        return "Primary"
    if phase in ("Secondary", "Middle deemed secondary"):
        return "Secondary"
    if phase == "All-through":
        return "All-through"
    if not np.isnan(high) and high <= 11:
        return "Primary"
    if not np.isnan(low) and low >= 11:
        return "Secondary"
    return "All-through"


def read_schools(source) -> pd.DataFrame:
    """Open schools in England with coordinates, one row per school (URN)."""
    raw = source.read() if hasattr(source, "read") else Path(source).read_bytes()
    frame = pd.read_csv(
        io.BytesIO(raw), encoding="cp1252", dtype=str, keep_default_na=False, low_memory=False
    )
    frame.columns = [str(column).strip() for column in frame.columns]
    missing = [name for name in COLUMNS.values() if name not in frame.columns]
    if missing:
        raise ValueError(
            "The schools file is missing expected columns: "
            + ", ".join(missing)
            + ". Found: "
            + ", ".join(frame.columns)
        )
    data = pd.DataFrame({key: frame[name].str.strip() for key, name in COLUMNS.items()})
    for key, name in OPTIONAL.items():
        data[key] = frame[name].str.strip() if name in frame.columns else ""
    for key in ("low", "high", "pupils", "easting", "northing"):
        data[key] = pd.to_numeric(data[key], errors="coerce")
    data["urn"] = pd.to_numeric(data["urn"], errors="coerce")

    keep = (
        data["status"].isin(OPEN_STATUSES)
        & data["group"].isin(SCHOOL_GROUPS)
        & ~data["phase"].isin(EXCLUDED_PHASES)
        & (data["easting"] > 0)
        & (data["northing"] > 0)
        & data["urn"].notna()
        & ~(data["low"] > 15)  # serves some children under 16
        & ~(data["high"] < 5)  # and some of school age
    )
    schools = data[keep].copy()
    schools["urn"] = schools["urn"].astype(int)
    schools = schools.drop_duplicates("urn").sort_values("urn").reset_index(drop=True)
    schools["sector"] = np.where(schools["group"].eq("Independent schools"), "Independent", "State-funded")
    schools["label"] = [
        phase_label(phase, kind, low, high)
        for phase, kind, low, high in zip(
            schools["phase"], schools["type"], schools["low"], schools["high"], strict=True
        )
    ]
    return schools
