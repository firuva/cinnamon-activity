"""Discord Rich Presence for Linux uptime, foreground apps, and MPRIS."""

import sys
import json
import os
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from pypresence import ActivityType, StatusDisplayType
from discord_link import Presence

from media import MediaInfo, current_media
from settings import Settings, CONFIG, save
import updater
from modes import lines
from tray import TrayController

CLIENT_ID = "1587272745903853693"
from focus import Focus
POLL_SECONDS = 0.5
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


SELF_WINDOW = ActiveApp("Cinnamon Activity", "cinnamon-activity")


def active_app() -> ActiveApp | None:
    """Return the active X11 application using its stable WM_CLASS."""
    try:
        window_id = subprocess.check_output(
            ["xdotool", "getactivewindow"], text=True, stderr=subprocess.DEVNULL, timeout=0.6, errors="replace"
        ).strip()
        windows = subprocess.check_output(
            ["wmctrl", "-lxp"], text=True, stderr=subprocess.DEVNULL, timeout=0.6, errors="replace"
        ).splitlines()
    except (OSError, subprocess.SubprocessError):
        return None

    try:
        active_id = int(window_id)
    except ValueError:
        return None

    for line in windows:
        parts = line.split(None, 5)
        if len(parts) < 5:
            continue
        try:
            if int(parts[0], 16) != active_id:
                continue
        except ValueError:
            continue
        wm_class = parts[3].lower()
        if parts[2] == str(os.getpid()) or any(
            part.replace("-", "").replace("_", "") == "cinnamonactivity"
            for part in wm_class.split(".")
        ):
            return SELF_WINDOW
        app_id = parts[3].split(".")[-1].lower()
        if "nemo-desktop" in wm_class or not app_id:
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
    layout='classic', mini_icon=True,
) -> None:
    uptime = uptime_label()
    large_image = os.getenv("DISCORD_IDLE_ASSET") or ASSETS["large"]
    large_text = OS_LABEL
    small_image = None
    small_text = None
    if mini_icon and app is not None and media is None:
        small_image = (
            os.getenv(f"DISCORD_ASSET_{app.app_id.upper()}")
            or ASSETS["small"].get(app.app_id)
            or ASSETS["default_small"]
        )
        small_text = app.name[:128]

    if media is not None:
        # Music: title + progress bar; video: title + author. Both get a live timer.
        details = media.title[:128] if media.is_video else f"♪ {media.title}"[:128]
        state = media.artist[:128] if media.artist else None
        rpc.update(
            buttons=updater.buttons(),
            activity_type=ActivityType.WATCHING if media.is_video else ActivityType.LISTENING,
            details=details,
            state=state,
            start=media.start_timestamp,
            end=(media.start_timestamp + max(1, media.length // 1_000_000)
                 if media.length and media.length > 0 else None),
            large_image=media.art_url or large_image,
            large_text=((media.artist or large_text) if media.art_url else large_text)[:128],
            small_image=small_image,
            small_text=small_text,
        )
        return

    if app is None:
        rpc.update(
            buttons=updater.buttons(),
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
    details, state = lines(layout, app.name, uptime, format_duration(elapsed))
    rpc.update(
        buttons=updater.buttons(),
        activity_type=ActivityType.PLAYING,
        status_display_type=StatusDisplayType.DETAILS if layout == 'compact' else None,
        details=details,
        state=state,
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


def run() -> None:
    enabled, stop = threading.Event(), threading.Event()
    enabled.set()
    cfg = Settings()
    cfg.private = cfg.private or "--private" in sys.argv
    tray = TrayController(enabled, stop, cfg)
    tray.start()
    snapshot = None

    def poll_media():
        nonlocal snapshot
        while not stop.is_set():
            try:
                item = current_media() if enabled.is_set() and cfg.data["media"] and not cfg.private else None
                snapshot = (time.monotonic(), item)
            except Exception as exc:
                snapshot = None
                print('MPRIS:', type(exc).__name__, flush=True)
            stop.wait(0.75)

    threading.Thread(target=poll_media, daemon=True).start()
    focus = Focus()
    rpc = last = None
    previous_start = 0
    retry = refreshed = 0
    try:
        while not stop.is_set():
            now = time.monotonic()
            raw = active_app()
            own = raw is SELF_WINDOW
            if own:
                raw = focus.app
            mode = cfg.observe(raw)
            data = snapshot
            media = data[1] if cfg.data['media'] and data and now-data[0]<7 else None
            if mode == 'hidden':
                enabled.clear()
                snapshot = app = started = media = None
                focus = Focus()
            else:
                enabled.set()
                app, started = focus.sample(raw, time.monotonic())
                if mode == 'afk' and not media:
                    app = started = None
            cfg.count(None if own else app,mode)
            layout, mini = cfg.data["layout"], cfg.data["mini_icon"]
            signature = (app.app_id if app else None, started,
                         (media.label, media.art_url, media.is_video, media.length) if media else None, mode, updater.PUBLIC_VERSION, layout, mini)
            seek = media and last and last[2] and abs(media.start_timestamp - previous_start) > 2
            if rpc is not None and rpc.disconnected():
                cfg.view = None
                rpc.close()
                rpc = last = None
                retry = 0
            # Don't refresh the previous compact status just before a new focus commits.
            periodic = now - refreshed >= 10
            if layout == 'compact' and not media and focus.pending is not None:
                periodic = False
            if now >= retry and (last != signature or seek or periodic):
                try:
                    if rpc is None:
                        rpc = Presence(CLIENT_ID)
                        rpc.connect()
                    if mode == 'hidden':
                        rpc.clear()
                    elif mode == 'afk' and not media:
                        rpc.update(buttons=updater.buttons(), details='AFK · Отошёл', large_image=ASSETS['large'])
                    else:
                        publish(rpc, app, started, media, layout, mini)
                    previous_start = media.start_timestamp if media else 0
                    last, refreshed = signature, now
                except Exception as exc:
                    print('Discord IPC:', type(exc).__name__, flush=True)
                    if rpc is not None:
                        rpc.close()
                    rpc = last = None
                    retry = time.monotonic() + 1.5
            cfg.view = (rpc.profile, mode, app, media, started, uptime_label(), format_duration(int(time.monotonic()-(started or time.monotonic())))) if rpc is not None else None
            stop.wait(POLL_SECONDS)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        tray.stop()
        if cfg.data["stats"]:
            save(CONFIG,cfg.data)
        if rpc is not None:
            close_rpc(rpc)


    if tray.restart_requested is True:
        updater.restart(cfg.private)


if __name__ == "__main__":
    if '--check-update' in sys.argv:
        from gi.repository import Gtk
        if not Gtk.init_check()[0]:
            raise SystemExit(1)
        Gtk.Window().destroy()
    else:
        run()
