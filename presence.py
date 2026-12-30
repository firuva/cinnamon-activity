"""Discord Rich Presence for Linux uptime, foreground apps, and MPRIS."""

import json
import os
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from pypresence import ActivityType, Presence

from media import MediaInfo, current_media
from tray import TrayController

CLIENT_ID = "1587272745903853693"
POLL_SECONDS = 3
IDLE_REFRESH_SECONDS = 30

# Large icon stays constant; small icon changes to the active app's hosted PNG.
DEFAULT_ASSETS = {
    "large": "https://pomf2.lain.la/f/7w98fagj.png",
    "default_small": "https://pomf2.lain.la/f/dvu68yna.png",
    "small": {
        "firefox": "https://pomf2.lain.la/f/eobh54cm.png",
        "discord": "https://pomf2.lain.la/f/3u290g76.png",
        "telegramdesktop": "https://pomf2.lain.la/f/x2myd73q.png",
        "nemo": "https://pomf2.lain.la/f/wbg6jmlq.png",
    },
}


def load_assets() -> dict:
    path = Path(__file__).with_name("assets") / "urls.json"
    try:
        with path.open(encoding="utf-8") as assets_file:
            data = json.load(assets_file)
        if isinstance(data, dict) and "large" in data and "small" in data:
            return data
    except (OSError, ValueError):
        pass
    return DEFAULT_ASSETS


ASSETS = load_assets()


def system_label() -> str:
    """OS name and version for the Cinnamon icon tooltip, e.g. 'Linux Mint 22.3 (Zena)'."""
    info = {}
    try:
        with open("/etc/os-release", encoding="utf-8") as os_release:
            for line in os_release:
                key, sep, value = line.partition("=")
                if sep:
                    info[key] = value.strip().strip('"')
    except OSError:
        return "Linux"
    name = info.get("PRETTY_NAME") or info.get("NAME") or "Linux"
    codename = info.get("VERSION_CODENAME")
    if codename and codename.capitalize() not in name:
        name = f"{name} ({codename.capitalize()})"
    return name


OS_LABEL = system_label()


@dataclass(frozen=True)
class ActiveApp:
    name: str
    app_id: str


def system_uptime_seconds() -> int:
    """Read kernel uptime from /proc, preserving sub-second precision until formatting."""
    with open("/proc/uptime", encoding="ascii") as uptime_file:
        return int(float(uptime_file.readline().split()[0]))


def system_boot_timestamp() -> int:
    return int(time.time()) - system_uptime_seconds()


def format_duration(seconds: int) -> str:
    seconds = max(0, seconds)
    days, remainder = divmod(seconds, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, seconds = divmod(remainder, 60)
    clock = f"{hours:02}:{minutes:02}:{seconds:02}"
    return f"{days} д {clock}" if days else clock


def active_app() -> ActiveApp | None:
    """Return the active X11 application using its stable WM_CLASS."""
    try:
        window_id = subprocess.check_output(
            ["xdotool", "getactivewindow"], text=True, stderr=subprocess.DEVNULL
        ).strip()
        windows = subprocess.check_output(
            ["wmctrl", "-lx"], text=True, stderr=subprocess.DEVNULL
        ).splitlines()
    except (FileNotFoundError, subprocess.CalledProcessError):
        return None

    try:
        active_id = int(window_id)
    except ValueError:
        return None

    for line in windows:
        parts = line.split(None, 4)
        if len(parts) < 5:
            continue
        try:
            if int(parts[0], 16) != active_id:
                continue
        except ValueError:
            continue
        app_id = parts[2].split(".")[-1].lower()
        if "nemo-desktop" in parts[2].lower() or not app_id:
            return None
        app_name = {
            "firefox": "Firefox",
            "discord": "Discord",
            "telegramdesktop": "Telegram",
            "zcode": "ZCode",
            "nemo": "Files",
        }.get(app_id, app_id.replace("-", " ").title())
        return ActiveApp(name=app_name[:128], app_id=app_id[:64])
    return None


def elapsed_label(started_at: float) -> str:
    return format_duration(int(time.monotonic() - started_at))


def uptime_label() -> str:
    """System uptime read from /proc, valid even if this script started later."""
    return f"Аптайм: {format_duration(system_uptime_seconds())}"


def publish(
    rpc: Presence,
    app: ActiveApp | None,
    app_started: float | None,
    media: MediaInfo | None,
) -> None:
    uptime = uptime_label()
    large_image = os.getenv("DISCORD_IDLE_ASSET") or ASSETS["large"]
    large_text = OS_LABEL
    small_image = None
    small_text = None
    if app is not None:
        small_image = (
            os.getenv(f"DISCORD_ASSET_{app.app_id.upper()}")
            or ASSETS["small"].get(app.app_id)
            or ASSETS["default_small"]
        )
        small_text = app.name[:128]

    if media is not None:
        # Music: title + progress bar; video: title + author. Both get a live timer.
        details = media.title[:128] if media.is_video else f"♪ {media.title}"[:128]
        state = (
            media.artist[:128] if media.artist else media.progress
        ) if media.is_video else media.progress
        rpc.update(
            activity_type=ActivityType.WATCHING if media.is_video else ActivityType.LISTENING,
            details=details,
            state=state,
            start=media.start_timestamp,
            large_image=media.art_url or large_image,
            large_text=((media.artist or large_text) if media.art_url else large_text)[:128],
            small_image=small_image,
            small_text=small_text,
        )
        return

    if app is None:
        rpc.update(
            activity_type=ActivityType.PLAYING,
            details=uptime,
            state=None,
            start=system_boot_timestamp(),
            large_image=large_image,
            large_text=large_text,
            small_image=None,
            small_text=None,
        )
        return

    elapsed = int(time.monotonic() - (app_started or time.monotonic()))
    rpc.update(
        activity_type=ActivityType.PLAYING,
        details=f"{app.name[:100]} · {uptime}",
        state=f"В приложении: {format_duration(elapsed)}",
        start=int(time.time() - elapsed),
        large_image=large_image,
        large_text=large_text,
        small_image=small_image,
        small_text=small_text,
    )


def close_rpc(rpc: Presence) -> None:
    try:
        rpc.clear()
    except Exception:
        pass
    try:
        rpc.close()
    except Exception:
        pass


def connect_rpc() -> Presence:
    """Wait for the Discord IPC socket, which may start or restart at any time."""
    waiting = False
    while True:
        rpc = Presence(CLIENT_ID)
        try:
            rpc.connect()
            return rpc
        except Exception:
            close_rpc(rpc)
            if not waiting:
                print("Ожидание запуска Discord...", flush=True)
                waiting = True
            time.sleep(5)


def publish_with_reconnect(
    rpc: Presence,
    app: ActiveApp | None,
    app_started: float | None,
    media: MediaInfo | None,
) -> Presence:
    """Reconnect to Discord IPC if the connection drops (e.g. Discord restarted)."""
    try:
        publish(rpc, app, app_started, media)
        return rpc
    except Exception as exc:
        print(
            f"Соединение с Discord потеряно ({type(exc).__name__}), переподключаемся...",
            flush=True,
        )
        close_rpc(rpc)
        new_rpc = connect_rpc()
        print("Переподключено к Discord.", flush=True)
        try:
            publish(new_rpc, app, app_started, media)
        except Exception:
            pass
        return new_rpc


def run() -> None:
    rpc = connect_rpc()
    print("Подключено к Discord. Ctrl+C — выход.", flush=True)

    enabled = threading.Event()
    enabled.set()
    stop = threading.Event()
    tray = TrayController(enabled, stop)
    tray.start()

    previous_app_id: str | None = None
    app_started: float | None = None
    last_idle_refresh = 0.0
    last_idle_uptime: str | None = None
    last_app_refresh = 0.0
    last_published: tuple | None = None
    try:
        while not stop.is_set():
            app = active_app() if enabled.is_set() else None
            app_id = app.app_id if app else None
            if app_id != previous_app_id:
                app_started = time.monotonic() if app else None
                previous_app_id = app_id
                last_published = None

            media = current_media() if enabled.is_set() else None
            now = time.monotonic()
            uptime = format_duration(system_uptime_seconds())
            if app or media:
                label = elapsed_label(app_started or now)
                signature = (
                    app_id,
                    media.label if media else label,
                    media.art_url if media else None,
                    media.position // 1_000_000 if media else None,
                    None if media else uptime,
                )
                if signature != last_published or now - last_app_refresh >= 30:
                    rpc = publish_with_reconnect(rpc, app, app_started, media)
                    last_published = signature
                    last_app_refresh = now
            elif (
                uptime != last_idle_uptime
                or now - last_idle_refresh >= IDLE_REFRESH_SECONDS
                or last_published is not None
            ):
                rpc = publish_with_reconnect(rpc, None, None, None)
                last_published = None
                last_idle_uptime = uptime
                last_idle_refresh = now

            stop.wait(POLL_SECONDS)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        tray.stop()
        close_rpc(rpc)
        print("Активность сброшена.", flush=True)


if __name__ == "__main__":
    run()
