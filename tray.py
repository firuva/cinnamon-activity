import sys
import time
import threading
from pathlib import Path
import gi
gi.require_version('Gtk','3.0')
from gi.repository import Gtk, GLib
from settings import AUTO, IMAGE, startup
import updater
from modes import MODES, lines


class TrayController:
    def __init__(self, enabled, stop, config):
        self.enabled, self.stop_event, self.cfg = enabled, stop, config
        self.asset = str(Path(__file__).resolve().parent/'assets'/'app.png')
        self.restart_requested = False
        self.busy = False
        self.release = None
        self.prompted = None

    def start(self):
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        Gtk.Settings.get_default().set_property('gtk-application-prefer-dark-theme', True)
        w = self.window = Gtk.Window(title=f'Cinnamon Activity v{updater.VERSION}')
        w.set_icon_from_file(self.asset)
        w.set_default_size(490, 640)
        w.connect('delete-event', lambda win,*_: win.hide_on_delete())
        self.icon = Gtk.StatusIcon.new_from_file(self.asset)
        self.icon.set_tooltip_text('Cinnamon Activity')
        self.icon.set_visible(True)
        self.icon.connect('activate',lambda *_:w.present())
        menu = self.menu = Gtk.Menu()
        def open_modes():
            w.present()
            self.tabs.set_current_page(3)
        for title, fn in [('Настройки',w.present),('Режимы',open_modes),('Приватный режим',None),('Обновления',self.check),('Выход',self.quit)]:
            if fn:
                item = Gtk.MenuItem(label=title)
                item.connect('activate',lambda _,f=fn:f())
            else:
                item = self.quick = Gtk.CheckMenuItem(label=title)
                item.connect('toggled',lambda b:self.privacy.set_active(b.get_active()))
            menu.append(item)
        menu.show_all()
        self.icon.connect('popup-menu',lambda _,b,t:menu.popup(None,None,None,None,b,t))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=12,margin=20)
        w.add(box)
        def label(text):
            return Gtk.Label(label=text,xalign=0,wrap=True)
        from profile_card import build_card
        box.add(build_card(self))
        title = label('')
        title.set_markup('<b><big>Cinnamon Activity</big></b>   '+updater.VERSION)
        title.set_name('caTitle')
        box.add(title)
        w.set_name('caWindow')
        css = Gtk.CssProvider()
        css.load_from_data(b"""
        #caWindow {background-color:#141623;}
        #caTitle {color:#d6c6ff; padding:0 4px;}
        #caTabs {background-color:#202335; color:#eef0ff; border:1px solid #383c55; border-radius:14px;}
        #caTabs header {background:#1b1e2e; border-radius:14px 14px 0 0;}
        #caTabs tab {padding:9px 7px; color:#bbc2dc;}
        #caTabs tab:checked {color:#e6d9ff; box-shadow:inset 0 -3px #bd9aff;}
        #caTabs button, #caDone {background:#343953; color:#f2f1ff; border:0; border-radius:9px; padding:7px; text-shadow:none;}
        #caTabs button:hover, #caDone:hover {background:#484e70;}
        #caTabs check:checked {background:#8865ca;}
        #caTabs progressbar trough, #caTabs progressbar progress {min-height:7px; border-radius:5px;}
        #caTabs progressbar progress {background:#78dcc6;}
        """)
        Gtk.StyleContext.add_provider_for_screen(w.get_screen(),css,Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        tabs = Gtk.Notebook()
        tabs.set_name("caTabs")
        box.pack_start(tabs,True,True,0)
        def page(text):
            pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=9,margin=14)
            tabs.append_page(pane,Gtk.Label(label=text))
            return pane
        def toggle(pane,text,value,callback):
            b = Gtk.CheckButton(label=text)
            b.set_active(value)
            b.connect('toggled',lambda x:callback(x.get_active()))
            pane.add(b)
            return b
        main = page('Активность')
        def private(on):
            self.cfg.private = on
            self.quick.set_active(on)
            self.icon.set_tooltip_text('Приватный режим' if on else 'Cinnamon Activity')
        self.privacy = toggle(main,'Скрыть активность до выключения режима',False,private)
        def setting(pane,key,text):
            toggle(pane,text,self.cfg.data[key],lambda on:self.cfg.set(key,on))
        setting(main,'media','Показывать музыку и видео')
        setting(main,'afk','AFK через 5 минут без ввода')
        main.add(label('Скрытые приложения (ID через запятую)'))
        entry = Gtk.Entry()
        entry.set_placeholder_text('firefox, telegramdesktop')
        entry.set_text(self.cfg.data['hidden'])
        entry.connect('changed',lambda e:self.cfg.set('hidden',e.get_text()))
        main.add(entry)
        self.privacy.set_active(self.cfg.private)
        active = label('')
        main.add(active)
        main.add(label('Закрытие окна сворачивает приложение в трей.'))
        stats = page('Время')
        setting(stats,'stats','Считать время локально (выкл. удаляет данные)')
        stats.add(label('Сегодня / последние 7 дней'))
        report = label('')
        stats.add(report)
        def refresh():
            if w.get_visible():
                active.set_text('ID окна: '+(self.cfg.current or 'нет'))
                report.set_text(self.cfg.report())
            return True
        GLib.timeout_add_seconds(2,refresh)
        service = page('Система')
        badges = Gtk.Box(spacing=12)
        service.add(badges)
        setting(badges,'tray_avatar','Аватар в трее')
        setting(badges,'tray_indicator','Индикатор подключения')
        setting(service,'updates','Проверять GitHub при запуске и каждые 6 ч')
        def popup(on):
            self.cfg.set('popup_updates',on)
            if on:
                self.prompted = None
                self.check(True)
        toggle(service,'Показывать уведомления об обновлениях вне программы',
               self.cfg.data['popup_updates'],popup)
        service.add(label('Проверка каждые 30 секунд. Установка по подтверждению.'))
        self.note = label('')
        def boot(on):
            try:
                startup(on)
            except (OSError, ValueError):
                self.note.set_text('Не удалось изменить автозапуск')
                bootbox.set_active(AUTO.exists())
        bootbox = toggle(service,'Автозапуск в трее',AUTO.exists(),boot)
        bootbox.set_sensitive(bool(IMAGE))
        self.button = Gtk.Button(label='Проверить обновления')
        self.button.connect('clicked',lambda *_:self.check(install=True))
        service.add(self.button)
        self.progress = Gtk.ProgressBar()
        self.progress.set_no_show_all(True)
        service.add(self.progress)
        service.add(self.note)
        modes = page('Режимы')
        modes.add(label('Как показывать приложение в Discord'))
        chooser = Gtk.ComboBoxText()
        for key, title in MODES:
            chooser.append(key, title)
        if not chooser.set_active_id(self.cfg.data['layout']):
            chooser.set_active_id('classic')
        modes.add(chooser)
        frame = Gtk.Frame(label=' Пример статуса ')
        sample = label('')
        sample.set_margin_start(12)
        sample.set_margin_top(9)
        sample.set_margin_bottom(9)
        frame.add(sample)
        modes.add(frame)
        def preview(combo, write=True):
            key = combo.get_active_id()
            if write:
                self.cfg.set('layout',key)
            top, bottom = lines(key,'Firefox','Аптайм: 03:12:08','00:18:42')
            sample.set_text(top + ('\\n'+bottom if bottom else ''))
        chooser.connect('changed',preview)
        preview(chooser,False)
        setting(modes,'mini_icon','Показывать мини-иконку приложения')
        modes.add(label('Во время музыки и видео мини-иконка всегда скрыта.'))
        faq = page('FAQ')
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        faq.pack_start(scroll, True, True, 0)
        questions = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=8,margin=5)
        scroll.add(questions)
        def section(text):
            heading = label('')
            heading.set_markup('<b>'+text+'</b>')
            questions.add(heading)
        def answer(question, text):
            row = Gtk.Expander(label=question)
            body = label(text)
            body.set_max_width_chars(38)
            body.set_margin_start(20)
            body.set_margin_top(6)
            body.set_margin_bottom(8)
            row.add(body)
            questions.add(row)
        section('Активность и приватность')
        answer('Что скрывает приватный режим?',
               '«Скрыть активность до выключения режима» убирает из Discord статус этой программы, включая музыку и видео. Ваш онлайн в Discord не меняется. Чтобы вернуть показ, снимите галочку в окне или в трее.')
        answer('Как скрыть только отдельные окна?',
               'Откройте приложение и посмотрите его ID в разделе «Активность». Впишите ID через запятую, например firefox, telegramdesktop. При переходе в такое окно скрывается вся активность Cinnamon Activity.')
        answer('Почему статус меняется не сразу?',
               'Новое окно должно быть активным 10 секунд. Если на пару секунд открыть Telegram и вернуться в Firefox, останется Firefox. Окно самой Cinnamon Activity не учитывается.')
        answer('Что значит AFK?',
               'После пяти минут без клавиатуры и мыши появится «Отошёл». При воспроизведении музыка или видео остаются в приоритете.')
        answer('Как работают музыка и видео?',
               'Включите показ медиа. Плеер должен передавать данные через MPRIS. Если известна длительность, слева видно прошедшее время, справа остаток, а для видео после косой черты ещё и общую длину. Без обложки виден логотип.')
        section('Режимы и время')
        answer('Что такое аптайм?', 'Время с момента запуска компьютера. Таймер приложения отдельно показывает, сколько времени активно текущее окно.')
        answer('Классический', 'Сверху: Firefox · Аптайм: 2 ч. Снизу: время в приложении. Удобно, если нужны оба таймера.')
        answer('Аптайм сверху', 'В первой строке время работы компьютера, во второй название приложения, например Firefox.')
        answer('Только приложение', 'Из текстовых строк остаётся название, например Firefox. Музыка и видео настраиваются отдельно.')
        answer('Зачем мини-иконка?', 'Маленький значок рядом с большой картинкой в Discord обозначает приложение. При музыке и видео он скрыт. На значок в трее эта галочка не влияет.')
        answer('Где хранится статистика?', 'Раздел «Время» показывает сегодня и последние семь дней. Данные хранятся на компьютере. Отключение подсчёта удаляет накопленную историю.')
        section('Система и обновления')
        answer('Как оставить программу в фоне?', 'Закройте окно или сверните его в трей. Автозапуск открывает AppImage в трее при входе в систему. Для полного завершения выберите «Выход» в меню значка.')
        answer('Как оставить только логотип в трее?', 'В разделе «Система» отключите «Аватар в трее» и «Индикатор подключения». Эти настройки независимы и не меняют карточку Discord.')
        answer('Что означают цвета в трее?', 'Зелёный: Discord подключён. Жёлтый: идёт подключение. Красный: связи нет 15 секунд или дольше, попытки продолжаются. Аватар появляется при подключении.')
        answer('Как узнать о новой версии?', 'Обычная проверка идёт при запуске и каждые шесть часов. Включите уведомления вне программы для проверки каждые 30 секунд. «Позже» откладывает установку. Предложение для этой версии не повторяется до перезапуска или повторного включения уведомлений.')
        answer('Как понять, что обновление идёт?', 'Нажмите «Обновить». В разделе «Система» видны проценты, объём и скорость за последнюю секунду. После загрузки проверяются файл и запуск. Затем AppImage заменяется, программа перезапускается. Версия указана в заголовке.')
        self.tabs = tabs
        done = Gtk.Button(label='Свернуть в трей')
        done.set_name("caDone")
        done.connect('clicked',lambda *_:w.hide())
        box.add(done)
        box.show_all()
        if '--tray' not in sys.argv:
            w.show()
        def auto():
            if self.cfg.data['updates'] and not self.cfg.data['popup_updates']:
                self.check(True)
            return True
        GLib.timeout_add_seconds(21600,auto)
        def fast():
            if self.cfg.data['popup_updates']:
                self.check(True)
            return True
        GLib.timeout_add_seconds(30,fast)
        auto()
        fast()
        Gtk.main()

    def check(self, automatic=False, install=False):
        if not automatic:
            self.window.present()
            self.tabs.set_current_page(2)
        if self.busy or (self.release and not install and not automatic):
            return
        self.busy = True
        self.button.set_sensitive(False)
        target = self.release if install else None
        self.note.set_text('Установка…' if target else 'Проверка GitHub…')
        tick = None
        if target:
            total = max(1, target[1]['size'])
            state = ('download', 0)
            last, stamp = 0, time.monotonic()
            def report(stage, count):
                nonlocal state
                state = stage, count
            def redraw():
                nonlocal last, stamp
                stage, count = state
                now = time.monotonic()
                speed = (count-last)/max(.001,now-stamp)
                last, stamp = count, now
                self.progress.set_fraction(min(1.,count/total))
                self.note.set_text(updater.download_text(count,total,speed) if stage=='download' else stage)
                return True
            self.progress.show()
            redraw()
            tick = GLib.timeout_add(1000,redraw)
        def finish(result,error):
            if tick is not None:
                GLib.source_remove(tick)
                self.progress.hide()
            self.busy = False
            self.button.set_sensitive(True)
            if error:
                self.note.set_text('Ошибка: '+error)
            elif target:
                self.restart_requested = True
                self.quit()
                self.button.set_sensitive(False)
                self.release = None
                self.busy = True
            elif result:
                self.release = result
                self.button.set_label('Установить '+result[0])
                self.note.set_text('Доступна новая версия')
                self.icon.set_tooltip_text('Cinnamon Activity: доступна '+result[0])
                if automatic and not self.cfg.data['popup_updates']:
                    return
                if self.prompted == result[0]:
                    return
                self.prompted = result[0]
                dialog = Gtk.MessageDialog(transient_for=self.window if self.window.get_visible() else None, modal=True,
                    message_type=Gtk.MessageType.INFO, buttons=Gtk.ButtonsType.NONE,
                    text='Доступна Cinnamon Activity '+result[0])
                dialog.format_secondary_text('Скачать обновление и перезапустить программу?')
                dialog.add_button('Позже',Gtk.ResponseType.CANCEL)
                dialog.add_button('Обновить',Gtk.ResponseType.OK)
                dialog.set_keep_above(True)
                dialog.present()
                answer = dialog.run()
                dialog.destroy()
                if answer == Gtk.ResponseType.OK:
                    self.check(install=True)
            else:
                self.release = None
                self.button.set_label('Проверить обновления')
                self.note.set_text('Установлена последняя версия')
        def work():
            try:
                result = updater.install(target[1], report) if target else (
                    updater.poll(self.release) if automatic and self.cfg.data['popup_updates']
                    else updater.latest())
                GLib.idle_add(finish,result,None)
            except Exception as exc:
                GLib.idle_add(finish,None,str(exc)[:120] or type(exc).__name__)
        threading.Thread(target=work,daemon=True).start()

    def quit(self):
        self.stop_event.set()
        Gtk.main_quit()

    def stop(self):
        if self.thread.is_alive():
            GLib.idle_add(Gtk.main_quit)
            self.thread.join(timeout=3)
