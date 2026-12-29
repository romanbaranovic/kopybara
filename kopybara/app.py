"""Watches the selection, shows the bar and runs what was chosen. Selected text is never stored or logged."""
import locale
import os
import signal
import sys
import tempfile
import time

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from . import config, extensions  # noqa: E402
from .bar import Bar  # noqa: E402
from .pointer import Pointer  # noqa: E402

LONGEST_ADDRESS = 8000
SCRIPT_SECONDS = 60
SK = {
    'Working…': 'Pracujem…', 'Done, the result is in the clipboard': 'Hotovo, výsledok je v schránke',
    'Copy': 'Kopírovať', 'Copied': 'Skopírované', 'Allow': 'Povoliť', 'Cancel': 'Zrušiť',
    '“{}” runs a script that can do anything you can. Allow it?':
        '„{}“ spúšťa skript, ktorý môže robiť všetko, čo ty. Povoliť?',
    '{} failed': '{}: nepodarilo sa', 'The text is too long for this': 'Text je na toto pridlhý',
}


def _(text):
    return SK.get(text, text) if (locale.getlocale(locale.LC_MESSAGES)[0] or '').startswith('sk') else text


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id='io.github.romanbaranovic.Kopybara', flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.bar = None

    def do_activate(self):
        if self.bar:
            return  # already running
        self.hold()
        self.loaded_from = None
        self.pressed = self.selecting = self.changed = False
        self.pressed_at = self.released_at = 0.0
        self.start = self.end = (0, 0)
        self.waiting = 0
        self.place = (0, 0)
        self.job = None  # the running script the user is waiting for
        self.bar = Bar(self.choose, self.on_hidden)
        self.pointer = Pointer(self.on_press, self.on_release, self.bar.dismiss)
        self.clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        self.primary = Gtk.Clipboard.get(Gdk.SELECTION_PRIMARY)
        self.primary.connect('owner-change', self.on_selection)
        self.reload()
        for name in (signal.SIGTERM, signal.SIGINT):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, name, self.quit)

    def reload(self):
        """Loads extensions again when a file was added, changed or removed."""
        config.EXTENSIONS.mkdir(parents=True, exist_ok=True)
        folders = (extensions.BUNDLED, config.EXTENSIONS)
        watched = [config.FOLDER / 'config.yaml', *folders]
        watched += [p for f in folders for e in f.glob('*.popclipext') for p in (e, *e.glob('Config.*'))]
        state = [(str(p), p.stat().st_mtime_ns) for p in watched if p.exists()]
        if state == self.loaded_from:
            return
        self.loaded_from = state
        self.settings = config.read()
        self.bar.seconds = max(1, self.settings['hide-after'])
        found, skipped = extensions.load_all(folders)
        order = {name: i for i, name in enumerate(self.settings['order'])}
        self.extensions = sorted((e for e in found if e.identifier not in self.settings['disabled']),
                                 key=lambda e: order.get(e.identifier, len(order)))
        for name, reason in skipped:
            print(f'kopybara: {name} skipped, {reason}', flush=True)

    def options(self, extension):
        own = self.settings['options'].get(extension.identifier)
        return {**extension.options, **(own if isinstance(own, dict) else {})}

    def on_hidden(self):
        self.pointer.watch_keys(False)
        self.job = None  # clicked elsewhere or typed, so nothing may be pasted any more

    # Selecting

    def position(self):
        _screen, x, y = Gdk.Display.get_default().get_default_seat().get_pointer().get_position()
        return x, y

    def on_press(self, button):
        place = self.position()
        if self.bar.contains(*place):
            return
        self.bar.dismiss()
        self.cancel()
        if button != 1:
            return
        now = time.monotonic()
        repeated = now - self.pressed_at < 0.5
        self.pressed, self.pressed_at, self.start = True, now, place
        self.selecting, self.changed = repeated, False

    def on_release(self, button):
        if button != 1 or not self.pressed:
            return
        self.pressed, self.released_at, self.end = False, time.monotonic(), self.position()
        self.selecting |= max(abs(a - b) for a, b in zip(self.start, self.end)) > 4
        if self.changed:
            self.wait()

    def on_selection(self, *_args):
        self.changed = True
        if not self.pressed and time.monotonic() - self.released_at < 0.6:
            self.wait()  # some programs announce the selection only after the release

    def wait(self):
        self.cancel()
        if self.selecting:
            self.waiting = GLib.timeout_add(130, self.read)

    def cancel(self):
        if self.waiting:
            GLib.source_remove(self.waiting)
            self.waiting = 0

    def read(self):
        self.waiting = 0
        window = self.pointer.window_class()
        if not any(name.lower() in window for name in self.settings['never-in']):
            self.primary.request_text(lambda _clipboard, text: self.show(text))
        return GLib.SOURCE_REMOVE

    def show(self, text):
        if self.pressed or not text or not text.strip():
            return
        self.reload()
        matches = [m for e in self.extensions for a in e.actions if (m := a.match(text, self.options(e)))]
        if not matches:
            return
        (_x, start_y), (x, y) = self.start, self.end
        self.place = (x, min(y, start_y) if abs(y - start_y) < 200 else y)
        self.bar.show_matches(matches, *self.place)
        self.pointer.watch_keys(True)

    # Running

    def say(self, text, buttons=(), stay=False):
        self.bar.show_message(text, *self.place, buttons, stay)
        self.pointer.watch_keys(True)

    def choose(self, match):
        action, extension = match.action, match.action.extension
        self.bar.dismiss()
        if action.kind == 'script' and not config.is_allowed(extension):
            def allow():
                config.allow(extension)
                self.choose(match)
            self.say(_('“{}” runs a script that can do anything you can. Allow it?').format(extension.name),
                     ((_('Allow'), allow), (_('Cancel'), self.bar.dismiss)))
            return
        try:
            self.step(action.before, match.full_text)
            if action.kind == 'script':
                self.run_script(match)
                return
            if action.kind == 'url':
                address = action.target(match, self.options(extension))
                if len(address) > LONGEST_ADDRESS:
                    self.say(_('The text is too long for this'))
                    return
                Gio.AppInfo.launch_default_for_uri_async(address, None, None, None)
            self.step(action.after, match.full_text)
        except (extensions.ExtensionError, OSError, GLib.Error) as error:
            self.fail(action, error)

    def fail(self, action, error):
        print(f'kopybara: {action.extension.identifier} failed: {type(error).__name__}', flush=True)
        self.say(_('{} failed').format(action.title))

    def step(self, name, text, result=''):
        if name in ('copy', 'copy selection'):
            self.clipboard.set_text(text, -1)
        elif name == 'cut':
            self.pointer.press_keys('x')
        elif name in ('paste', 'paste plain'):
            self.pointer.press_keys('v')
        elif name == 'copy result':
            self.clipboard.set_text(result, -1)
            self.say(_('Copied'))
        elif name == 'paste result':
            self.clipboard.set_text(result, -1)
            self.pointer.press_keys('v')
        elif name in ('show result', 'preview result') and result:
            self.say(result, ((_('Copy'), lambda: self.copy_and_close(result)),))

    def copy_and_close(self, text):
        self.clipboard.set_text(text, -1)
        self.bar.dismiss()

    def run_script(self, match):
        action, extension = match.action, match.action.extension
        temporary = None
        if action.script:
            handle, temporary = tempfile.mkstemp(prefix='kopybara-', dir=os.environ.get('XDG_RUNTIME_DIR'))
            with os.fdopen(handle, 'w') as file:
                file.write(action.script)
            path = temporary
        else:
            path = str((extension.folder / action.script_file).resolve())
        direct = not action.interpreter and not temporary and os.access(path, os.X_OK)
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE
                                              | Gio.SubprocessFlags.STDERR_SILENCE)
        launcher.set_cwd(str(extension.folder))
        environment = action.environment(match, self.options(extension))
        for name, value in environment.items():
            launcher.setenv(name, value, True)
        # The text goes to the standard input too, unless the extension asks for another value there
        wanted = 'POPCLIP_' + action.stdin.upper().replace(' ', '_').replace('-', '_')
        given = environment.get(wanted, match.text)

        def clean():
            if temporary:
                os.unlink(temporary)

        try:
            process = launcher.spawnv([path] if direct else [action.interpreter or '/bin/sh', path])
        except GLib.Error:
            clean()
            raise
        job = self.job = object()
        window = self.pointer.active_window()
        self.say(_('Working…'), stay=True)
        limit = GLib.timeout_add_seconds(SCRIPT_SECONDS, lambda: process.force_exit())

        def sent(stream, answer):
            try:
                stream.write_all_finish(answer)
            except GLib.Error:
                pass  # many scripts never read their input
            stream.close_async(GLib.PRIORITY_DEFAULT, None, None)

        def finished(source, answer):
            GLib.source_remove(limit) if GLib.MainContext.default().find_source_by_id(limit) else None
            clean()
            waited = self.job is job and self.pointer.active_window() == window
            if self.job is job:
                self.bar.dismiss()
            try:
                source.wait_finish(answer)
                output = received.steal_as_bytes().get_data() or b''
                if not source.get_successful():
                    raise extensions.ExtensionError('script')
                result = output.decode('utf-8', 'replace').rstrip('\n')
                if action.after.endswith('result') and not result:
                    raise extensions.ExtensionError('no result')
                if action.after.startswith('paste') and not waited:
                    self.clipboard.set_text(result or match.full_text, -1)
                    if not self.bar.get_visible():
                        self.say(_('Done, the result is in the clipboard'))
                    return
                self.step(action.after, match.full_text, result)
            except (GLib.Error, extensions.ExtensionError) as error:
                self.fail(action, error)

        def read(stream, answer):
            try:
                stream.splice_finish(answer)
            except GLib.Error:
                pass  # the exit status tells whether it worked
            process.wait_async(None, finished)

        received = Gio.MemoryOutputStream.new_resizable()
        process.get_stdin_pipe().write_all_async(given.encode(), GLib.PRIORITY_DEFAULT, None, sent)
        received.splice_async(process.get_stdout_pipe(), Gio.OutputStreamSpliceFlags.CLOSE_SOURCE
                              | Gio.OutputStreamSpliceFlags.CLOSE_TARGET, GLib.PRIORITY_DEFAULT, None, read)


def main():
    try:
        locale.setlocale(locale.LC_ALL, '')
    except locale.Error:
        pass
    if sys.argv[1:] == ['list']:
        found, skipped = extensions.load_all((extensions.BUNDLED, config.EXTENSIONS))
        for extension in found:
            print(f'{extension.identifier}: {extension.name}' + (' (runs a script)' if extension.has_script else ''))
        for name, reason in skipped:
            print(f'skipped {name}: {reason}')
        return 0
    if sys.argv[1:]:
        print('Usage: kopybara [list]')
        return 2
    GLib.set_prgname('kopybara')
    Gdk.set_allowed_backends('x11')
    return App().run([])
