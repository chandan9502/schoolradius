"""Small files with the same columns as the real Get Information about Schools and STATS19 extracts.

The places and numbers are made up. Coordinates are British National Grid metres around
Leeds, so distances in the tests are easy to check by hand.
"""

from __future__ import annotations

import csv
import io

import pytest

GIAS_HEADER = [
    "URN", "LA (code)", "LA (name)", "EstablishmentNumber", "EstablishmentName", "TypeOfEstablishment (name)",
    "EstablishmentTypeGroup (name)", "EstablishmentStatus (name)", "PhaseOfEducation (name)", "StatutoryLowAge",
    "StatutoryHighAge", "NumberOfPupils", "Street", "Town", "Postcode", "Easting", "Northing",
]  # fmt: skip

# Two schools 300 m apart in "Leeds", one far away, and rows that must be filtered out.
SCHOOLS = [
    ["100001", "383", "Leeds", "2001", "St Mary’s Primary School", "Voluntary aided school",
     "Local authority maintained schools", "Open", "Primary", "4", "11", "210", "1 Church Lane", "Leeds", "LS1 1AA",
     "430000", "433000"],
    ["100002", "383", "Leeds", "4001", "Park Academy", "Academy converter", "Academies", "Open", "Secondary", "11",
     "18", "1100", "2 Park Road", "Leeds", "LS1 1AB", "430300", "433000"],
    ["100003", "380", "Bradford", "2002", "Hilltop Primary", "Community school", "Local authority maintained schools",
     "Open", "Primary", "4", "11", "300", "3 Hill Road", "Bradford", "BD1 1AA", "416000", "433000"],
    ["100004", "383", "Leeds", "2003", "Closed Primary", "Community school", "Local authority maintained schools",
     "Closed", "Primary", "4", "11", "", "", "Leeds", "LS1 1AC", "430100", "433100"],
    ["100005", "383", "Leeds", "1001", "Little Steps Nursery", "Local authority nursery school",
     "Local authority maintained schools", "Open", "Nursery", "2", "5", "60", "", "Leeds", "LS1 1AD", "430050",
     "433050"],
    ["100006", "383", "Leeds", "8001", "Leeds College", "Further education", "Colleges", "Open", "16 plus", "16",
     "99", "3000", "", "Leeds", "LS1 1AE", "430010", "433010"],
    ["100007", "673", "Cardiff", "1234", "Welsh School", "Welsh establishment", "Welsh schools", "Open", "Primary",
     "4", "11", "200", "", "Cardiff", "CF10 1AA", "318000", "176000"],
    ["100008", "383", "Leeds", "7001", "Hope Special School", "Community special school", "Special schools", "Open",
     "Not applicable", "3", "19", "90", "", "Leeds", "LS1 1AF", "", ""],
]  # fmt: skip

COLLISION_HEADER = [
    "collision_index", "collision_year", "collision_ref_no", "location_easting_osgr", "location_northing_osgr",
    "longitude", "latitude", "police_force", "collision_severity", "number_of_vehicles", "number_of_casualties",
    "date", "day_of_week", "time", "local_authority_district", "local_authority_ons_district",
    "local_authority_highway", "first_road_class", "first_road_number", "road_type", "speed_limit",
]  # fmt: skip
CASUALTY_HEADER = [
    "collision_index", "collision_year", "collision_ref_no", "vehicle_reference", "casualty_reference",
    "casualty_class", "sex_of_casualty", "age_of_casualty", "age_band_of_casualty", "casualty_severity",
    "pedestrian_location", "pedestrian_movement", "car_passenger", "bus_or_coach_passenger",
    "pedestrian_road_maintenance_worker", "casualty_type", "casualty_imd_decile", "lsoa_of_casualty",
    "casualty_adjusted_severity_serious", "casualty_adjusted_severity_slight",
]  # fmt: skip

# (index, year, easting, northing, date, day_of_week, time, ons_district, road_class, road_number, speed)
COLLISIONS = [
    # 50 m from St Mary's, Tuesday 08:15 (school run), on the A61
    ("2025C1", 2025, 430050, 433000, "14/01/2025", 3, "08:15", "E08000035", 3, 61, 30),
    # Between the two schools (150 m from each), Saturday afternoon, unclassified road
    ("2024C2", 2024, 430150, 433000, "06/07/2024", 7, "15:00", "E08000035", 6, 0, 20),
    # 100 m from Park Academy only (400 m from St Mary's... 400 m is inside 500 m too)
    ("2023C3", 2023, 430400, 433000, "15/03/2023", 4, "16:45", "E08000035", 4, 6157, 30),
    # 900 m from St Mary's, 600 m from Park Academy: near no school
    ("2022C4", 2022, 430900, 433000, "10/05/2022", 3, "12:00", "E08000035", 3, 61, 40),
    # Near Hilltop Primary in Bradford, Monday 14:45
    ("2021C5", 2021, 416100, 433000, "01/02/2021", 2, "14:45", "E08000032", 3, 650, 30),
    # A Welsh collision, never counted in England figures
    ("2025C6", 2025, 318050, 176000, "20/01/2025", 2, "08:30", "W06000015", 3, 4161, 30),
    # A collision with no location
    ("2025C7", 2025, -1, -1, "21/01/2025", 3, "08:40", "E08000035", 6, 0, 30),
]
# (index, class, age, severity, type, imd, adjusted_serious)
CASUALTIES = [
    ("2025C1", 3, 7, 2, 0, 1, 1.0),  # child pedestrian, serious
    ("2025C1", 3, 35, 3, 0, 2, 0.05),  # adult pedestrian, slight
    ("2024C2", 1, 13, 3, 1, 4, 0.1),  # child cyclist, slight
    ("2023C3", 3, 12, 1, 0, 10, 0.0),  # child pedestrian, killed
    ("2022C4", 3, 9, 3, 0, 3, 0.02),  # child pedestrian, slight, near no school
    ("2021C5", 1, 15, 2, 1, -1, 0.9),  # child cyclist, serious
    ("2021C5", 2, 40, 3, 9, 5, 0.03),  # car passenger: not walking or cycling
    ("2025C6", 3, 8, 2, 0, -1, 1.0),  # Welsh child pedestrian
    ("2025C7", 3, 10, 3, 0, 1, 0.01),  # no location
]


def _csv(header, rows) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue()


def collision_rows():
    rows = []
    for index, year, easting, northing, date, dow, time, ons, road_class, road_number, speed in COLLISIONS:
        rows.append([index, year, index[4:], easting, northing, -1.5, 53.8, 13, 2, 1, 1, date, dow, time, -1, ons,
                     ons, road_class, road_number, 6, speed])  # fmt: skip
    return rows


def casualty_rows():
    rows = []
    for number, (index, cls, age, severity, kind, imd, adjusted) in enumerate(CASUALTIES, start=1):
        year = index[:4]
        rows.append([index, year, index[4:], 1, number, cls, 1, age, 3, severity, 0, 0, 0, 0, 0, kind, imd,
                     "E01000001", adjusted, round(1 - adjusted, 5)])  # fmt: skip
    return rows


@pytest.fixture
def data_files(tmp_path):
    schools = tmp_path / "edubasealldata.csv"
    schools.write_bytes(_csv(GIAS_HEADER, SCHOOLS).encode("cp1252"))
    collisions = tmp_path / "collisions.csv"
    collisions.write_text(_csv(COLLISION_HEADER, collision_rows()))
    casualties = tmp_path / "casualties.csv"
    casualties.write_text(_csv(CASUALTY_HEADER, casualty_rows()))
    return {"schools": schools, "collisions": collisions, "casualties": casualties}
