#!/bin/bash
# System parts of one plinth version, as root: root helper + sudoers rule, Wi-Fi setup hotspot, runtime folder,
# services, boot splash. Called by setup.sh and – after an update – by the app (helper system-apply), so that a
# one-click update brings these parts along, too.
#
#   sudo bash system/apply.sh USER            (from the version folder, e.g. ~/plinth/current)
#
# Repeatable. Writes the version to /usr/local/lib/plinth/system-version when everything went through.
# NP_TEST=1: no initramfs, no daemon-reload, no service restarts (container tests).
set -euo pipefail

[ "$(id -u)" = 0 ] || { echo "apply.sh needs root" >&2; exit 1; }
NP_USER="${1:-}"
[[ "$NP_USER" =~ ^[a-z_][a-z0-9_-]*$ ]] && id "$NP_USER" >/dev/null 2>&1 || { echo "invalid user" >&2; exit 2; }
HOME_DIR=$(getent passwd "$NP_USER" | cut -d: -f6)
DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)        # the version folder
SYS="$DIR/system"
VERSION=$(tr -d '[:space:]' < "$DIR/VERSION")
TEST=${NP_TEST:-0}
PY="$DIR/venv/bin/python"
export PYTHONDONTWRITEBYTECODE=1    # no root-owned __pycache__ in the user's version folders
[ -x "$PY" ] || PY=python3
info() { printf '    %s\n' "$*"; }

# ---------- root helper (the only way the app gets root rights) ----------
install -d -o root -g root -m 0755 /usr/local/lib/plinth
install -o root -g root -m 0755 "$SYS/plinth-helper" /usr/local/lib/plinth/helper
TMP=$(mktemp)
echo "$NP_USER ALL=(root) NOPASSWD: /usr/local/lib/plinth/helper" > "$TMP"
visudo -cqf "$TMP" || { rm -f "$TMP"; echo "invalid sudoers rule" >&2; exit 1; }
install -o root -g root -m 0440 "$TMP" /etc/sudoers.d/plinth
rm -f "$TMP"
info "Helper for restart/shutdown/name/Wi-Fi set up"

# ---------- Wi-Fi setup hotspot (app/plinth/wifi.py) ----------
# In the hotspot every name resolves to the stand, so phones open the setup page by themselves ("sign in to
# network"). Only applies to shared connections, i.e. the hotspot.
if [ -d /etc/NetworkManager ]; then
  install -d /etc/NetworkManager/dnsmasq-shared.d
  echo "address=/#/10.42.0.1" > /etc/NetworkManager/dnsmasq-shared.d/plinth-portal.conf
  info "Wi-Fi setup hotspot prepared"
fi

# ---------- runtime folder and services ----------
echo "d /run/plinth 0770 $NP_USER $NP_USER -" > /etc/tmpfiles.d/plinth.conf
systemd-tmpfiles --create /etc/tmpfiles.d/plinth.conf 2>/dev/null || install -d -o "$NP_USER" -g "$NP_USER" -m 0770 /run/plinth
for unit in plinth-display plinth-button; do
  sed -e "s|@USER@|$NP_USER|g" -e "s|@HOME@|$HOME_DIR|g" "$SYS/$unit.service" > "/etc/systemd/system/$unit.service"
done
if [ "$TEST" = 0 ]; then
  systemctl daemon-reload
  systemctl try-restart plinth-button.service || true    # the button service runs from the current version
fi

# ---------- boot splash ----------
THEME=/usr/share/plymouth/themes/plinth
install -d "$THEME"
SPLASH_TMP=$(mktemp -d)
if "$PY" "$SYS/make_splash.py" "$SPLASH_TMP" >/dev/null 2>&1; then
  rm -f "$THEME"/*.png      # images of older splash versions (e.g. the level bars)
  install -m 0644 "$SPLASH_TMP"/*.png "$SYS/plymouth/plinth.plymouth" "$SYS/plymouth/plinth.script" "$THEME/"
  if [ "$TEST" = 0 ]; then
    info "Setting the splash theme (rebuilds the initramfs, takes a while) …"
    nice -n 19 plymouth-set-default-theme -R plinth >/dev/null
  else
    plymouth-set-default-theme plinth >/dev/null 2>&1 || true
  fi
else
  echo "Splash images not created" >&2; rm -rf "$SPLASH_TMP"; exit 1
fi
rm -rf "$SPLASH_TMP"
# Don't end Plymouth when the system has finished booting: the loading animation keeps running until the app
# ends it itself (helper splash-quit). Otherwise ~10 s of a frozen image or console/boot text in between.
# Emergency brake: after 120 s the splash ends anyway (app does not start).
install -d /etc/systemd/system/plymouth-quit.service.d /etc/systemd/system/plymouth-quit-wait.service.d
printf '[Service]\nType=simple\nRemainAfterExit=no\nExecStart=\nExecStart=-/bin/sh -c "sleep 120; exec /usr/bin/plymouth quit --retain-splash"\n' \
  > /etc/systemd/system/plymouth-quit.service.d/plinth.conf
printf '[Service]\nExecStart=\nExecStart=/bin/true\n' > /etc/systemd/system/plymouth-quit-wait.service.d/plinth.conf
[ "$TEST" = 0 ] && systemctl daemon-reload
info "Boot splash installed"

# earlier versions left root-owned __pycache__ files here; the updater could not delete old versions then
[ -d "$HOME_DIR/plinth" ] && find "$HOME_DIR/plinth" -xdev -user root -exec chown -h "$NP_USER:" {} + 2>/dev/null || true

echo "$VERSION" > /usr/local/lib/plinth/system-version
info "System parts of version $VERSION applied"
