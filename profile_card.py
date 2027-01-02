import io
from modes import lines
import re
import threading
import urllib.request
from PIL import Image, ImageDraw, ImageOps


def identity(user):
    username = str(user.get('username') or '').strip()
    name = str(user.get('global_name') or username or 'Discord')
    uid, avatar = str(user.get('id')), str(user.get('avatar'))
    url = None
    if re.fullmatch('[0-9]{1,20}', uid):
        if re.fullmatch('(?:a_)?[a-fA-F0-9]{32}', avatar):
            url = f'https://cdn.discordapp.com/avatars/{uid}/{avatar}.png?size=128'
        else:
            disc = str(user.get('discriminator') or '0')
            n = int(disc)%5 if re.fullmatch('[0-9]{1,4}',disc) and int(disc) else (int(uid)>>22)%6
            url = f'https://cdn.discordapp.com/embed/avatars/{n}.png'
    return name, '@'+username if username else '', url


def clock_labels(position, length):
    def stamp(seconds):
        minutes, seconds = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        return (f"{hours}:" if hours else "") + f"{minutes:02}:{seconds:02}"
    elapsed = max(0, min(position, length)) // 1000000
    return stamp(elapsed), "−" + stamp(length // 1000000 - elapsed)


def activity(view):
    if not view:
        return 'Ожидание Discord…', None
    _, mode, app, media = view[:4]
    if mode == 'hidden':
        return 'Активность скрыта', None
    if media:
        ratio = media.position/media.length if media.length and media.length>0 else None
        return ('Смотрит  ·  ' if media.is_video else 'Слушает  ·  ')+media.label, ratio
    if mode == 'afk':
        return 'AFK · Отошёл', None
    return ('В приложении  ·  '+app.name if app else 'Рабочий стол'), None


def avatar_pixels(url):
    req = urllib.request.Request(url,headers={'User-Agent':'CinnamonActivity/1.0 (https://github.com/firuva/cinnamon-activity)'})
    with urllib.request.urlopen(req,timeout=6) as res:
        data = res.read(1024*1024)
    with Image.open(io.BytesIO(data)) as src:
        if max(src.size)>1024:
            raise ValueError('Image too large')
        icon = ImageOps.fit(src.convert('RGBA'),(64,64),method=Image.Resampling.LANCZOS)
        mask = Image.new('L',(256,256))
        ImageDraw.Draw(mask).ellipse((0,0,255,255),fill=255)
        icon.putalpha(mask.resize((64,64),Image.Resampling.LANCZOS))
        return icon.tobytes()


def cover_pixels(url):
    import ipaddress
    import socket
    from urllib.parse import urlsplit
    u = urlsplit(url)
    if u.scheme != 'https' or not u.hostname or u.username is not None or u.port not in (None,443):
        raise ValueError('Invalid artwork URL')
    if not all(ipaddress.ip_address(a[4][0]).is_global for a in socket.getaddrinfo(u.hostname,443)):
        raise ValueError('Non-public artwork')
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None
    with urllib.request.build_opener(NoRedirect).open(url, timeout=5) as response:
        data = response.read(4194305)
    if len(data)>4194304:
        raise ValueError('Artwork too large')
    with Image.open(io.BytesIO(data), formats=('JPEG','PNG','WEBP')) as src:
        if src.width*src.height>12000000:
            raise ValueError('Artwork too large')
        return ImageOps.fit(src.convert('RGBA'),(46,46),method=Image.Resampling.LANCZOS).tobytes()


def tray_pixels(base, color, pixels=None):
    tile = base.copy()
    draw = ImageDraw.Draw(tile)
    if pixels:
        draw.ellipse((31,31,63,63),fill='#191b28')
        badge = Image.frombytes('RGBA',(64,64),pixels).resize((29,29),Image.Resampling.LANCZOS)
        tile.alpha_composite(badge,(33,33))
    if color:
        draw.ellipse((0,41,22,63),fill='#191b28')
        draw.ellipse((2,43,20,61),fill=color)
    return tile.tobytes()


def build_card(tray):
    from gi.repository import Gtk, Gdk, GdkPixbuf, GLib, Pango
    css = Gtk.CssProvider()
    css.load_from_data(b"""
    #profileCard {background-image:linear-gradient(130deg,#422f62,#202437 67%,#252d44);
      border:1px solid #8164ae;border-radius:16px;padding:14px;}
    #profileCard label {color:#faf6ff;}
    #profileCard #displayName {font-size:18px;font-weight:bold;}
    #profileCard #handle {color:#d2c6e8;font-size:12px;}
    #profileCard #status {color:#a9efce;font-size:12px;}
    #profileCard #game {background-color:rgba(12,14,28,0.38);border-radius:12px;padding:9px;}
    #profileCard #kind {font-size:11px;color:#b9c5ff;font-weight:bold;}
    #profileCard #gameName {font-weight:bold;font-size:14px;}
    #profileCard #activity {font-size:12px;color:#e1e3f4;}
    #profileCard progress {background:#c0a1ff;}
    """)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(),css,Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=9)
    card.set_name('profileCard')
    row = Gtk.Box(spacing=13)
    card.add(row)
    avatar = Gtk.Image()
    row.add(avatar)
    col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=2)
    row.pack_start(col,True,True,0)
    def label(parent,key):
        x = Gtk.Label(xalign=0)
        x.set_name(key)
        x.set_ellipsize(Pango.EllipsizeMode.END)
        x.set_max_width_chars(34)
        parent.pack_start(x,True,True,0)
        return x
    name = label(col,'displayName')
    handle = label(col,'handle')
    status = label(col,'status')
    game = Gtk.Box(spacing=10)
    game.set_name('game')
    card.add(game)
    logo = Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(tray.asset,46,46,True))
    game.add(logo)
    fallback = logo.get_pixbuf()
    wanted = [None]
    loading = [False]
    failed = [None, 0]

    def finish_cover(url, pixels):
        loading[0] = False
        if not pixels:
            failed[:] = [url, GLib.get_monotonic_time()+30000000]
        if wanted[0] == url and pixels:
            logo.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_bytes(
                GLib.Bytes.new(pixels), GdkPixbuf.Colorspace.RGB, True, 8, 46, 46, 184))
        return False

    def load_cover(url):
        try:
            pixels = cover_pixels(url)
        except Exception:
            pixels = None
        GLib.idle_add(finish_cover, url, pixels)

    def update_cover(url):
        if wanted[0] != url:
            wanted[0] = url
            logo.set_from_pixbuf(fallback)
        if not url or loading[0] or logo.get_pixbuf() != fallback:
            return
        if failed[0] == url and GLib.get_monotonic_time() < failed[1]:
            return
        loading[0] = True
        threading.Thread(target=load_cover, args=(url,), daemon=True).start()
    info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=2)
    game.pack_start(info,True,True,0)
    kind = label(info,'kind')
    game_name = label(info,'gameName')
    detail = label(info,'activity')
    bar = Gtk.ProgressBar()
    timeline = Gtk.Box(spacing=8)
    left, right = Gtk.Label(), Gtk.Label()
    timeline.pack_start(left, False, False, 0)
    timeline.pack_start(bar, True, True, 0)
    timeline.pack_start(right, False, False, 0)
    timeline.show_all()
    timeline.set_no_show_all(True)
    card.add(timeline)
    current = [False]
    cache = {}
    import time
    with Image.open(tray.asset) as source:
        base = source.convert('RGBA').resize((64,64),Image.Resampling.LANCZOS)
    offline_since = time.monotonic()
    last_icon = None

    def retry(url):
        if current[0] == url and url not in cache:
            threading.Thread(target=fetch,args=(url,),daemon=True).start()
        return False

    def apply(url, pixels):
        if current[0] == url:
            cache.clear()
            cache[url] = pixels
            avatar.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(pixels),
                GdkPixbuf.Colorspace.RGB, True, 8, 64, 64, 256))

    def fetch(url):
        for host in ('cdn.discordapp.com','media.discordapp.net'):
            try:
                pixels = avatar_pixels(url.replace('cdn.discordapp.com',host))
                GLib.idle_add(apply,url,pixels)
                return
            except (OSError,ValueError):
                continue
        GLib.timeout_add_seconds(30,retry,url)

    def refresh():
        nonlocal offline_since, last_icon
        view = tray.cfg.view
        display, tag, url = identity(view[0] if view else {})
        name.set_text(display)
        handle.set_text(tag or ('Профиль недоступен' if view else 'Cinnamon Activity'))
        status.set_text('●  Discord подключён' if view else '○  Нет соединения')
        if current[0] != url:
            current[0] = url
            avatar.set_from_icon_name('avatar-default',Gtk.IconSize.DIALOG)
            if url in cache:
                apply(url,cache[url])
            elif url:
                threading.Thread(target=fetch,args=(url,),daemon=True).start()
        if view:
            offline_since = None
            color = '#36dc83'
        else:
            if offline_since is None:
                offline_since = time.monotonic()
            color = '#ffc338' if time.monotonic()-offline_since < 15 else '#f74754'
        if not tray.cfg.data.get('tray_indicator',True):
            color = None
        pixels = cache.get(url) if view and tray.cfg.data.get('tray_avatar',True) else None
        icon_key = (color, url, pixels is not None)
        if icon_key != last_icon:
            data = tray_pixels(base, color, pixels)
            tray.icon.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_bytes(
                GLib.Bytes.new(data), GdkPixbuf.Colorspace.RGB, True, 8, 64, 64, 256))
            last_icon = icon_key
        update_cover(view[3].art_url if view and view[1] != 'hidden' and view[3] else None)
        text, ratio = activity(view)
        heading, title, subtitle = '', text, ''
        if view and view[1] != 'hidden':
            _, mode, app, media, started, uptime, duration = view
            if media:
                heading = 'Смотрит' if media.is_video else 'Слушает'
                title, subtitle = media.title, media.artist or ''
            elif app and mode != 'afk':
                heading = 'Играет в  ·  Cinnamon Linux'
                title, subtitle = lines(tray.cfg.data['layout'],app.name,uptime,duration)
        kind.set_text(heading)
        kind.set_visible(bool(heading))
        game_name.set_text(title)
        game_name.set_tooltip_text(title)
        detail.set_text(subtitle or '')
        detail.set_visible(bool(subtitle))
        timeline.set_visible(ratio is not None)
        if ratio is not None:
            elapsed, remaining = clock_labels(media.position, media.length)
            left.set_text(elapsed)
            if media.is_video:
                total, _ = clock_labels(media.length, media.length)
                remaining += ' / ' + total
            right.set_text(remaining)
            bar.set_fraction(max(0.,min(1.,ratio)))
        return True
    refresh()
    GLib.timeout_add(600,refresh)
    return card
