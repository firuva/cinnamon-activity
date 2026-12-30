"""Read currently playing media metadata, progress and cover art from MPRIS players."""

import base64
import hashlib
import io
import json
import re
import subprocess
import tempfile
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

UPLOAD_URL = "https://pomf2.lain.la/upload.php"
_ART_CACHE: dict[tuple, str | None] = {}
_SQUARE_CACHE: dict[str, str] = {}
_TRACK_START: dict[tuple, float] = {}
_LAST_POSITION: dict[tuple, tuple[int, float]] = {}

VIDEO_HOSTS = ("youtube.com", "youtu.be", "ytimg.com", "rutube.ru", "vk.com/video", "twitch.tv")


@dataclass(frozen=True)
class MediaInfo:
    title: str
    artist: str | None = None
    position: int = 0          # microseconds
    length: int | None = None  # microseconds
    art_url: str | None = None
    is_video: bool = False

    @property
    def label(self) -> str:
        if self.is_video:
            return f"{self.title}" + (f" — {self.artist}" if self.artist else "")
        return f"♪ {self.title}" + (f" — {self.artist}" if self.artist else "")

    @property
    def progress(self) -> str | None:
        if not self.length or self.length <= 0:
            return None
        width = 14
        ratio = min(1.0, max(0.0, self.position / self.length))
        filled = round(ratio * width)
        head = ">" if 0 < filled < width else ""
        bar = "=" * filled + head + "-" * (width - filled - len(head))
        return f"{format_clock(self.position)} / {format_clock(self.length)}  [{bar}]"

    @property
    def start_timestamp(self) -> int:
        """Unix time when the current track/video started, for Discord's live timer."""
        return int(time.time() - self.position // 1_000_000)


def format_clock(microseconds: int) -> str:
    seconds = max(0, microseconds // 1_000_000)
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def _decode_bus_string(value: str) -> str:
    raw = bytearray()
    index = 0
    while index < len(value):
        if value[index] == "\\" and index + 3 < len(value) and all(
            char in "01234567" for char in value[index + 1 : index + 4]
        ):
            raw.append(int(value[index + 1 : index + 4], 8))
            index += 4
        elif value[index] == "\\" and index + 1 < len(value):
            raw.extend(value[index + 1].encode("utf-8"))
            index += 2
        else:
            raw.extend(value[index].encode("utf-8"))
            index += 1
    return raw.decode("utf-8", errors="replace")


def _bus_string(raw: str, field: str) -> str | None:
    match = re.search(rf'"{field}" s "((?:\\.|[^"\\])*)"', raw)
    return _decode_bus_string(match.group(1)) if match else None


def _bus_int(raw: str, field: str) -> int | None:
    match = re.search(rf'"{field}" [xi] (-?\d+)', raw)
    return int(match.group(1)) if match else None


def _bus_get(player: str, prop: str) -> str | None:
    try:
        return subprocess.check_output(
            [
                "busctl", "--user", "get-property", player,
                "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player", prop,
            ],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=2,
        )
    except (FileNotFoundError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return None


def _download(url: str) -> bytes | None:
    try:
        return subprocess.check_output(
            ["curl", "-sSL", "--max-time", "15", url],
            stderr=subprocess.DEVNULL,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def upload_image(data: bytes, suffix: str = ".png") -> str | None:
    """Upload an image to a free image host so Discord can fetch it by HTTPS."""
    mime = "image/jpeg" if suffix.lower() in (".jpg", ".jpeg") else "image/png"
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix) as tmp:
            tmp.write(data)
            tmp.flush()
            output = subprocess.check_output(
                [
                    "curl", "-sS", "--max-time", "20",
                    "-F", f"files[]=@{tmp.name};type={mime}",
                    UPLOAD_URL,
                ],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=25,
            )
        return json.loads(output)["files"][0]["url"]
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError):
        return None


def _resolve_art_url(raw_url: str) -> str | None:
    if raw_url.startswith(("https://", "http://")):
        return raw_url

    if raw_url.startswith("file://"):
        path = Path(urllib.parse.unquote(urllib.parse.urlparse(raw_url).path))
        try:
            stat = path.stat()
        except OSError:
            return None
        key = ("file", str(path), stat.st_mtime_ns, stat.st_size)
        if key not in _ART_CACHE:
            try:
                _ART_CACHE[key] = upload_image(path.read_bytes())
            except OSError:
                _ART_CACHE[key] = None
        return _ART_CACHE[key]

    if raw_url.startswith("data:"):
        header, _, encoded = raw_url.partition(",")
        if ";base64" not in header or not encoded:
            return None
        try:
            data = base64.b64decode(encoded)
        except ValueError:
            return None
        key = ("data", hashlib.sha256(data).hexdigest())
        if key not in _ART_CACHE:
            suffix = ".jpg" if "jpeg" in header else ".png"
            _ART_CACHE[key] = upload_image(data, suffix)
        return _ART_CACHE[key]

    return None


def _square_art(art_url: str) -> str:
    """Zoom a widescreen thumbnail to fill a square icon with modest black bars."""
    if art_url in _SQUARE_CACHE:
        return _SQUARE_CACHE[art_url]
    data = _download(art_url)
    if not data:
        return art_url
    try:
        icon = 512
        content_h = 400
        image = Image.open(io.BytesIO(data)).convert("RGB")
        scale = max(content_h / image.height, icon / image.width)
        image = image.resize(
            (round(image.width * scale), round(image.height * scale)),
            Image.Resampling.LANCZOS,
        )
        left = (image.width - icon) // 2
        top = (image.height - content_h) // 2
        image = image.crop((left, top, left + icon, top + content_h))
        canvas = Image.new("RGB", (icon, icon), (0, 0, 0))
        canvas.paste(image, (0, (icon - content_h) // 2))
        buffer = io.BytesIO()
        canvas.save(buffer, format="PNG", optimize=True)
        hosted = upload_image(buffer.getvalue())
        result = hosted or art_url
    except (OSError, ValueError):
        result = art_url
    _SQUARE_CACHE[art_url] = result
    return result


def current_media() -> MediaInfo | None:
    """Return the first playing MPRIS track/video with position, length and cover art."""
    try:
        names = subprocess.check_output(
            ["busctl", "--user", "list", "--no-pager"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=2,
        )
    except (FileNotFoundError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return None

    players = [
        line.split()[0]
        for line in names.splitlines()
        if "org.mpris.MediaPlayer2." in line
    ]
    for player in players:
        status = _bus_get(player, "PlaybackStatus")
        if not status or '"Playing"' not in status:
            continue
        metadata = _bus_get(player, "Metadata")
        if not metadata:
            continue
        title = _bus_string(metadata, "xesam:title")
        if not title:
            continue
        artist = _bus_string(metadata, "xesam:artist")
        length = _bus_int(metadata, "mpris:length")
        url = _bus_string(metadata, "xesam:url")
        art = _bus_string(metadata, "mpris:artUrl")
        is_video = any(host in (url or "") or host in (art or "") for host in VIDEO_HOSTS)

        key = (player, title, length)
        now_mono = time.monotonic()
        started = _TRACK_START.setdefault(key, now_mono)
        elapsed_us = int((now_mono - started) * 1_000_000)

        position_raw = _bus_get(player, "Position")
        reported = None
        if position_raw:
            match = re.search(r"\bx (-?\d+)", position_raw)
            if match:
                reported = int(match.group(1))
        prev = _LAST_POSITION.get(key)
        stuck = (
            prev is not None
            and reported == prev[0]
            and now_mono - prev[1] > 5
            and elapsed_us > reported + 3_000_000
        )
        if reported is None or reported < 0 or (reported == 0 and elapsed_us > 2_000_000) or stuck:
            position = elapsed_us
        else:
            position = reported
            _LAST_POSITION[key] = (reported, now_mono)

        art_url = _resolve_art_url(art) if art else None
        if art_url and is_video:
            art_url = _square_art(art_url)
        return MediaInfo(
            title=title[:128],
            artist=artist[:128] if artist else None,
            position=position,
            length=length,
            art_url=art_url,
            is_video=is_video,
        )
    return None
