#!/bin/sh
# Runs the live test on its own screen, so it does not touch yours
set -eu
cd "$(dirname "$0")/.."
T=$(mktemp -d); mkdir -p "$T/config" "$T/state" "$T/data/applications" "${SHOTS:=$T}"
export SHOTS OPENED="$T/opened" XDG_CONFIG_HOME="$T/config" XDG_STATE_HOME="$T/state" XDG_DATA_HOME="$T/data"
printf '#!/bin/sh\nprintf %%s "$1" > "%s"\n' "$OPENED" > "$T/open"; chmod +x "$T/open"
printf '[Desktop Entry]\nType=Application\nName=T\nExec=%s %%u\nMimeType=x-scheme-handler/https;\n' "$T/open" > "$T/data/applications/t.desktop"
printf '[Default Applications]\nx-scheme-handler/https=t.desktop\n' > "$T/config/mimeapps.list"
printf '<busconfig><type>session</type><listen>unix:tmpdir=/tmp</listen><policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy></busconfig>' > "$T/bus.conf"
Xephyr :97 -screen 700x420 -ac -br -noreset -title kopybara-test >/dev/null 2>&1 & X=$!
trap 'kill $X 2>/dev/null; rm -rf "$T"' EXIT
sleep 1
export DISPLAY=:97 GDK_SCALE=1 GDK_BACKEND=x11 GTK_USE_PORTAL=0 NO_AT_BRIDGE=1
unset WAYLAND_DISPLAY
timeout 60 dbus-run-session --config-file="$T/bus.conf" sh -c 'python3 -m kopybara 2>&1 & B=$!; python3 tests/live.py; R=$?; kill $B; exit $R'
