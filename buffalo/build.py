"""Build the Buffalo SQLite file and single-file, offline viewer."""

import argparse
import base64
import gzip
import json
import math
import sqlite3
from datetime import datetime
from pathlib import Path

from .sample import RemoteZip, sample

HERE = Path(__file__).parent


def merge(reports):
    """Group same-street reports within 30 m and seven days of a fixed anchor."""
    groups = []
    seen = set()
    for report in sorted(reports, key=lambda r: (r[1], r[0])):
        key, stamp, street, kind, x, y, status = report
        if key in seen:
            continue
        seen.add(key)
        for group in reversed(groups):
            anchor = group[0]
            if (
                datetime.fromisoformat(stamp) - datetime.fromisoformat(anchor[1])
            ).total_seconds() > 604800:
                break
            if (street.strip().casefold(), kind) != (
                anchor[2].strip().casefold(),
                anchor[3],
            ):
                continue
            if (
                math.hypot(
                    (x - anchor[4]) * 111320 * math.cos(math.radians(y)),
                    (y - anchor[5]) * 111320,
                )
                <= 30
            ):
                group.append(report)
                report = None
                break
        if report is not None:
            groups.append([report])
    return groups


def populate(db, data):
    db.executescript("""
        CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE roads(name TEXT, class TEXT, coordinates TEXT);
        CREATE TABLE water(coordinates TEXT);
        CREATE TABLE boundary(coordinates TEXT);
        CREATE TABLE weather(day TEXT PRIMARY KEY, mean_f REAL, precipitation_in REAL);
        CREATE TABLE context(layer TEXT, longitude REAL, latitude REAL, title TEXT, detail TEXT);
        CREATE TABLE hazards(id TEXT PRIMARY KEY, street TEXT, kind TEXT, longitude REAL, latitude REAL);
        CREATE TABLE reports(case_id TEXT PRIMARY KEY, created TEXT, street TEXT, kind TEXT,
            longitude REAL, latitude REAL, status TEXT, hazard_id TEXT REFERENCES hazards(id));
        CREATE TABLE frames(source TEXT, seconds REAL, jpeg BLOB, PRIMARY KEY(source,seconds));
    """)
    db.execute("INSERT INTO metadata VALUES('bounds',?)", (json.dumps(data["bounds"]),))
    db.executemany(
        "INSERT INTO roads VALUES(?,?,?)",
        ((n, c, json.dumps(p)) for n, c, p in data["roads"]),
    )
    for table in ["water", "boundary"]:
        db.executemany(
            f"INSERT INTO {table} VALUES(?)",
            ((json.dumps(p),) for _, _, p in data[table]),
        )
    db.executemany("INSERT INTO context VALUES(?,?,?,?,?)", data["context"])
    db.executemany(
        "INSERT INTO weather VALUES(?,?,?)",
        ((d, *v) for d, v in data["weather"].items()),
    )
    for group in merge(data["reports"]):
        key, _, street, kind, x, y, _ = group[0]
        db.execute("INSERT INTO hazards VALUES(?,?,?,?,?)", (key, street, kind, x, y))
        db.executemany(
            "INSERT INTO reports VALUES(?,?,?,?,?,?,?,?)", ((*r, key) for r in group)
        )
    db.commit()


def export(db, target):
    data = {
        "bounds": json.loads(
            db.execute("SELECT value FROM metadata WHERE key='bounds'").fetchone()[0]
        ),
        "roads": [
            [n, c, json.loads(p)] for n, c, p in db.execute("SELECT * FROM roads")
        ],
        "weather": {d: [t, r] for d, t, r in db.execute("SELECT * FROM weather")},
        "context": list(db.execute("SELECT * FROM context")),
        "reports": list(db.execute("SELECT * FROM reports ORDER BY created,case_id")),
        "frames": [
            [s, t, base64.b64encode(j).decode()]
            for s, t, j in db.execute("SELECT * FROM frames ORDER BY source,seconds")
        ],
    }
    for table in ["boundary", "water"]:
        data[table] = [
            json.loads(p) for p, in db.execute(f"SELECT coordinates FROM {table}")
        ]
    payload = json.dumps(data, separators=(",", ":")).replace("<", r"\u003c")
    target.write_text(
        (HERE / "viewer.html").read_text(encoding="utf8").replace("__CITY__", payload),
        encoding="utf8",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--zip")
    source.add_argument("--frames-db", type=Path)
    parser.add_argument("--member", default="Video 3 Morning.mp4")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    target = args.output / "roadwatch_buffalo.db"
    temp = target.with_suffix(".db.part")
    if temp.exists():
        raise FileExistsError(temp)
    db = sqlite3.connect(temp)
    try:
        with gzip.open(HERE / "city.json.gz") as file:
            populate(db, json.load(file))
        if args.zip:
            archive = (
                RemoteZip(args.zip) if args.zip.startswith("https://") else args.zip
            )
            if not sample(db, archive, 10, 0.5, args.member):
                raise ValueError("No matching frames")
        elif args.frames_db:
            with sqlite3.connect(
                args.frames_db.resolve().as_uri() + "?mode=ro", uri=True
            ) as old:
                db.executemany(
                    "INSERT INTO frames VALUES(?,?,?)",
                    old.execute("SELECT * FROM frames LIMIT 100"),
                )
            db.commit()
        export(db, args.output / "RoadWatch_Buffalo_Demo.html")
    except BaseException:
        db.close()
        temp.unlink(missing_ok=True)
        raise
    db.close()
    temp.replace(target)


if __name__ == "__main__":
    main()
