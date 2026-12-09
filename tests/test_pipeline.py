import json

import numpy as np
import pandas as pd
import pytest

from schoolradius import cli
from schoolradius.analysis import (
    competition_rank,
    dft_proximity_check,
    match,
    national_summary,
    nearest_age_appropriate,
    school_metrics,
    totals_check,
)
from schoolradius.build import build_outputs, load_anchors, write_outputs
from schoolradius.schools import phase_label, read_schools
from schoolradius.stats19 import read_casualties, road_label

YEARS = [2021, 2022, 2023, 2024, 2025]


@pytest.fixture
def schools(data_files):
    return read_schools(data_files["schools"])


@pytest.fixture
def casualties(data_files):
    return read_casualties(data_files["casualties"], data_files["collisions"])


def test_read_schools_keeps_open_schools_in_england_with_coordinates(schools):
    assert schools["urn"].tolist() == [100001, 100002, 100003]
    first = schools.iloc[0]
    assert first["name"] == "St Mary’s Primary School"  # cp1252 curly apostrophe survives
    assert first["label"] == "Primary" and first["sector"] == "State-funded"
    assert schools.iloc[1]["label"] == "Secondary"
    assert first["easting"] == 430000 and first["low"] == 4 and first["high"] == 11


@pytest.mark.parametrize(
    "phase, kind, low, high, expected",
    [
        ("Not applicable", "Community special school", 3, 19, "Special school"),
        ("Not applicable", "Pupil referral unit", 11, 16, "Alternative provision"),
        ("Middle deemed secondary", "Academy converter", 9, 13, "Secondary"),
        ("Not applicable", "Other independent school", 3, 11, "Primary"),
        ("Not applicable", "Other independent school", 3, 18, "All-through"),
        ("Not applicable", "Other independent school", 11, 18, "Secondary"),
    ],
)
def test_phase_label(phase, kind, low, high, expected):
    assert phase_label(phase, kind, low, high) == expected


def test_read_schools_reports_missing_columns(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("URN,EstablishmentName\n1,A\n")
    with pytest.raises(ValueError, match="StatutoryLowAge"):
        read_schools(path)


@pytest.mark.parametrize(
    "cls, number, expected",
    [
        (3, 61, "A61"),
        (4, 6157, "B6157"),
        (1, 62, "M62"),
        (2, 1, "A1(M)"),
        (6, 0, None),
        (5, 12, None),
        ("", 3, None),
    ],
)
def test_road_label(cls, number, expected):
    assert road_label(cls, number) == expected


def test_read_casualties_derives_modes_times_and_severity(casualties):
    assert len(casualties) == 9
    first = casualties.iloc[0]
    assert first["mode"] == "pedestrian" and first["child"] and first["ksi"] and not first["fatal"]
    assert first["school_run"] and first["weekday"] and first["hour"] == 8 and first["month"] == 1
    assert first["road"] == "A61" and first["speed_limit"] == 30 and first["england"]
    cyclist = casualties.iloc[2]
    assert cyclist["mode"] == "cyclist" and not cyclist["school_run"]  # a Saturday
    passenger = casualties.iloc[6]
    assert passenger["mode"] == "other"
    assert not casualties.iloc[7]["england"]  # the Welsh collision
    assert not casualties.iloc[8]["located"]
    # Adjusted KSI: fatal casualties count 1, others their adjusted probability of being serious.
    assert casualties["ksi_adjusted"].tolist() == pytest.approx(
        [1.0, 0.05, 0.1, 1.0, 0.02, 0.9, 0.03, 1.0, 0.01]
    )


def test_match_finds_points_within_the_radius(schools):
    points = pd.DataFrame({"easting": [430050, 430900, 416100], "northing": [433000, 433000, 433000]})
    pairs = match(schools, points)
    assert sorted(zip(pairs["school"], pairs["point"], strict=True)) == [(0, 0), (1, 0), (2, 2)]
    assert match(schools, points.iloc[0:0]).empty


def test_nearest_age_appropriate_school(schools):
    points = pd.DataFrame({"easting": [430050, 416100, 430050], "northing": [433000, 433000, 433000],
                           "age": [7, 15, 30]})  # fmt: skip
    distances = nearest_age_appropriate(schools, points)
    assert distances[0] == pytest.approx(50)  # St Mary's takes 7-year-olds
    assert distances[1] == pytest.approx(14200)  # only Park Academy takes 15-year-olds
    assert np.isnan(distances[2])


def test_competition_rank_shares_ties():
    assert competition_rank([(3, 2), (3, 2), (1, 1), (5, 0)]) == [2, 2, 4, 1]


def test_school_metrics_count_children_walking_and_cycling(schools, casualties):
    active = casualties[
        casualties["located"] & casualties["mode"].isin(["pedestrian", "cyclist"])
    ].reset_index(drop=True)
    metrics = school_metrics(schools, active, match(schools, active), YEARS)
    st_marys = metrics.loc[0]
    assert (st_marys["c"], st_marys["k"], st_marys["f"], st_marys["sr"]) == (3, 2, 1, 2)
    assert (st_marys["cp"], st_marys["cb"], st_marys["a"], st_marys["ak"]) == (2, 1, 4, 2)
    assert st_marys["y"] == [0, 0, 1, 1, 1]
    assert sorted(st_marys["roads"]) == [["A61", 1], ["B6157", 1]]
    assert st_marys["speed"] == [1, 2, 0]
    hilltop = metrics.loc[2]
    assert (hilltop["c"], hilltop["k"], hilltop["a"]) == (1, 1, 1)  # the car passenger is not counted


def test_national_summary_counts_each_child_once(schools, casualties):
    national = national_summary(schools, casualties)
    assert national["children_hurt"] == 5  # England, located, walking or cycling
    assert national["children_hurt_near_schools"] == 4  # the collision between two schools counts once
    assert national["children_ksi_near_schools"] == 3
    assert national["children_killed_near_schools"] == 1
    assert national["school_run_near_schools"] == 3
    assert national["hourly_weekday"][8] == 1 and national["hourly_weekday"][16] == 1
    assert sum(national["hourly_weekday"]) == 3
    assert national["deprivation"][0] == pytest.approx(33.3) and national["deprivation_known"] == 3


def test_dft_proximity_check_uses_age_appropriate_schools(schools, casualties):
    younger, older = dft_proximity_check(schools, casualties)
    assert (younger["ages"], younger["casualties"], younger["computed"]) == ("6 to 11", 1, 100.0)
    assert (older["ages"], older["casualties"], older["computed"]) == ("12 to 15", 2, 50.0)
    assert younger["published"] == 70


def test_totals_check_reports_matches_and_differences(casualties):
    checks = totals_check(casualties, 2025, {"casualties": 4, "fatalities": 3, "ksi_adjusted": 2.06})
    statuses = {check["measure"]: check["status"] for check in checks}
    assert statuses == {
        "Casualties of all severities": "match",
        "People killed": "differs",
        "Killed or seriously injured (adjusted)": "match",
    }


def test_build_outputs_writes_index_council_files_and_checks(schools, casualties, tmp_path):
    outputs = build_outputs(
        schools, casualties, anchors={"2025": {"casualties": 4}}, generated_at="2026-12-09"
    )
    meta = outputs["meta.json"]
    assert meta["years"] == YEARS and meta["schools"] == 3 and meta["schools_with_any"] == 3
    assert [council["code"] for council in meta["councils"]] == ["380", "383"]
    assert meta["top"][0]["rank"] == 1 and meta["top"][2]["name"] == "Hilltop Primary"
    assert meta["checks"]["totals"][0]["status"] == "match"

    index = outputs["schools.json"]
    assert index["fields"][0] == "urn" and len(index["rows"]) == 3

    leeds = outputs["la/383.json"]
    assert leeds["name"] == "Leeds"
    st_marys = next(school for school in leeds["schools"] if school["urn"] == 100001)
    assert (st_marys["c"], st_marys["rank"], st_marys["rank_la"], st_marys["n_la"]) == (3, 1, 1, 2)
    assert 53.7 < st_marys["lat"] < 53.9 and -1.6 < st_marys["lon"] < -1.4
    assert len(st_marys["inc"]) == 3  # three collisions, one with two casualties
    incidents = [leeds["incidents"][i] for i in st_marys["inc"]]
    worst = sorted(incident[6] for incident in incidents)
    assert worst == [1, 2, 3]
    shared = next(incident for incident in incidents if incident[8] == 2)  # the collision with two casualties
    assert shared[7] == 1 and shared[9] == "pedestrian" and shared[10] == "A61"

    written = write_outputs(outputs, tmp_path)
    assert all(json.loads(path.read_text()) is not None for path in written)


def test_bundled_published_figures_load():
    anchors = load_anchors()
    assert anchors["2025"]["casualties"] == 127883
    assert anchors["2025"]["child_ksi_adjusted"] == 2432


def test_cli_builds_from_local_files(data_files, tmp_path, capsys):
    out = tmp_path / "data"
    code = cli.main([
        "build", "--schools", str(data_files["schools"]), "--collisions", str(data_files["collisions"]),
        "--casualties", str(data_files["casualties"]), "--out", str(out),
    ])  # fmt: skip
    assert code == 0
    assert (out / "meta.json").exists() and (out / "la" / "383.json").exists()
    printed = capsys.readouterr().out
    assert "3 open schools" in printed and "aged 6 to 11" in printed


def test_cli_rejects_a_non_positive_radius():
    with pytest.raises(SystemExit):
        cli.main(["build", "--radius", "0"])
