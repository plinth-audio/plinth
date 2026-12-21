#!/bin/bash
# Set up plinth – run on the Pi as a normal user (asks for the sudo password once):
#
#   bash ~/plinth-src/setup.sh            everything: packages, app, services, silent boot, audio
#   bash ~/plinth-src/setup.sh --quick    only reinstall and restart the app (development)
#
# Options:
#   --rotate 90|270      display rotation (default 90; upside down → 270)
#   --name NAME          name on the network (default: plinth, only if it is still "raspberrypi")
#   --repo OWNER/NAME    GitHub repo for updates (otherwise the previous one stays)
#
# Repeatable: every step checks whether it is already done. From a Mac, deploy.sh is the easiest way.
# Testing in a container: NP_TEST=1 (no services started, no initramfs), NP_BOOT_DIR=… (cmdline/config).
set -euo pipefail

SRC=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
QUICK=0; ROTATE=""; NAME=""; REPO=""
while [ $# -gt 0 ]; do
  case "$1" in
    --quick) QUICK=1 ;;
    --rotate) ROTATE="$2"; shift ;;
    --name) NAME="$2"; shift ;;
    --repo) REPO="$2"; shift ;;
    -h|--help) sed -n '2,15p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

TEST=${NP_TEST:-0}
BOOT=${NP_BOOT_DIR:-/boot/firmware}
NP_USER=$(id -un)
HOME_DIR=$(getent passwd "$NP_USER" | cut -d: -f6)
ROOT="$HOME_DIR/plinth"
CONF="$HOME_DIR/.config/plinth"

say()  { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
info() { printf '    %s\n' "$*"; }
warn() { printf '\033[33m    ! %s\033[0m\n' "$*"; }
die()  { printf '\033[31m    ✗ %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" != 0 ] || die "Please run as a normal user (not with sudo) – sudo is used where needed."
[ -n "$ROTATE" ] && { [ "$ROTATE" = 90 ] || [ "$ROTATE" = 270 ] || die "--rotate: 90 or 270"; }
[ -n "$NAME" ] && { [[ "$NAME" =~ ^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$ ]] || die "--name: only a–z, 0–9 and hyphen"; }

# ---------------------------------------------------------------- check the source
VERSION=$(tr -d '[:space:]' < "$SRC/VERSION" 2>/dev/null) || die "VERSION missing in $SRC"
if [ -f "$SRC/web/index.html" ]; then WEB="$SRC/web"                       # release package
elif [ -f "$SRC/web/.output/public/index.html" ]; then WEB="$SRC/web/.output/public"   # development folder
else die "Web interface not built. On your computer: cd web && pnpm generate (deploy.sh does this for you)."
fi

say "plinth $VERSION for user $NP_USER"
sudo -n true 2>/dev/null || sudo -v || die "sudo is required"   # -v asks even with NOPASSWD (verifypw)
ARCH=$(uname -m)
MODEL=$(tr -d '\0' < /proc/device-tree/model 2>/dev/null || echo "unknown")
info "Device: $MODEL ($ARCH)"
[ "$ARCH" = aarch64 ] || warn "Not a 64-bit system ($ARCH). For the Zero 2 please use Raspberry Pi OS Lite 64-bit."

# ---------------------------------------------------------------- packages
if [ "$QUICK" = 0 ]; then
  say "Installing packages"
  PKGS="python3 python3-venv python3-pip python3-libgpiod libportaudio2 alsa-utils fonts-inter fonts-noto-cjk plymouth
        plymouth-themes avahi-daemon wireless-tools rsync libgbm1 libdrm2 libegl1 libgles2 sudo"
  # vcgencmd (undervoltage detection): raspi-utils or libraspberrypi-bin, depending on the version
  for p in raspi-utils libraspberrypi-bin; do
    if apt-cache show "$p" >/dev/null 2>&1; then PKGS="$PKGS $p"; break; fi
  done
  sudo apt-get update -qq
  # shellcheck disable=SC2086
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends $PKGS >/dev/null
  info "ok"
fi

# ---------------------------------------------------------------- migration from the working title "nowplaying"
# Older installations were called "nowplaying" (folders, services, splash). Migrate once; this needs the
# full run (services are recreated), so --quick is ignored. The name on the network stays unchanged.
OLD_ROOT="$HOME_DIR/nowplaying"
if [ -d "$OLD_ROOT" ] || [ -f /etc/systemd/system/nowplaying-display.service ]; then
  say "Migration: nowplaying → plinth"
  QUICK=0
  sudo systemctl disable --now nowplaying-display.service nowplaying-button.service >/dev/null 2>&1 || true
  sudo rm -f /etc/systemd/system/nowplaying-display.service /etc/systemd/system/nowplaying-button.service
  if [ -d "$OLD_ROOT" ] && [ ! -e "$ROOT" ]; then mv "$OLD_ROOT" "$ROOT"; info "$OLD_ROOT → $ROOT"; fi
  if [ -d "$HOME_DIR/.config/nowplaying" ] && [ ! -e "$CONF" ]; then
    mv "$HOME_DIR/.config/nowplaying" "$CONF"; info "Settings → $CONF"
  fi
  rm -rf "$HOME_DIR/nowplaying-src"          # old copy from deploy.sh (now ~/plinth-src)
  sudo rm -rf /usr/local/lib/nowplaying /usr/share/plymouth/themes/nowplaying
  sudo rm -f /etc/sudoers.d/nowplaying /etc/tmpfiles.d/nowplaying.conf \
    /etc/systemd/system/plymouth-quit.service.d/nowplaying.conf /etc/systemd/system/plymouth-quit-wait.service.d/nowplaying.conf
  for f in cmdline.txt config.txt; do
    if [ -f "$BOOT/$f.nowplaying-orig" ] && [ ! -f "$BOOT/$f.plinth-orig" ]; then
      sudo mv "$BOOT/$f.nowplaying-orig" "$BOOT/$f.plinth-orig"
    fi
  done
  [ -f "$BOOT/config.txt" ] && sudo sed -i '/# --- nowplaying (setup.sh) ---/,/# --- nowplaying Ende ---/d' "$BOOT/config.txt"
  [ "$TEST" = 0 ] && sudo systemctl daemon-reload
  info "ok"
fi

# ---------------------------------------------------------------- install the app
say "Installing the app to $ROOT"
mkdir -p "$ROOT/versions" "$ROOT/venvs" "$ROOT/state" "$CONF"
NEW="$ROOT/versions/.new-$VERSION"
rm -rf "$NEW"; mkdir -p "$NEW/app"
cp -R "$SRC/app/plinth" "$SRC/app/requirements.txt" "$NEW/app/"
[ -d "$SRC/app/examples" ] && cp -R "$SRC/app/examples" "$NEW/app/"
cp -R "$WEB" "$NEW/web"
cp -R "$SRC/system" "$NEW/system"
cp "$SRC/launcher.py" "$NEW/launcher.py"
echo "$VERSION" > "$NEW/VERSION"
find "$NEW" -name __pycache__ -type d -prune -exec rm -rf {} +
OLD_REPO=$(cat "$ROOT/current/REPO" 2>/dev/null || cat "$SRC/REPO" 2>/dev/null || true)
echo "${REPO:-$OLD_REPO}" > "$NEW/REPO"
[ -n "${REPO:-$OLD_REPO}" ] || info "No GitHub repo set – one-click updates only after --repo."

# Python environment per state of requirements.txt (same method as the updater)
HASH=$(sha256sum "$NEW/app/requirements.txt" | cut -c1-16)
VENV="$ROOT/venvs/$HASH"
if [ ! -x "$VENV/bin/python" ]; then
  info "Creating the Python environment (takes a few minutes the first time) …"
  rm -rf "$ROOT/venvs/.new-$HASH"
  python3 -m venv "$ROOT/venvs/.new-$HASH"
  "$ROOT/venvs/.new-$HASH/bin/python" -m pip install -q --disable-pip-version-check -r "$NEW/app/requirements.txt"
  mv "$ROOT/venvs/.new-$HASH" "$VENV"
fi
ln -s "../../venvs/$HASH" "$NEW/venv"
"$VENV/bin/python" -c "import numpy, pygame, sounddevice, aiohttp" 2>/dev/null \
  || die "Python packages incomplete ($VENV). Delete the folder and run setup.sh again."

# switch: current → new version, previous → the old one (if it is a different version)
PREV=""
[ -e "$ROOT/current" ] && PREV=$(readlink -e "$ROOT/current")
TARGET="$ROOT/versions/$VERSION"
rm -rf "$TARGET.old"; [ -d "$TARGET" ] && mv "$TARGET" "$TARGET.old"
mv "$NEW" "$TARGET"
rm -rf "$TARGET.old"
ln -sfn "versions/$VERSION" "$ROOT/current.tmp" && mv -Tf "$ROOT/current.tmp" "$ROOT/current"
if [ -n "$PREV" ] && [ "$PREV" != "$TARGET" ] && [ -d "$PREV" ]; then
  ln -sfn "versions/$(basename "$PREV")" "$ROOT/previous.tmp" && mv -Tf "$ROOT/previous.tmp" "$ROOT/previous"
fi
cp "$TARGET/launcher.py" "$ROOT/launcher.py"
info "Version $VERSION is active"

# settings for the display (kept across updates)
if [ ! -f "$CONF/stand.env" ]; then
  cat > "$CONF/stand.env" <<EOF
# Settings for the plinth-display service (after a change: sudo systemctl restart plinth-display)
# Display rotation: 90 or 270 (if the image is upside down, use the other value)
NP_ROTATE=${ROTATE:-90}
# further app options, e.g. --device 1
NP_ARGS=
EOF
elif [ -n "$ROTATE" ]; then
  sed -i "s/^NP_ROTATE=.*/NP_ROTATE=$ROTATE/" "$CONF/stand.env"
fi
ROT=$(sed -n 's/^NP_ROTATE=//p' "$CONF/stand.env"); ROT=${ROT:-90}

if [ "$QUICK" = 1 ]; then
  say "Restarting the display"
  if [ "$TEST" = 0 ]; then sudo systemctl restart plinth-display plinth-button; fi
  info "Done. Log: journalctl -u plinth-display -f"
  exit 0
fi

# ---------------------------------------------------------------- permissions and services
say "Permissions and services"
sudo install -d -o root -g root -m 0755 /usr/local/lib/plinth
sudo install -o root -g root -m 0755 "$TARGET/system/plinth-helper" /usr/local/lib/plinth/helper
TMP=$(mktemp)
echo "$NP_USER ALL=(root) NOPASSWD: /usr/local/lib/plinth/helper" > "$TMP"
sudo visudo -cqf "$TMP" || die "invalid sudoers rule"
sudo install -o root -g root -m 0440 "$TMP" /etc/sudoers.d/plinth
rm -f "$TMP"
info "Helper for restart/shutdown/name set up"

for g in video render audio gpio input; do
  if getent group "$g" >/dev/null && ! grep -qx "$g" <<< "$(id -nG "$NP_USER" | tr ' ' '\n')"; then
    sudo usermod -aG "$g" "$NP_USER"; info "Added group $g"
  fi
done

echo "d /run/plinth 0770 $NP_USER $NP_USER -" | sudo tee /etc/tmpfiles.d/plinth.conf >/dev/null
sudo systemd-tmpfiles --create /etc/tmpfiles.d/plinth.conf 2>/dev/null || sudo install -d -o "$NP_USER" -g "$NP_USER" -m 0770 /run/plinth

for unit in plinth-display plinth-button; do
  sed -e "s|@USER@|$NP_USER|g" -e "s|@HOME@|$HOME_DIR|g" "$TARGET/system/$unit.service" \
    | sudo tee "/etc/systemd/system/$unit.service" >/dev/null
done
if [ "$TEST" = 0 ]; then sudo systemctl daemon-reload; fi
sudo systemctl enable plinth-display.service plinth-button.service >/dev/null 2>&1 \
  || warn "Services could not be enabled"
# no login console on the display
sudo systemctl disable getty@tty1.service >/dev/null 2>&1 || true
sudo systemctl mask getty@tty1.service >/dev/null 2>&1 || true
info "Services plinth-display and plinth-button enabled, console on tty1 off"

# ---------------------------------------------------------------- silent boot
say "Silent boot without console (boot partition $BOOT)"
[ -f "$BOOT/cmdline.txt" ] || die "$BOOT/cmdline.txt not found"
[ -f "$BOOT/cmdline.txt.plinth-orig" ] || sudo cp "$BOOT/cmdline.txt" "$BOOT/cmdline.txt.plinth-orig"
[ -f "$BOOT/config.txt.plinth-orig" ] || sudo cp "$BOOT/config.txt" "$BOOT/config.txt.plinth-orig"
# rotation for splash and kernel: app --rotate 90 (top of the image on the left) ↔ panel "left_side_up"
if [ "$ROT" = 270 ]; then ORIENT=right_side_up; else ORIENT=left_side_up; fi
sudo python3 - "$BOOT/cmdline.txt" "$ORIENT" <<'PY'
import sys
path, orient = sys.argv[1], sys.argv[2]
words = open(path).read().split()
drop = ("quiet", "splash", "plymouth.ignore-serial-consoles", "logo.nologo")
drop_prefix = ("loglevel=", "vt.global_cursor_default=", "consoleblank=", "video=HDMI-A-1:", "console=tty")
words = [w for w in words if w not in drop and not w.startswith(drop_prefix)]
words += ["console=tty3", "quiet", "splash", "plymouth.ignore-serial-consoles", "loglevel=0", "logo.nologo",
          "vt.global_cursor_default=0", "consoleblank=0", f"video=HDMI-A-1:panel_orientation={orient}"]
open(path, "w").write(" ".join(words) + "\n")
PY
info "cmdline.txt: $(cat "$BOOT/cmdline.txt")"
sudo python3 - "$BOOT/config.txt" <<'PY'
import re, sys
path = sys.argv[1]
text = open(path).read()
block = ("# --- plinth (setup.sh) ---\n[all]\n"
         "# no rainbow image, no warning symbols on the display\n"
         "disable_splash=1\navoid_warnings=1\n# --- plinth end ---\n")
text = re.sub(r"# --- plinth \(setup\.sh\) ---.*?# --- plinth end ---\n?", "", text, flags=re.S)
open(path, "w").write(text.rstrip("\n") + "\n\n" + block)
PY
info "config.txt: disable_splash=1, avoid_warnings=1"

THEME=/usr/share/plymouth/themes/plinth
sudo install -d "$THEME"
sudo rm -f "$THEME"/*.png   # images of older splash versions (e.g. the level bars)
SPLASH_TMP=$(mktemp -d)
"$VENV/bin/python" "$TARGET/system/make_splash.py" "$SPLASH_TMP" >/dev/null 2>&1 || die "Splash images not created"
sudo install -m 0644 "$SPLASH_TMP"/*.png "$TARGET/system/plymouth/plinth.plymouth" \
  "$TARGET/system/plymouth/plinth.script" "$THEME/"
rm -rf "$SPLASH_TMP"
if [ "$TEST" = 0 ]; then
  info "Setting the splash theme (rebuilds the initramfs, takes a while) …"
  sudo plymouth-set-default-theme -R plinth >/dev/null
else
  sudo plymouth-set-default-theme plinth >/dev/null 2>&1 || true
fi
# Don't end Plymouth when the system has finished booting: the loading animation keeps running until the app
# ends it itself (helper splash-quit). Otherwise ~10 s of a frozen image or console/boot text in between.
# Emergency brake: after 120 s the splash ends anyway (app does not start).
sudo install -d /etc/systemd/system/plymouth-quit.service.d /etc/systemd/system/plymouth-quit-wait.service.d
printf '[Service]\nType=simple\nRemainAfterExit=no\nExecStart=\nExecStart=-/bin/sh -c "sleep 120; exec /usr/bin/plymouth quit --retain-splash"\n' \
  | sudo tee /etc/systemd/system/plymouth-quit.service.d/plinth.conf >/dev/null
printf '[Service]\nExecStart=\nExecStart=/bin/true\n' | sudo tee /etc/systemd/system/plymouth-quit-wait.service.d/plinth.conf >/dev/null
[ "$TEST" = 0 ] && sudo systemctl daemon-reload
info "plinth splash active (rotation $ORIENT), runs until the app starts"

# ---------------------------------------------------------------- audio
say "Sound card"
CARDS=$(arecord -l 2>/dev/null || true)
if grep -q "\[Device\]\|: Device" <<< "$CARDS"; then
  # (defaults.pcm.card Device no longer works from alsa-lib 1.2.14/Debian 13: "card is not a string")
  printf 'pcm.!default {\n  type plug\n  slave.pcm "hw:Device"\n}\nctl.!default {\n  type hw\n  card "Device"\n}\n' \
    | sudo tee /etc/asound.conf >/dev/null
  amixer -q -c Device sset Mic 100% cap 2>/dev/null || warn "Control \"Mic\" not found"
  sudo alsactl store 2>/dev/null || true
  info "USB sound card is the default, microphone at 100 %"
else
  warn "USB sound card (\"Device\") not found. Connect it (Pi switched off!) and run setup.sh again."
fi

# ---------------------------------------------------------------- name on the network
say "Name on the network"
CUR=$(hostname)
if [ "$TEST" = 1 ]; then
  info "Test: name stays $CUR"
elif [ -n "$NAME" ] && [ "$NAME" != "$CUR" ]; then
  sudo /usr/local/lib/plinth/helper hostname "$NAME"; CUR=$NAME
elif [ "$CUR" = raspberrypi ]; then
  sudo /usr/local/lib/plinth/helper hostname plinth; CUR=plinth
fi
info "http://$CUR.local"

# ---------------------------------------------------------------- done
say "Done"
info "After a restart the display shows the splash and then the app – no console."
info "Web interface: http://$CUR.local  (set a password on first visit)"
info "Log: journalctl -u plinth-display -f"
info "Restart needed now: sudo reboot"
