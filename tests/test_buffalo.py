import gzip
import io
import json
import sqlite3
import urllib.request
import zipfile

import pytest

from buffalo.build import HERE, export, merge, populate
from buffalo.sample import MB, RemoteZip, sample


def test_stream_zip_to_sqlite(tmp_path, monkeypatch):
    Image = pytest.importorskip("PIL.Image")
    buf = io.BytesIO()
    Image.new("RGB", (1200, 400), "purple").save(buf, "PNG")
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("ignore.mp4", b"0" * (10 * MB))
        z.writestr("../../road.png", buf.getvalue(), compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("bad.jpg", b"invalid")

    reads = []

    def request(req, timeout):
        a, b = map(int, req.get_header("Range")[6:].split("-"))
        reads.append(b - a + 1)
        data = archive.getbuffer()
        response = io.BytesIO(data[a : b + 1])
        response.status = 206
        response.headers = {"Content-Range": f"bytes {a}-{b}/{len(data)}"}
        return response

    monkeypatch.setattr(urllib.request, "urlopen", request)
    monkeypatch.setattr(zipfile.ZipFile, "extract", lambda *a: pytest.fail("extracted"))
    monkeypatch.setattr(
        zipfile.ZipFile, "extractall", lambda *a: pytest.fail("extracted")
    )
    db = sqlite3.connect(tmp_path / "frames.db")
    remote = RemoteZip("https://example.invalid/file.zip")
    assert sample(db, remote, 1, member="road.png") == 1
    assert sum(reads) < MB
    (jpeg,) = db.execute("SELECT jpeg FROM frames").fetchone()
    assert Image.open(io.BytesIO(jpeg)).size == (800, 267)
    assert list(tmp_path.iterdir()) == [tmp_path / "frames.db"]


def test_mp4_in_zip(tmp_path):
    av = pytest.importorskip("av")
    pytest.importorskip("PIL.Image")
    buf = io.BytesIO()
    with av.open(buf, "w", format="mp4") as movie:
        stream = movie.add_stream("mpeg4", rate=4)
        stream.codec_context.width, stream.codec_context.height = 160, 90
        for _ in range(8):
            frame = av.VideoFrame(160, 90, "yuv420p")
            for plane in frame.planes:
                plane.update(bytes(plane.buffer_size))
            movie.mux(stream.encode(frame))
        movie.mux(stream.encode())
    path = tmp_path / "test.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("road.mp4", buf.getvalue())
    db = sqlite3.connect(":memory:")
    assert sample(db, path, 3, 0.5) == 3
    assert list(db.execute("SELECT seconds FROM frames ORDER BY seconds")) == [
        (0,),
        (0.5,),
        (1,),
    ]
    assert list(tmp_path.iterdir()) == [path]


def test_merge_keeps_distinct_reports_and_time_gaps():
    def report(key, day=1, street="Main", x=-78.85, kind="Pothole"):
        return [key, f"2024-01-{day:02}T12:00:00", street, kind, x, 42.9, "Closed"]

    rows = [
        report("a"),
        report("b", 2, "MAIN ", -78.8501),
        report("c", 3, "Elm"),
        report("d", 4, x=-78.853),
        report("e", 5, kind="Crack"),
        report("f", 20),
    ]
    result = merge(reversed(rows + [rows[0]]))
    assert [[r[0] for r in group] for group in result] == [
        ["a", "b"],
        ["c"],
        ["d"],
        ["e"],
        ["f"],
    ]


def test_export(tmp_path):
    db = sqlite3.connect(":memory:")
    with gzip.open(HERE / "city.json.gz") as file:
        data = json.load(file)
    populate(db, data)
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    assert db.execute("SELECT count(*) FROM reports").fetchone()[0] == len(
        data["reports"]
    )
    assert db.execute("SELECT count(*) FROM hazards").fetchone()[0] < len(
        data["reports"]
    )
    assert set(r[0] for r in data["context"]) == {
        "511NY",
        "Cameras",
        "Bridges",
        "Crashes",
    }
    db.execute("INSERT INTO frames VALUES(?,?,?)", ("</script><script>", 0, b"test"))
    path = tmp_path / "demo.html"
    export(db, path)
    html = path.read_text()
    assert "__CITY__" not in html and html.count("</script>") == 1
    assert "dGVzdA==" in html and "object-fit" in html
    assert "Review 311 draft" in html and "<script src=" not in html
