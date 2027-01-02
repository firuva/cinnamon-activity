import subprocess
import hashlib
import json
import os
import re
import tempfile
import urllib.request
from pathlib import Path
from settings import IMAGE

API = 'https://api.github.com/repos/firuva/cinnamon-activity/releases/latest'
VERSION = os.getenv('CINNAMON_ACTIVITY_BUILD','0.0.0')
NAME = 'Cinnamon-Activity-x86_64.AppImage'


REPO = 'https://github.com/firuva/cinnamon-activity'
PUBLIC_VERSION = VERSION if VERSION != '0.0.0' else ''


def buttons():
    suffix = ' ' + PUBLIC_VERSION if PUBLIC_VERSION else ''
    label = 'Скачать Cinnamon Activity' + suffix
    if len(label) > 32:
        label = 'Скачать AppImage' + suffix
    return [
        {'label': 'Открыть Cinnamon Activity', 'url': REPO},
        {'label': label[:32], 'url': REPO + '/releases/latest/download/' + NAME},
    ]


def latest():
    global PUBLIC_VERSION
    with urllib.request.urlopen(API, timeout=10) as r:
        release = json.load(r)
    tag = release['tag_name']
    if not re.fullmatch(r'v\d+\.\d+\.\d+', tag):
        raise ValueError('Версия неизвестна')
    PUBLIC_VERSION = tag[1:]
    if tuple(map(int,tag[1:].split('.'))) <= tuple(map(int,VERSION.split('.'))):
        return None
    asset = next(a for a in release['assets'] if a['name']==NAME)
    if asset['browser_download_url'] != 'https://github.com/firuva/cinnamon-activity/releases/download/'+tag+'/'+NAME:
        raise ValueError('Некорректный адрес')
    return tag, asset


def clean_env():
    env = os.environ.copy()
    for key in ('APPDIR','APPIMAGE','ARGV0','OWD','CINNAMON_ACTIVITY_BUILD'):
        env.pop(key,None)
    env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    env['LD_LIBRARY_PATH'] = os.environ.get('CA_ORIG_LIB','')
    env['PATH'] = os.environ.get('CA_ORIG_PATH','/usr/local/bin:/usr/bin:/bin')
    return env


def probe(tmp):
    subprocess.run([str(tmp),'--check-update'],env=clean_env(),cwd=tmp.parent,
                   timeout=25,check=True)


def restart(private):
    args = [IMAGE] + (['--private'] if private else [])
    os.chdir(str(Path(IMAGE).parent))
    os.execve(IMAGE, args, clean_env())


def download_text(done, total, speed):
    rate = f'{speed/1048576:.1f} МиБ/с' if speed >= 1048576 else f'{speed/1024:.1f} КиБ/с'
    return f'{done*100//total}%   ·   {done/1048576:.2f} из {total/1048576:.2f} МиБ   ·   {rate}'


def install(asset, report=lambda stage, count: None):
    path = Path(IMAGE)
    if not IMAGE or not path.is_file() or path.is_symlink():
        raise ValueError('Запустите AppImage')
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
            tmp = Path(out.name)
            digest = hashlib.sha256()
            with urllib.request.urlopen(asset['browser_download_url'], timeout=25) as r:
                while chunk := r.read1(65536):
                    out.write(chunk)
                    digest.update(chunk)
                    if out.tell() > asset['size']:
                        raise ValueError('Размер')
                    report('download', out.tell())
        report('Проверка контрольной суммы…', tmp.stat().st_size)
        if tmp.stat().st_size != asset['size'] or 'sha256:'+digest.hexdigest()!=asset.get('digest'):
            raise ValueError('Контрольная сумма')
        tmp.chmod(0o755)
        report('Проверка запуска новой версии…', asset['size'])
        probe(tmp)
        report('Замена AppImage и перезапуск…', asset['size'])
        tmp.replace(path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def poll(known):
    """Check the public redirect; only fetch API metadata for a new tag."""
    class StopRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None
    request = urllib.request.Request(REPO+'/releases/latest',method='HEAD')
    try:
        with urllib.request.build_opener(StopRedirect).open(request,timeout=10) as response:
            location = response.headers.get('Location','')
    except urllib.error.HTTPError as error:
        with error:
            if error.code not in (301,302,303,307,308):
                raise
            location = error.headers.get('Location','')
    tag = location.rstrip('/').rsplit('/',1)[-1]
    if not re.fullmatch(r'v\d+\.\d+\.\d+',tag):
        raise ValueError('GitHub не вернул версию')
    if known and known[0] == tag:
        return known
    if tuple(map(int,tag[1:].split('.'))) <= tuple(map(int,VERSION.split('.'))):
        return None
    return latest()
