"""Read selected ZIP members without staging media on disk."""

import io
import urllib.request
import zipfile
from pathlib import Path

MB = 1024**2


class Seekable(io.RawIOBase):
    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        self.pos = (0, self.pos, self.size)[whence] + offset
        if self.pos < 0:
            raise IOError("Negative seek")
        return self.pos


class RemoteZip(Seekable):
    def __init__(self, url):
        self.url = url
        self.pos = self.start = 0
        self.buf = b""
        with self.request(0, 0) as response:
            self.size = int(response.headers["Content-Range"].split("/")[-1])

    def request(self, start, end):
        req = urllib.request.Request(
            self.url, headers={"Range": f"bytes={start}-{end}"}
        )
        response = urllib.request.urlopen(req, timeout=90)
        if response.status != 206 or not response.headers.get(
            "Content-Range", ""
        ).startswith(f"bytes {start}-{end}/"):
            response.close()
            raise IOError("Server did not honor byte range")
        return response

    def read(self, n=-1):
        if n < 0:
            n = self.size - self.pos
        if n > 16 * MB:
            raise IOError("ZIP metadata too large")
        result = bytearray()
        while len(result) < n and self.pos < self.size:
            if not self.start <= self.pos < self.start + len(self.buf):
                end = min(self.size, self.pos + 8 * MB) - 1
                for attempt in range(4):
                    try:
                        with self.request(self.pos, end) as r:
                            buf = r.read(8 * MB)
                        if len(buf) != end - self.pos + 1:
                            raise IOError("Short read")
                        break
                    except IOError:
                        if attempt == 3:
                            raise
                self.buf, self.start = buf, self.pos
            i = self.pos - self.start
            part = self.buf[i : i + n - len(result)]
            result.extend(part)
            self.pos += len(part)
        return bytes(result)


class Movie(Seekable):
    """Keep video prefix and trailing MP4 index. Never seek through the gap."""

    def __init__(self, stream, size):
        self.size = size
        self.pos = 0
        self.head = b"".join(stream.read(MB) for _ in range(64))
        self.tail = b""
        if size > len(self.head) and b"moov" not in self.head[:MB]:
            while True:
                block = stream.read(MB)
                if not block:
                    break
                self.tail = self.tail[-7 * MB :] + block

    def read(self, n):
        if self.pos < len(self.head):
            data = self.head[self.pos : self.pos + n]
        elif self.pos >= self.size - len(self.tail):
            i = self.pos - self.size + len(self.tail)
            data = self.tail[i : i + n]
        else:
            return b""
        self.pos += len(data)
        return data


def frames(stream, info):
    from PIL import Image

    if info.filename.lower().endswith((".jpg", ".jpeg", ".png")):
        if info.file_size <= 8 * MB:
            with Image.open(io.BytesIO(stream.read(8 * MB))) as image:
                yield 0, image.convert("RGB")
        return
    import av

    with av.open(Movie(stream, info.file_size), format="mp4") as video:
        for frame in video.decode(video=0):
            yield frame.time or 0, frame.to_image()


def sample(db, archive, limit=12, interval=1, member=None):
    if limit <= 0 or interval < 0:
        raise ValueError("Expected a positive limit and nonnegative interval")
    db.execute(
        "CREATE TABLE IF NOT EXISTS frames(source TEXT, seconds REAL, jpeg BLOB, PRIMARY KEY(source,seconds))"
    )
    count = 0
    with zipfile.ZipFile(archive) as z, db:
        for info in z.infolist():
            if member and Path(info.filename).name != member:
                continue
            if not info.filename.lower().endswith((".mp4", ".jpg", ".jpeg", ".png")):
                continue
            last = -interval
            with z.open(info) as stream:
                for seconds, image in frames(stream, info):
                    if seconds - last < interval:
                        continue
                    image.thumbnail((800, 600))
                    out = io.BytesIO()
                    image.save(out, "JPEG", quality=82)
                    db.execute(
                        "INSERT OR REPLACE INTO frames VALUES (?,?,?)",
                        (info.filename, seconds, out.getvalue()),
                    )
                    last = seconds
                    count += 1
                    if count >= limit:
                        return count
    return count
