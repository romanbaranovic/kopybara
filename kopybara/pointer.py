"""Tells when the mouse finished selecting. Key presses are watched only while the bar is open, and never read."""
import struct
import time

from gi.repository import GLib
from Xlib import X, XK, display
from Xlib.ext import xinput, xtest

RAW_KEY, RAW_PRESS, RAW_RELEASE = 13, 15, 16


class Pointer:
    def __init__(self, on_press, on_release, on_dismiss):
        self.on_press, self.on_release, self.on_dismiss = on_press, on_release, on_dismiss
        self.display = display.Display()
        self.root = self.display.screen().root
        # Since version 2.1 releases arrive even while another window holds the mouse
        xinput.XIQueryVersion(display=self.display.display, major_version=2, minor_version=2,
                              opcode=self.display.display.get_extension_major(xinput.extname))
        self.watch_keys(False)
        GLib.io_add_watch(self.display.fileno(), GLib.IO_IN, self._read)

    def watch_keys(self, on):
        mask = 1 << RAW_PRESS | 1 << RAW_RELEASE | (1 << RAW_KEY if on else 0)
        self.root.xinput_select_events([(xinput.AllMasterDevices, mask)])
        self.display.flush()

    def _read(self, *_):
        while self.display.pending_events():
            event = self.display.next_event()
            kind = getattr(event, 'evtype', None)
            if kind == RAW_KEY:
                self.on_dismiss()
            elif kind in (RAW_PRESS, RAW_RELEASE):
                button = struct.unpack_from('<HII', event.data)[2]
                if button > 3:
                    if kind == RAW_PRESS:
                        self.on_dismiss()
                elif kind == RAW_PRESS:
                    self.on_press(button)
                else:
                    self.on_release(button)
        return GLib.SOURCE_CONTINUE

    def active_window(self):
        active = self.root.get_full_property(self.display.intern_atom('_NET_ACTIVE_WINDOW'), X.AnyPropertyType)
        return active.value[0] if active and active.value else 0

    def window_class(self):
        """Class of the active window, in lower case."""
        try:
            window = self.display.create_resource_object('window', self.active_window())
            return ' '.join(window.get_wm_class() or ()).lower()
        except Exception:  # the window may be gone by now
            return ''

    def press_keys(self, letter):
        """Ctrl + letter, sent to the active window."""
        keys = [self.display.keysym_to_keycode(k) for k in (XK.XK_Control_L, XK.string_to_keysym(letter))]
        for kind, order in ((X.KeyPress, keys), (X.KeyRelease, keys[::-1])):
            for key in order:
                xtest.fake_input(self.display, kind, key)
        self.display.sync()
        time.sleep(0.05)
