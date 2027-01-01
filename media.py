"""Read currently playing media metadata, progress and cover art from MPRIS players."""

import re
from urllib.parse import parse_qs, urlsplit
import subprocess
import time
from dataclasses import dataclass

_TRACK_START = {}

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
    def start_timestamp(self) -> int:
        """Unix time when the current track/video started, for Discord's live timer."""
        return int(time.time() - self.position // 1_000_000)


def youtube_cover(url, art):
    for raw in (url, art):
        try:
            u = urlsplit(raw or '')
            host = u.hostname or ''
            parts = u.path.strip('/').split('/')
            vid = ''
            if host == 'youtu.be':
                vid = parts[0]
            elif host == 'youtube.com' or host.endswith(('.youtube.com', '.youtube-nocookie.com')):
                if parts[0] == 'watch':
                    vid = parse_qs(u.query).get('v', [''])[0]
                elif len(parts) > 1 and parts[0] in ('live', 'embed', 'shorts', 'v'):
                    vid = parts[1]
            elif host.endswith('.ytimg.com') and len(parts) > 1 and parts[0] in ('vi','vi_webp'):
                vid = parts[1]
            if re.fullmatch(r'[a-zA-Z0-9_-]{11}', vid):
                return f'https://i.ytimg.com/vi/{vid}/hqdefault.jpg'
        except ValueError:
            continue
    return None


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
        if not artist:
            match = re.search(r'"xesam:artist" as \d+ "([^"]+)"', metadata)
            artist = _decode_bus_string(match.group(1)) if match else None
        length = _bus_int(metadata, "mpris:length")
        url = _bus_string(metadata, "xesam:url")
        art = _bus_string(metadata, "mpris:artUrl")
        cover = youtube_cover(url, art)
        is_video = bool(cover) or any(host in (url or "") or host in (art or "") for host in VIDEO_HOSTS)

        key = (player, title, length)
        now_mono = time.monotonic()
        if key not in _TRACK_START:
            _TRACK_START.clear()
        started = _TRACK_START.setdefault(key, now_mono)
        elapsed_us = int((now_mono - started) * 1_000_000)

        position_raw = _bus_get(player, "Position")
        reported = None
        if position_raw:
            match = re.search(r"\bx (-?\d+)", position_raw)
            if match:
                reported = int(match.group(1))
        position = reported if reported is not None and reported >= 0 else elapsed_us
        if length and length > 0:
            position = min(length, position)
        art_url = art if art and art.startswith("https://") else None
        if not is_video:
            title = re.sub(r"(?i)\.(mp3|flac|m4a|wav|ogg|opus|aac|wma|aiff)$", "", title.strip()).strip() or title
        return MediaInfo(
            title=title[:128],
            artist=artist[:128] if artist else None,
            position=position,
            length=length,
            art_url=cover or art_url,
            is_video=is_video,
        )
    _TRACK_START.clear()
    return None
