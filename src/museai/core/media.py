"""Local media storage for generated images/videos and helpers for image inputs."""

from __future__ import annotations

import base64
import logging
import mimetypes
import re
import struct
import subprocess
import tempfile
import uuid
from pathlib import Path

import httpx

from ..errors import InvalidRequest, NotFound

log = logging.getLogger(__name__)

# Frames for the still check: small enough that film grain averages out.
_STILL_SIDE = 96
_STILL_FPS = 4
# A clip is still when no frame gets past both of these, compared with the first one: the mean
# pixel difference (grey levels) and the share of pixels that changed a lot (by more than 25).
# Measured 2026-12-27: frozen pictures with grain or steam stay under 2.1 and 0.7 %, calm real clips
# (one small dancer in a static wide shot) reach 2.8 and 2.7 %.
STILL_MEAN = 2.5
STILL_STRONG = 0.013

_EXT_BY_MIME = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
    "application/zip": ".zip",
}
_SAFE_NAME = re.compile(r"^[A-Za-z0-9_\-]+\.[A-Za-z0-9]+$")


def mp4_complete(data: bytes) -> bool:
    """True when ``data`` is a whole MP4/MOV: its top-level boxes end exactly at the end of the
    data and include ``moov`` and ``mdat``. A download cut short ends mid-box or lacks ``moov``
    ("moov atom not found"), which no player or ffmpeg can open."""
    pos, n, kinds = 0, len(data), set()
    while pos < n:
        if pos + 8 > n:
            return False
        size, kind = struct.unpack(">I4s", data[pos:pos + 8])
        head = 8
        if size == 1:
            if pos + 16 > n:
                return False
            size, head = struct.unpack(">Q", data[pos + 8:pos + 16])[0], 16
        elif size == 0:
            size = n - pos
        if size < head or pos + size > n:
            return False
        kinds.add(kind)
        pos += size
    return {b"moov", b"mdat"} <= kinds


def motion(frames: list[bytes]) -> tuple[float, float]:
    """How far a clip gets from its first grey frame, over all later frames: the largest mean
    pixel difference and the largest share of strongly changed pixels. A change of overall
    brightness (flicker, fade of the light) is taken out."""
    first, n = frames[0], len(frames[0])
    base, mean, strong = sum(first), 0.0, 0.0
    for frame in frames[1:]:
        shift = round((sum(frame) - base) / n)
        diff = [abs(b - a - shift) for a, b in zip(first, frame, strict=True)]
        mean = max(mean, sum(diff) / n)
        strong = max(strong, sum(d > 25 for d in diff) / n)
    return mean, strong


def is_still(data: bytes) -> bool:
    """True when the video is one picture all the way through, even with grain or a little steam
    on top. False when that cannot be checked (no ffmpeg, unreadable file): never fail a job on
    a guess. Blocking: call it off the event loop."""
    size = _STILL_SIDE * _STILL_SIDE
    try:
        with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
            f.write(data)
            f.flush()
            raw = subprocess.run(
                ["ffmpeg", "-v", "error", "-i", f.name, "-vf",
                 f"fps={_STILL_FPS},scale={_STILL_SIDE}:{_STILL_SIDE}:flags=area,format=gray",
                 "-f", "rawvideo", "-"],
                capture_output=True, timeout=60, check=True).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("cannot check the video for a still picture: %s", exc)
        return False
    frames = [raw[i:i + size] for i in range(0, len(raw) - size + 1, size)]
    if len(frames) < 2:
        return False
    mean, strong = motion(frames)
    return mean < STILL_MEAN and strong < STILL_STRONG


class MediaStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, data: bytes, mime: str, prefix: str = "m") -> str:
        ext = _EXT_BY_MIME.get(mime.split(";")[0].strip().lower(), ".bin")
        name = f"{prefix}_{uuid.uuid4().hex[:16]}{ext}"
        (self.root / name).write_bytes(data)
        return name

    def path_of(self, name: str) -> Path:
        if not _SAFE_NAME.match(name):
            raise NotFound("media not found")
        p = self.root / name
        if not p.is_file():
            raise NotFound("media not found")
        return p

    @staticmethod
    def mime_of(name: str) -> str:
        return mimetypes.guess_type(name)[0] or "application/octet-stream"


async def load_image_ref(ref: str, *, timeout: float = 20.0) -> tuple[bytes, str]:
    """Decode a data URL or download an http(s) URL. Returns ``(bytes, mime)``."""
    ref = ref.strip()
    if ref.startswith("data:"):
        header, _, payload = ref.partition(",")
        mime = header[5:].split(";")[0] or "image/png"
        try:
            return base64.b64decode(payload), mime
        except ValueError as exc:
            raise InvalidRequest("invalid base64 image data") from exc
    if ref.startswith(("http://", "https://")):
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            resp = await client.get(ref)
            resp.raise_for_status()
            mime = resp.headers.get("content-type", "image/png").split(";")[0]
            return resp.content, mime
    try:
        return base64.b64decode(ref, validate=True), "image/png"
    except ValueError as exc:
        raise InvalidRequest("image must be a data URL, http(s) URL or base64 string") from exc
