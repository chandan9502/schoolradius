# SchoolRadius

**How many children were hurt walking or cycling near your child's school, and what can you ask the council to do about it?**

SchoolRadius matches five years of police-recorded road casualties with every open school in England. For each school it counts the children hurt walking or cycling within 500 metres, ranks the school nationally and within its council, maps every collision, and drafts a letter to the council's road safety team asking for a School Street, a 20 mph limit or safer crossings.

**Live site: https://chandan9502.github.io/schoolradius/**

[![CI](https://github.com/chandan9502/schoolradius/actions/workflows/ci.yml/badge.svg)](https://github.com/chandan9502/schoolradius/actions/workflows/ci.yml)
[![Data and site](https://github.com/chandan9502/schoolradius/actions/workflows/data.yml/badge.svg)](https://github.com/chandan9502/schoolradius/actions/workflows/data.yml)

![A SchoolRadius school page: figures, a map of collisions within 500 m, charts and the letter to the council](docs/school-page.png)

## Why

The Department for Transport's [child casualty factsheet (2025)](https://www.gov.uk/government/statistics/reported-road-casualties-great-britain-child-casualty-factsheet/reported-road-casualties-great-britain-child-casualty-factsheet-2025) found that 70% of children aged 6 to 11 who were killed or seriously injured on the roads were within 500 metres of a school for their age. In 2025, 2,432 children under 16 were killed or seriously injured on Britain's roads ([Reported road casualties Great Britain 2025](https://www.gov.uk/government/statistics/reported-road-casualties-great-britain-final-results-2025/rrcgb-2025-introduction-and-main-findings)).

The raw data is open, and maps such as CrashMap and THINK! show collisions around a postcode. What a parent or head teacher cannot easily get is the answer for *their* school: how many children were hurt nearby, how that compares with other schools, where it happened, and a clear, sourced way to raise it with the people who manage the roads. SchoolRadius produces that for every school in England and keeps it current.

## What it shows

- **For each school**: children (0 to 15) hurt walking or cycling within 500 m over five years, how many were killed or seriously injured, how many on the school run (weekdays 7:30 to 9:30am and 2:30 to 5:30pm), people of all ages hurt, a map of every collision, a year-by-year chart, the numbered roads and speed limits involved, and its rank in England and in its council.
- **A letter to the council**, filled in with the school's figures and sources, which the user edits, copies or downloads. Nothing is sent or stored.
- **For each council**: all its schools, ranked and filterable.
- **For England**: when in the day children are hurt near schools, and how it falls on children from more deprived areas.

## How it works

```mermaid
flowchart LR
  A[DfT STATS19<br/>collisions + casualties, 5 years] --> C[schoolradius build<br/>pandas + SciPy k-d tree]
  B[DfE Get Information about Schools<br/>daily register] --> C
  C -->|checks against| D[DfT published totals<br/>and factsheet]
  C --> E[Static JSON<br/>index, per-council files]
  E --> F[gh-pages branch<br/>GitHub Pages]
  F --> G[Browser: vanilla JS, SVG charts,<br/>Leaflet + OpenStreetMap]
```

1. `schoolradius.schools` reads the Get Information about Schools register (Windows-1252 CSV) and keeps open state-funded and independent schools in England that teach school-age children and have a grid reference.
2. `schoolradius.stats19` joins casualties to collisions and derives each casualty's mode (walking, cycling, other), age group, severity, the DfT's severity-adjusted KSI probability, school-run timing, road number and speed limit.
3. `schoolradius.analysis` puts the schools in a k-d tree on the British National Grid and finds every collision within 500 m of each school. Schools are ranked by children hurt, then those killed or seriously injured, then people of all ages; ties share a rank.
4. `schoolradius.build` writes a search index, a file per council with its schools and collisions, and a summary for England, then compares its figures with what the DfT has published.
5. A GitHub Actions workflow runs the whole pipeline on a schedule and publishes the site to GitHub Pages.

## Checked against published figures

Every build recomputes figures the Department for Transport has published from the same files, and repeats the factsheet's school-proximity analysis. The comparison is printed in the workflow summary and on the site's [Method page](https://chandan9502.github.io/schoolradius/#/method). From the December 2026 build:

| Great Britain, 2025 | Published | SchoolRadius |
| --- | ---: | ---: |
| Casualties of all severities | 127,883 | 127,883 |
| People killed | 1,538 | 1,538 |
| Killed or seriously injured (severity-adjusted) | 29,918 | 29,918 |
| Children killed or seriously injured (severity-adjusted) | 2,432 | 2,432 |

| Child KSI casualties within 500 m of an age-appropriate school, England | DfT factsheet | SchoolRadius, 2021 to 2025 |
| --- | ---: | ---: |
| Aged 6 to 11 | 70% | 69.4% (3,557 casualties) |
| Aged 12 to 15 | 36% | 35.3% (4,825 casualties) |

The proximity figures differ slightly because SchoolRadius measures to schools open today rather than at the time of each collision.

## What the data shows

Across 23,997 open schools in England, 2021 to 2025:

- 23,349 of the 28,673 children hurt walking or cycling in England (81%) were within 500 m of a school; 5,540 were killed or seriously injured, and 68 died.
- 15,036 schools had at least one child hurt walking or cycling within 500 m.
- Weekday injuries peak in the 8am hour and from 3pm to 4pm, the school run.
- 22.3% of the children hurt near schools lived in England's most deprived tenth of neighbourhoods, against 4.6% from the least deprived tenth.

## Run it yourself

```bash
git clone https://github.com/chandan9502/schoolradius.git
cd schoolradius
python -m pip install -e ".[dev]"

schoolradius build --out site/data          # downloads about 220 MB of open data
python -m http.server --directory site 8000
```

`--schools`, `--collisions` and `--casualties` take files you already have; `--radius` changes the 500 m distance.

## Tests

```bash
python -m pytest
ruff check .
```

The tests use small files with the real column layouts, placed on the grid so every distance can be checked by hand: filtering schools, deriving casualty fields, matching within the radius, the nearest age-appropriate school, ranking with ties, the England summary and the JSON the site reads. CI runs them on Python 3.10 to 3.13.

## Limitations

- Police data misses many slight injuries and all near misses.
- Raw counts reflect traffic and footfall as well as danger: a school on a busy high street will see more collisions than one on a quiet lane. The figures show where children are hurt, not who is to blame.
- A collision near two schools counts for both; England totals count each child once.
- The register is today's, so schools that have closed are not included and new schools are.

## Data and licence

Contains public sector information from the Department for Transport and the Department for Education, licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). Map tiles © OpenStreetMap contributors. Leaflet is included under its BSD 2-Clause licence (`site/vendor/leaflet/LICENSE`).

SchoolRadius is an independent project, not affiliated with the DfT, the DfE or any council. The code is released under the MIT licence.
