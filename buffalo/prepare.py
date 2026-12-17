"""Prepare a compact, media-free public data snapshot from the documented inputs."""

import csv
import gzip
import io
import json
import re
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import shapefile

west, south, east, north = -78.96, 42.82, -78.79, 42.97


def inside(x, y):
    return west <= x <= east and south <= y <= north


def paths(path, kind):
    with zipfile.ZipFile(path) as z:
        parts = {
            ext: io.BytesIO(
                z.read(next(i for i in z.namelist() if i.endswith("." + ext)))
            )
            for ext in ("shp", "dbf", "shx")
        }
    for item in shapefile.Reader(**parts).iterShapeRecords():
        shape, rec = item.shape, item.record
        a, b, c, d = shape.bbox
        if c < west or a > east or d < south or b > north:
            continue
        if kind == "boundary" and rec.NAME != "Buffalo":
            continue
        if kind == "water" and int(rec.AWATER) < 8000:
            continue
        for i, start in enumerate(shape.parts):
            end = shape.parts[i + 1] if i + 1 < len(shape.parts) else len(shape.points)
            yield [
                rec.FULLNAME if kind == "roads" else "",
                rec.MTFCC if kind == "roads" else "",
                [[round(x, 5), round(y, 5)] for x, y in shape.points[start:end]],
            ]


def points(coords):
    if isinstance(coords[0], (int, float)):
        yield coords[:2]
    else:
        for part in coords:
            yield from points(part)


def prepare(root):
    data = dict(bounds=[west, south, east, north], reports=[], context=[], weather={})
    for name, filename in [
        ("roads", "roads.zip"),
        ("water", "water"),
        ("boundary", "bound"),
    ]:
        data[name] = list(paths(root / filename, name))
    for r in json.loads((root / "cases").read_text()):
        if not r.get("latitude") or not r.get("longitude"):
            continue
        x, y = float(r["longitude"]), float(r["latitude"])
        if inside(y, x):
            x, y = y, x
        if inside(x, y):
            data["reports"].append(
                [
                    r["casenumber"],
                    r["createddate"][:19],
                    r.get("street") or "Unknown street",
                    "Pothole",
                    x,
                    y,
                    r["status"],
                ]
            )
    with (root / "wx").open() as file:
        for r in csv.DictReader(file):
            data["weather"][r["DATE"]] = [float(r["TEMP"]), float(r["PRCP"])]
    with zipfile.ZipFile(root / "fars") as z, z.open(
        "FARS2023NationalCSV/accident.csv"
    ) as file:
        for r in csv.DictReader(io.TextIOWrapper(file, encoding="latin1")):
            if r["STATE"] != "36":
                continue
            x, y = float(r["LONGITUD"]), float(r["LATITUDE"])
            if inside(x, y):
                data["context"].append(
                    [
                        "Crashes",
                        x,
                        y,
                        r["TWAY_ID"],
                        f"Fatal crash · 2023-{int(r['MONTH']):02}-{int(r['DAY']):02} · FARS {r['ST_CASE']}",
                    ]
                )
    for name in ["brid", "events.json", "cameras.json"]:
        for feature in json.loads((root / name).read_text())["features"]:
            p = feature["properties"]
            coord = next(
                (
                    xy
                    for xy in points(feature["geometry"]["coordinates"])
                    if inside(*xy)
                ),
                None,
            )
            if not coord:
                continue
            if name == "brid":
                detail = [
                    "Bridges",
                    *coord,
                    p["FACILITY_CARRIED_007"],
                    f"Over {p['FEATURES_DESC_006A']} · NBI {p['STRUCTURE_NUMBER_008']}",
                ]
            elif name == "events.json":
                date = (
                    datetime.fromtimestamp(p["startTime"]["time"] / 1000, timezone.utc)
                    .date()
                    .isoformat()
                    + " UTC"
                    if p.get("startTime")
                    else "Undated"
                )
                detail = [
                    "511NY",
                    *coord,
                    p.get("tooltip", "Traffic event"),
                    f"{date} · "
                    + re.sub("<[^>]+>", "", p.get("description", "")).strip(),
                ]
            else:
                detail = ["Cameras", *coord, p["name"], "511NY camera location"]
            data["context"].append(detail)
    return data


if __name__ == "__main__":
    with gzip.open(Path(__file__).with_name("city.json.gz"), "wt") as out:
        json.dump(prepare(Path(sys.argv[1])), out, separators=(",", ":"))
