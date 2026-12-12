#!/usr/bin/env bash
# Sets up TrainSDR as a service on Debian or Ubuntu, or updates it, once it is installed in /opt/trainsdr:
#   sudo bash /opt/trainsdr/deploy/install.sh
# Safe to run again. It never overwrites your config.
#
# Install the RTL-SDR driver and TrainSDR first (see README.md); this script installs no packages or drivers.
# It changes the system (see "What the installer changes" in README.md):
#   - creates the system account "trainsdr" (group plugdev), which runs the service
#   - creates /etc/trainsdr/trainsdr.toml and the trainsdr systemd service
#   - updates /opt/trainsdr/.venv, as the owner of /opt/trainsdr
#   - marks /opt/trainsdr as a safe directory for git, system-wide
set -euo pipefail
umask 022   # the trainsdr account must be able to read what is installed

APP=/opt/trainsdr
CONF=/etc/trainsdr/trainsdr.toml

say() { printf '\n== %s\n' "$*"; }
die() { echo "install.sh: $*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "run it with sudo"
[ "$(cd "$(dirname "$0")/.." && pwd -P)" = "$APP" ] ||
    die "TrainSDR must be installed in $APP (see README.md)"
command -v python3 >/dev/null && python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' ||
    die "Python 3.11 or newer is required"
[ -x "$APP/.venv/bin/pip" ] || die "install TrainSDR first: there is no $APP/.venv (see README.md)"

say "Updating TrainSDR"
owner=$(stat -c %U "$APP")    # work as this user, so their files do not become root's
runuser -u "$owner" -- "$APP/.venv/bin/pip" install --no-cache-dir -e "$APP"
git config --system --get-all safe.directory 2>/dev/null | grep -qx "$APP" ||
    git config --system --add safe.directory "$APP"    # so the version shows in Home Assistant

id trainsdr >/dev/null 2>&1 || useradd --system --groups plugdev trainsdr
usermod -aG plugdev trainsdr

mkdir -p "$(dirname "$CONF")"
if [ ! -f "$CONF" ]; then
    if [ -f "$APP/trainsdr.toml" ]; then
        say "Using your $APP/trainsdr.toml as the service config"
        cp "$APP/trainsdr.toml" "$CONF"
    else
        cp "$APP/trainsdr.example.toml" "$CONF"
    fi
fi
chown trainsdr "$CONF"
chmod 600 "$CONF"

cp "$APP/deploy/trainsdr.service" /etc/systemd/system/
systemctl daemon-reload

if cmp -s "$CONF" "$APP/trainsdr.example.toml"; then
    say "Installed. Not started yet: the config still has the example values."
    cat <<EOF
1. Set the listener name and MQTT broker:  sudo nano $CONF
2. Test the connection:  sudo -u trainsdr $APP/.venv/bin/trainsdr --config $CONF test-mqtt
3. Start it now and at every boot:  sudo systemctl enable --now trainsdr
EOF
else
    say "Starting the service"
    systemctl enable trainsdr
    systemctl restart --no-block trainsdr
    echo "Watch it with:  journalctl -u trainsdr -f"
fi

if ! ls /usr/local/lib/librtlsdr.so* >/dev/null 2>&1; then
    say "Warning: no RTL-SDR Blog driver found in /usr/local/lib. See the driver steps in README.md."
fi
