"""Selects text with a simulated mouse and checks the bar. Run: sh tests/live.sh (needs Xephyr)."""
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gdk, GLib, Gtk
from Xlib import X, Xatom, display
from Xlib.ext import xtest

ROOT = Path(__file__).resolve().parent.parent
HOME, SHOTS = Path(os.environ['XDG_CONFIG_HOME']), Path(os.environ['SHOTS'])
LINES = ['obycajny text na skusku', 'www.example.sk/stranka', 'jan@example.sk']
x = display.Display()
root = x.screen().root
failed = []


def check(name, good):
    print('ok  ' if good else 'FAIL', name, flush=True)
    if not good:
        failed.append(name)


def event(kind, detail=0, px=0, py=0):
    xtest.fake_input(x, kind, detail, x=px, y=py)
    x.sync()
    time.sleep(0.03)


def move(px, py):
    event(X.MotionNotify, 0, px, py)


def click(px, py, times=1, button=1):
    move(px, py)
    for _ in range(times):
        event(X.ButtonPress, button)
        event(X.ButtonRelease, button)


def drag(line, start=62, end=330):
    y = 160 + 40 * line
    time.sleep(0.6)  # not a double click
    click(500, 330)  # drop the old selection, or the text would be moved
    time.sleep(0.6)
    move(start, y)
    event(X.ButtonPress, 1)
    for px in range(start, end, 30):
        move(px, y)
    event(X.ButtonRelease, 1)
    time.sleep(0.6)


def bar():
    """Position and size of the visible bar."""
    for window in root.query_tree().children:
        name = window.get_wm_class()
        if name and 'kopybara' in name[0].lower() + name[1].lower() and window.get_attributes().map_state == X.IsViewable:
            g = window.get_geometry()
            return g.x, g.y, g.width, g.height
    return None


def shot(name):
    subprocess.run([sys.executable, '-c', '''
import sys, gi
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk
w = Gdk.get_default_root_window()
Gdk.pixbuf_get_from_window(w, 0, 0, 700, 420).savev(sys.argv[1], "png", [], [])''', str(SHOTS / name)])


def clipboard():
    return subprocess.run(['xclip', '-selection', 'clipboard', '-o'], capture_output=True, text=True, timeout=5).stdout


def content():
    return buffer.get_text(*buffer.get_bounds(), False)


def press_first():
    left, top, _w, h = bar()
    click(left + 18, top + h // 2 - 4)
    time.sleep(0.5)


def extension(name, text, script=None):
    folder = HOME / 'kopybara/extensions' / f'{name}.popclipext'
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'Config.yaml').write_text(text)
    if script is not None:
        (folder / 'run.sh').write_text(script)


def run():
    try:
        time.sleep(1.5)
        opened = Path(os.environ['OPENED'])
        check('no bar at the start', bar() is None)
        drag(0)
        first = bar()
        check('bar after a drag', first is not None)
        check('bar is above the text', first and first[1] + first[3] <= 160)
        shot('text.png')
        check('nothing copied by selecting', clipboard() == '')
        press_first()
        check('Copy copies the selected text', clipboard().strip() in LINES[0] and len(clipboard()) > 8)
        check('bar closes after Copy', bar() is None)
        drag(1)
        shot('link.png')
        link = bar()
        check('a link has one more button', link and link[2] > first[2])
        click(link[0] + link[2] - 18, link[1] + 15)
        time.sleep(1)
        check('Open link opens the address', opened.exists() and opened.read_text().startswith('https://www.example.sk/'))
        drag(0)
        event(X.KeyPress, 38), event(X.KeyRelease, 38)
        time.sleep(0.3)
        check('typing closes it', bar() is None)
        GLib.idle_add(buffer.set_text, '\n'.join(LINES))
        drag(0)
        click(600, 380, button=5)
        time.sleep(0.3)
        check('scrolling closes it', bar() is None)
        time.sleep(0.6)
        click(100, 160)
        time.sleep(0.5)
        check('a plain click does not open it', bar() is None)
        time.sleep(0.6)
        click(100, 160, times=2)
        time.sleep(0.6)
        check('a double click does', bar() is not None)
        click(600, 380)
        time.sleep(0.3)
        check('a click elsewhere closes it', bar() is None)
        extension('Upper', 'name: UP\nicon: UP\nidentifier: a.up\nshell script file: run.sh\nafter: copy-result\n',
                  'printf %s "$POPCLIP_TEXT" | tr a-z A-Z')
        (HOME / 'kopybara/config.yaml').write_text('order: [a.up]\nhide-after: 1\nnever-in: [tajne]\n')
        old = clipboard()
        drag(0)
        press_first()
        shot('allow.png')
        check('a new script is not run', clipboard() == old and bar() is not None)
        left, top, width, height = bar()
        click(left + width - 85, top + height // 2 - 4)
        time.sleep(0.8)
        check('it runs once allowed', clipboard() != '' and clipboard() in LINES[0].upper())
        drag(0)
        press_first()
        check('and then without asking', clipboard() in LINES[0].upper())
        extension('Upper', 'name: UP\nicon: UP\nidentifier: a.up\nshell script file: run.sh\nafter: copy-result\n', 'echo zmena')
        drag(0)
        press_first()
        check('a changed script asks again', clipboard() != 'zmena' and bar() is not None)
        move(600, 380)
        time.sleep(1.6)
        check('it closes by itself', bar() is None)
        extension('Slow', 'name: SL\nicon: SL\nidentifier: a.slow\nshell script file: run.sh\nafter: paste-result\n',
                  'sleep 1; [ "$(cat)" = "$POPCLIP_TEXT" ] && printf OPRAVENE')
        (HOME / 'kopybara/config.yaml').write_text('order: [a.slow]\ndisabled: [a.up]\nnever-in: [tajne]\n')
        x.set_input_focus(x.create_resource_object('window', window.get_window().get_xid()), X.RevertToParent, 0)
        x.sync()
        GLib.idle_add(buffer.set_text, '\n'.join(LINES))
        drag(0)
        press_first()
        left, top, width, height = bar()
        click(left + width - 85, top + height // 2 - 4)
        time.sleep(0.4)
        check('a message shows while it works', bar() is not None)
        time.sleep(1.3)
        check('the result replaces the text', content().startswith('OPRAVENE') and LINES[1] in content())
        GLib.idle_add(buffer.set_text, '\n'.join(LINES))
        drag(0)
        press_first()
        click(500, 330)
        time.sleep(1.2)
        check('after a click elsewhere it is only copied', content() == '\n'.join(LINES) and clipboard() == 'OPRAVENE')
        holder = root.create_window(0, 0, 1, 1, 0, X.CopyFromParent)
        holder.set_wm_class('tajne', 'Tajne')
        root.change_property(x.intern_atom('_NET_ACTIVE_WINDOW'), Xatom.WINDOW, 32, [holder.id])
        x.sync()
        drag(0)
        check('never in excluded programs', bar() is None)
    except Exception as error:
        import traceback
        traceback.print_exc()
        failed.append(str(error))
    GLib.idle_add(Gtk.main_quit)


window = Gtk.Window(type=Gtk.WindowType.POPUP)
view = Gtk.TextView(left_margin=20, top_margin=8)
buffer = view.get_buffer()
buffer.set_text('\n'.join(LINES))
provider = Gtk.CssProvider()
provider.load_from_data(b'textview { font-size: 24px; } ')
view.get_style_context().add_provider(provider, 600)
view.set_pixels_below_lines(6)
window.add(view)
window.set_default_size(560, 220)
window.move(40, 140)
window.show_all()
threading.Thread(target=run, daemon=True).start()
Gtk.main()
print(f'{len(failed)} failed')
sys.exit(bool(failed))
