#!/bin/sh
# Installs Kopybara for the current user and starts it with the desktop: ./install.sh [remove]
set -eu
cd "$(dirname "$0")"
DATA=${XDG_DATA_HOME:-$HOME/.local/share}
ICON=$DATA/icons/hicolor/scalable/apps/kopybara.svg
START=${XDG_CONFIG_HOME:-$HOME/.config}/autostart/kopybara.desktop
case "${1:-install}" in
  install)
    python3 -c 'import yaml, Xlib, cairo, gi' || {
      echo "First run: sudo apt install python3-yaml python3-xlib python3-gi-cairo gir1.2-gtk-3.0" >&2; exit 1; }
    rm -rf "$DATA/kopybara"
    mkdir -p "$DATA/kopybara" "$HOME/.local/bin" "$(dirname "$START")"
    cp -r kopybara extensions "$DATA/kopybara/"
    mkdir -p "$(dirname "$ICON")"
    cp icon.svg "$ICON"
    printf '#!/bin/sh\nPYTHONPATH="%s" exec python3 -m kopybara "$@"\n' "$DATA/kopybara" > "$HOME/.local/bin/kopybara"
    chmod +x "$HOME/.local/bin/kopybara"
    printf '[Desktop Entry]\nType=Application\nName=Kopybara\nComment=Actions for selected text\nExec=%s\nIcon=kopybara\n' \
      "$HOME/.local/bin/kopybara" > "$START"
    echo "Installed. It starts with the desktop; to start it now run: kopybara"
    ;;
  remove)
    rm -rf "$DATA/kopybara" "$HOME/.local/bin/kopybara" "$START" "$ICON"
    echo "Removed. Your settings stay in ~/.config/kopybara."
    ;;
  *) echo "Usage: ./install.sh [remove]" >&2; exit 2 ;;
esac
