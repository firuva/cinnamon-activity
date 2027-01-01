"""Read currently playing media metadata, progress and cover art from MPRIS players."""

import re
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
    def progress(self) -> str | None:
        if not self.length or self.length <= 0:
            return None
        return f"{format_clock(self.position)} / {format_clock(self.length)}"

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
        is_video = any(host in (url or "") or host in (art or "") for host in VIDEO_HOSTS)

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
        return MediaInfo(
            title=title[:128],
            artist=artist[:128] if artist else None,
            position=position,
            length=length,
            art_url=art_url,
            is_video=is_video,
        )
    _TRACK_START.clear()
    return None
