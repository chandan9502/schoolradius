"""Command line: ``schoolradius build`` downloads the open data and writes the site's JSON."""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

from . import __version__
from .analysis import RADIUS
from .build import build_outputs, load_anchors, write_outputs
from .schools import read_schools
from .stats19 import read_casualties

USER_AGENT = f"SchoolRadius/{__version__} (+https://github.com/chandan9502/schoolradius)"
GIAS_URL = (
    "https://ea-edubase-api-prod.azurewebsites.net/edubase/downloads/public/edubasealldata{date:%Y%m%d}.csv"
)
STATS19_URL = (
    "https://data.dft.gov.uk/road-accidents-safety-data/dft-road-casualty-statistics-{table}-last-5-years.csv"
)


def make_session():
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry

    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    retry = Retry(total=4, backoff_factor=2, status_forcelist=(429, 500, 502, 503, 504))
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def download(session, url: str, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(path.suffix + ".part")
    with session.get(url, stream=True, timeout=300) as response:
        response.raise_for_status()
        with partial.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=1 << 20):
                handle.write(chunk)
    partial.rename(path)
    return path


def fetch_schools(session, cache: Path, today: dt.date | None = None, days: int = 10) -> tuple[Path, str]:
    """The newest daily Get Information about Schools extract (it is published most days)."""
    today = today or dt.date.today()
    tried = []
    for back in range(days):
        date = today - dt.timedelta(days=back)
        url = GIAS_URL.format(date=date)
        path = cache / f"edubasealldata{date:%Y%m%d}.csv"
        if path.exists() and path.stat().st_size > 0:
            return path, url
        try:
            return download(session, url, path), url
        except Exception as exc:  # usually a 404 for a day without an extract
            tried.append(f"{url}: {exc}")
    raise RuntimeError("No Get Information about Schools extract found:\n" + "\n".join(tried))


def fetch_stats19(session, cache: Path, table: str) -> tuple[Path, str]:
    url = STATS19_URL.format(table=table)
    path = cache / f"stats19-{table}-last-5-years-{dt.date.today():%Y%m}.csv"
    if path.exists() and path.stat().st_size > 0:
        return path, url
    return download(session, url, path), url


def cmd_build(args) -> int:
    cache = Path(args.cache)
    session = None
    sources = {}
    if args.schools:
        schools_path = Path(args.schools)
    else:
        session = make_session()
        schools_path, sources["schools"] = fetch_schools(session, cache)
    paths = {}
    for table in ("collision", "casualty"):
        given = getattr(args, f"{table}_file")
        if given:
            paths[table] = Path(given)
        else:
            session = session or make_session()
            paths[table], sources[table] = fetch_stats19(session, cache, table)

    schools = read_schools(schools_path)
    print(f"Schools: {len(schools):,} open schools in England with coordinates")
    casualties = read_casualties(paths["casualty"], paths["collision"])
    years = sorted(casualties["year"].unique().tolist())
    print(f"Casualties: {len(casualties):,} in {years[0]}-{years[-1]}")
    outputs = build_outputs(schools, casualties, radius=args.radius, anchors=load_anchors(), sources=sources)
    written = write_outputs(outputs, Path(args.out))
    meta = outputs["meta.json"]
    national = meta["national"]
    print(f"Wrote {len(written)} files to {args.out}")
    print(
        f"Children hurt walking or cycling in England: {national['children_hurt']:,}; "
        f"within {args.radius:g} m of a school: {national['children_hurt_near_schools']:,}"
    )
    for check in meta["checks"]["dft_proximity"]:
        ages, count = check["ages"], check["casualties"]
        print(
            f"  KSI casualties aged {ages} within 500 m of an age-appropriate school ({count:,} casualties):"
        )
        print(f"    published {check['published']}%, computed {check['computed']}%")
    for check in meta["checks"]["totals"]:
        published, computed, status = check["published"], check["computed"], check["status"]
        print(f"  {check['measure']}: published {published:,}, computed {computed:,} [{status}]")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="schoolradius", description=__doc__)
    parser.add_argument("--version", action="version", version=f"schoolradius {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build", help="download the data and write the site's JSON files")
    build.add_argument("--out", default="site/data", help="output directory (default: site/data)")
    build.add_argument("--cache", default=".cache", help="where downloads are kept")
    build.add_argument("--schools", help="a Get Information about Schools CSV instead of downloading one")
    build.add_argument("--collisions", dest="collision_file", help="a STATS19 collisions CSV")
    build.add_argument("--casualties", dest="casualty_file", help="a STATS19 casualties CSV")
    build.add_argument(
        "--radius", type=float, default=RADIUS, help="radius around each school in metres (500)"
    )
    build.set_defaults(func=cmd_build)
    args = parser.parse_args(argv)
    if getattr(args, "radius", 1) <= 0:
        parser.error("--radius must be positive")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
