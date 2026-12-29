"""The bar itself: a small window above the selection that never takes the keyboard focus."""
import re

import cairo
import gi
gi.require_version('Gtk', '3.0')
gi.require_foreign('cairo')
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango  # noqa: E402

CSS = b'''
.kopybara { background: transparent; }
.kopybara button { background: transparent; border: none; box-shadow: none; text-shadow: none; color: #fff;
  min-height: 30px; min-width: 22px; padding: 0 9px; margin: 0; border-radius: 6px; font-weight: 500;
  -gtk-icon-shadow: none; outline: none; }
.kopybara button:hover { background: #2f7cf6; }
.kopybara button:active { background: #1f63d0; }
.kopybara label { color: #fff; font-size: 13px; }
.kopybara .message { padding: 6px 10px; }
'''
ARROW, RADIUS, MARGIN, PAGE, ICON = 7, 9, 3, 8, 17
WORDS = re.compile(r'^(?:(?:square|circle|search|filled|monospaced|strike|text|flip[xy]?|scale=\S+|preserve[-\w]*)[\s:]+)+')


def icon_image(action, scale):
    """The icon as an image, or None when the extension has only text for it."""
    path = action.extension.folder / action.icon if action.icon else None
    if not path or path.suffix.lower() not in ('.png', '.svg') or not path.is_file():
        return None
    try:
        picture = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), ICON * scale * 2, ICON * scale, True)
    except GLib.Error:
        return None
    source = Gdk.cairo_surface_create_from_pixbuf(picture, 1, None)
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, picture.get_width(), picture.get_height())
    context = cairo.Context(surface)
    context.set_source_rgb(1, 1, 1)
    if picture.get_has_alpha():
        context.mask_surface(source)  # PopClip icons are one-colour shapes
    else:
        context.set_source_surface(source)
        context.paint()
    surface.set_device_scale(scale, scale)
    return Gtk.Image.new_from_surface(surface)


def icon_text(action):
    text = WORDS.sub('', action.icon.strip())
    if text and len(text) <= 3 and ':' not in text:
        return text
    return action.title if len(action.title) <= 18 else action.title[:17] + '…'


class Bar(Gtk.Window):
    def __init__(self, on_choose, on_hidden):
        super().__init__(type=Gtk.WindowType.POPUP, type_hint=Gdk.WindowTypeHint.TOOLTIP, app_paintable=True)
        self.on_choose, self.on_hidden = on_choose, on_hidden
        self.seconds, self.timer, self.inside = 5, 0, False
        self.arrow_x, self.below = 0, False
        visual = self.get_screen().get_rgba_visual()
        if visual:
            self.set_visual(visual)
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self.get_style_context().add_class('kopybara')
        self.row = Gtk.Box()
        self.add(self.row)
        self.connect('draw', self._draw)
        self.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect('enter-notify-event', self._hover, True)
        self.connect('leave-notify-event', self._hover, False)

    def show_matches(self, matches, x, y, page=0):
        def fill():
            for match in matches[page * PAGE:(page + 1) * PAGE]:
                button = self._button(icon_text(match.action), lambda m=match: self.on_choose(m),
                                      icon_image(match.action, self.get_scale_factor()))
                button.set_tooltip_text(match.action.title)
            if len(matches) > PAGE:
                following = 0 if (page + 1) * PAGE >= len(matches) else page + 1
                self._button('›', lambda: self.show_matches(matches, x, y, following))
        self._show(fill, x, y)

    def show_message(self, text, x, y, buttons=(), stay=False):
        def fill():
            label = Gtk.Label(label=text, wrap=True, max_width_chars=60, xalign=0, lines=8,
                              ellipsize=Pango.EllipsizeMode.END)
            label.get_style_context().add_class('message')
            self.row.add(label)
            for title, action in buttons:
                self._button(title, action)
        self._show(fill, x, y)
        if stay:
            GLib.source_remove(self.timer)
            self.timer = 0

    def contains(self, x, y):
        if not self.get_visible():
            return False
        left, top = self.get_position()
        width, height = self.get_size()
        return left <= x < left + width and top <= y < top + height

    def dismiss(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.get_visible():
            self.hide()
            self.on_hidden()

    def _button(self, text, action, image=None):
        button = Gtk.Button(can_focus=False, relief=Gtk.ReliefStyle.NONE, valign=Gtk.Align.CENTER)
        button.add(image or Gtk.Label(label=text))
        button.connect('clicked', lambda *_: action())
        button.get_accessible().set_name(text)
        self.row.add(button)
        return button

    def _show(self, fill, x, y):
        for child in self.row.get_children():
            self.row.remove(child)
        fill()
        self.row.show_all()
        display = Gdk.Display.get_default()
        area = display.get_monitor_at_point(x, y).get_workarea()
        size = self.row.get_preferred_size()[1]
        width, height = size.width + 2 * MARGIN, size.height + 2 * MARGIN + ARROW
        left = max(area.x + 4, min(x - width // 2, area.x + area.width - width - 4))
        top = y - height - 8
        self.below = top < area.y
        if self.below:
            top = y + 22
        self.arrow_x = max(RADIUS + ARROW, min(x - left, width - RADIUS - ARROW))
        self.row.set_margin_start(MARGIN)
        self.row.set_margin_end(MARGIN)
        self.row.set_margin_top(MARGIN + (ARROW if self.below else 0))
        self.row.set_margin_bottom(MARGIN + (0 if self.below else ARROW))
        self.resize(width, height)
        self.move(left, top)
        self.show()
        self.queue_draw()
        self._start_timer()

    def _start_timer(self):
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(int(self.seconds * 1000), self._timeout)

    def _timeout(self):
        if self.inside:
            return GLib.SOURCE_CONTINUE
        self.timer = 0
        self.dismiss()
        return GLib.SOURCE_REMOVE

    def _hover(self, _window, event, inside):
        if event.detail != Gdk.NotifyType.INFERIOR:
            self.inside = inside
            if not inside and self.get_visible() and self.timer:
                self._start_timer()
        return False

    def _draw(self, _window, context):
        width, height = self.get_allocated_width(), self.get_allocated_height()
        top, bottom = (ARROW, height) if self.below else (0, height - ARROW)
        context.set_operator(cairo.OPERATOR_CLEAR)
        context.paint()
        context.set_operator(cairo.OPERATOR_OVER)
        for corner_x, corner_y, start in ((width - RADIUS, top + RADIUS, -90), (width - RADIUS, bottom - RADIUS, 0),
                                          (RADIUS, bottom - RADIUS, 90), (RADIUS, top + RADIUS, 180)):
            context.arc(corner_x, corner_y, RADIUS, start * 3.14159 / 180, (start + 90) * 3.14159 / 180)
        context.close_path()
        edge, tip = (top, 0) if self.below else (bottom, height)
        context.move_to(self.arrow_x - ARROW, edge)
        context.line_to(self.arrow_x, tip)
        context.line_to(self.arrow_x + ARROW, edge)
        context.close_path()
        context.set_fill_rule(cairo.FILL_RULE_WINDING)
        context.set_source_rgba(0.13, 0.13, 0.15, 0.97)
        context.fill()
        return False
