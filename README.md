<img src="icon.svg" width="96" alt="">

# Kopybara

A little bar for selected text on Linux.

Select text with the mouse and a small bar of actions appears above it. For Linux on X11, made on Linux Mint Cinnamon.

![The bar above selected text](screenshot.png)

From the left: Copy, Search and Translate. The last three come from the optional examples below: fix mistakes and polish with Claude, and send to Vicinae.

Every button is an extension, even Copy. Extensions use the PopClip format, so many simple ones from [PopClip-Extensions](https://github.com/pilotmoon/PopClip-Extensions) work unchanged.

## Privacy

- Selected text is never stored or logged, and there is no clipboard history.
- Text leaves the computer only when you click an action that sends it, such as Search or Translate.
- Key presses are noticed only while the bar is open, to close it. Which key it was is never read.
- The bar does not appear in password managers. Add more programs under `never-in`.

## Install

    git clone https://github.com/romanbaranovic/kopybara.git
    cd kopybara
    ./install.sh

It needs `python3-yaml python3-xlib python3-gi-cairo gir1.2-gtk-3.0`. Remove it with `./install.sh remove`.

## Add an extension

Make a folder `~/.config/kopybara/extensions/Wikipedia.popclipext` with a file `Config.yaml`:

```yaml
name: Wikipedia
icon: W
url: https://en.wikipedia.org/w/index.php?search=***
```

It works from the next selection. `kopybara list` shows what was loaded, and why anything was skipped.

Supported: `url`, `shell script`, `shell script file`, `interpreter`, `regex`, `requirements`, `options`, `before`, `after`, several `actions`, and `Config.yaml`, `.json` or `.plist`.
Not supported: JavaScript, AppleScript, key presses, macOS services and shortcuts.

A script can do anything you can, so Kopybara asks before running one for the first time, and again after any of its files change.

### Fix and polish text with Claude

`examples/ClaudeWriting.popclipext` corrects or polishes the selected text and puts the result in its place, in any language. It needs [Claude Code](https://claude.com/claude-code), installed and signed in, and it uses your Claude plan. The selected text is sent to Anthropic when you click.

    cp -r examples/ClaudeWriting.popclipext ~/.config/kopybara/extensions/

If you click or type while a script is working, its result is only copied, never pasted in the wrong place.

### Send text to Vicinae

`examples/Vicinae.popclipext` opens the [Vicinae](https://vicinae.com) launcher with the selected text in its search field.

## Settings

`~/.config/kopybara/config.yaml`:

```yaml
order: [kopybara.copy, kopybara.search, kopybara.translate, kopybara.open-link]
disabled: []
hide-after: 5
never-in: [keepassxc, bitwarden]
options:
  kopybara.translate: {language: sk}
```

`never-in` replaces the built-in list.

## Limits

- X11 only, no Wayland.
- Copy takes plain text, without formatting.
- Text selected with the keyboard does not open the bar.

## Tests

    python3 -m unittest discover tests
    sh tests/live.sh    # needs Xephyr

If Kopybara saves you a few clicks, you can [buy me a coffee](https://buymeacoffee.com/rombaran). ☕

Not affiliated with PopClip. MIT license.
