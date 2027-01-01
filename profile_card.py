import io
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


def activity(view):
    if not view:
        return 'Ожидание Discord…', None
    _, mode, app, media = view
    if mode == 'hidden':
        return 'Активность скрыта', None
    if media:
        ratio = media.position/media.length if media.length and media.length>0 else None
        return ('Смотрит  ·  ' if media.is_video else 'Слушает  ·  ')+media.label, ratio
    if mode == 'afk':
        return 'AFK · Отошёл', None
    return ('В приложении  ·  '+app.name if app else 'Рабочий стол'), None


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
    detail = label(card,'activity')
    bar = Gtk.ProgressBar()
    bar.set_no_show_all(True)
    card.add(bar)
    current = [False]

    def apply(url, pixels):
        if current[0] == url:
            avatar.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(pixels),
                GdkPixbuf.Colorspace.RGB, True, 8, 64, 64, 256))

    def fetch(url):
        try:
            with urllib.request.urlopen(url,timeout=6) as res:
                data = res.read(1024*1024)
            with Image.open(io.BytesIO(data)) as src:
                if max(src.size)>1024:
                    return
                icon = ImageOps.fit(src.convert('RGBA'),(64,64),method=Image.Resampling.LANCZOS)
                mask = Image.new('L',(256,256))
                ImageDraw.Draw(mask).ellipse((0,0,255,255),fill=255)
                icon.putalpha(mask.resize((64,64),Image.Resampling.LANCZOS))
                GLib.idle_add(apply,url,icon.tobytes())
        except (OSError,ValueError):
            pass

    def refresh():
        view = tray.cfg.view
        display, tag, url = identity(view[0] if view else {})
        name.set_text(display)
        handle.set_text(tag or ('Профиль недоступен' if view else 'Cinnamon Activity'))
        status.set_text('●  Discord подключён' if view else '○  Нет соединения')
        if current[0] != url:
            current[0] = url
            avatar.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(tray.asset,64,64,True))
            if url:
                threading.Thread(target=fetch,args=(url,),daemon=True).start()
        text, ratio = activity(view)
        detail.set_text(text)
        detail.set_tooltip_text(text)
        bar.set_visible(ratio is not None)
        if ratio is not None:
            bar.set_fraction(max(0.,min(1.,ratio)))
        return True
    refresh()
    GLib.timeout_add(600,refresh)
    return card
