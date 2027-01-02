import json
import os
import time
import subprocess
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(os.getenv('XDG_CONFIG_HOME') or Path.home()/'.config')
CONFIG = ROOT/'cinnamon-activity'/'settings.json'
AUTO = ROOT/'autostart'/'cinnamon-activity.desktop'
IMAGE = os.getenv('APPIMAGE', '')


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False))
    tmp.chmod(0o600)
    tmp.replace(path)


class Settings:
    def __init__(self):
        self.data = dict(layout='classic', mini_icon=True, tray_avatar=True, tray_indicator=True, hidden='', afk=True, stats=False, media=True, updates=True, popup_updates=False, usage={})
        try:
            self.data.update(json.loads(CONFIG.read_text()))
        except (ValueError, OSError, TypeError):
            pass
        self.tick = self.saved = time.monotonic()
        self.current = ''
        self.private = False
        self.view = None

    def set(self, key, val):
        if key == 'stats' and not val:
            self.data['usage'] = {}
        self.data[key] = val
        save(CONFIG, self.data)

    def observe(self, app):
        now = time.monotonic()
        dt, self.tick = min(2, now-self.tick), now
        self.current = app.app_id if app else ''
        blocked = {x.strip().lower() for x in self.data['hidden'].split(',') if x.strip()}
        if self.private or self.current in blocked:
            return 'hidden'
        if self.data['afk'] or self.data['stats']:
            try:
                idle = int(subprocess.check_output(['xprintidle'], timeout=.4, stderr=subprocess.DEVNULL))
            except (OSError, ValueError, subprocess.SubprocessError):
                idle = 0
            if idle >= 300000:
                return 'afk' if self.data['afk'] else 'idle'
        return 'active'

    def count(self, app, status):
        today = date.today()
        now = time.monotonic()
        dt = min(2, now-self.last_count) if hasattr(self, 'last_count') else 0
        self.last_count = now
        if not self.data['stats'] or status != 'active' or not app:
            return
        usage = self.data['usage']
        for day in list(usage):
            if day < str(today-timedelta(days=6)):
                del usage[day]
        row = usage.setdefault(str(today), {})
        row[app.name] = row.get(app.name, 0) + dt
        if now-self.saved >= 30:
            save(CONFIG, self.data)
            self.saved = now

    def report(self):
        if not self.data['stats']:
            return 'Статистика отключена'
        week = {}
        for day, row in list(self.data['usage'].items()):
            if day >= str(date.today()-timedelta(days=6)):
                for k,v in list(row.items()):
                    week[k] = week.get(k,0)+v
        today = self.data['usage'].get(str(date.today()), {})
        return '\n'.join(f'{k}   {int(today.get(k,0))//60} / {int(v)//60} мин' for k,v in sorted(week.items(),key=lambda p:-p[1])[:8]) or 'Пока нет данных'


def startup(on):
    if not on:
        AUTO.unlink(missing_ok=True)
        return
    if not IMAGE or not Path(IMAGE).is_file() or any(c in IMAGE for c in '\n\r"\\$`'):
        raise ValueError('Нужен AppImage с обычным путём')
    AUTO.parent.mkdir(parents=True, exist_ok=True)
    AUTO.write_text('[Desktop Entry]\nType=Application\nName=Cinnamon Activity\nExec="'+IMAGE.replace('%','%%')+'" --tray\nOnlyShowIn=X-Cinnamon;GNOME;\n')
