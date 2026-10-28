#!/bin/bash
# install_systemd.sh — keep the edge running on a Linux VPS.
#
# The Linux counterpart of install_launchagent.sh. It installs the *edge* only
# (AGENT_ROLE=edge): the node half needs macOS apps, so it stays on the Mac.
# The point of running the edge here is that a VPS doesn't sleep — your iPhone
# gets an answer even when the Mac is away, degraded but honest.
#
#   AGENT_TOKEN=... MAC_TOKEN=... MAC_URL=http://100.x.y.z:8766 \
#     ./install_systemd.sh
#
# Needs root (or sudo) to write the unit. Re-run it after any change.
# Uninstall:  sudo systemctl disable --now coo-edge
#             sudo rm /etc/systemd/system/coo-edge.service /etc/coo/edge.env

set -euo pipefail

UNIT_NAME="coo-edge"
UNIT="/etc/systemd/system/$UNIT_NAME.service"
ENV_FILE="/etc/coo/edge.env"
STATE_DIR="/var/lib/coo"          # created by systemd's StateDirectory=
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="$(command -v python3)"

SUDO=""
[ "$(id -u)" -ne 0 ] && SUDO="sudo"

: "${AGENT_TOKEN:?AGENT_TOKEN must be set. Generate one: export AGENT_TOKEN=\$(openssl rand -hex 32)}"
: "${MAC_TOKEN:?MAC_TOKEN must be set — the secret the Mac node authenticates with, and it must match the value set there.}"
: "${MAC_URL:?MAC_URL must be set, e.g. http://100.x.y.z:8766 — the Tailscale address of the Mac.}"

# Reachable only over the tailnet: the edge is the one half with a public IP,
# and invariant 4 is that nothing of Coo's is ever exposed to the internet.
AGENT_HOST="${AGENT_HOST:-tailscale}"
AGENT_PORT="${AGENT_PORT:-8765}"
COO_USER="${COO_USER:-${SUDO_USER:-$(id -un)}}"

case "$MAC_URL" in
  http://100.*|https://100.*) ;;
  *) echo "warning: MAC_URL=$MAC_URL is not a 100.x tailnet address." >&2 ;;
esac

# Values land in an EnvironmentFile verbatim; a quote or newline would either
# break parsing or smuggle in another variable.
for var in AGENT_TOKEN MAC_TOKEN MAC_URL AGENT_HOST AGENT_PORT; do
  case "${!var}" in
    *'"'*|*$'\n'*) echo "$var contains a quote or newline; use a plain value." >&2
                   exit 1 ;;
  esac
done

# --- secrets, kept out of the unit ----------------------------------------
# Unit files are world-readable and `systemctl show` prints Environment= back,
# so the tokens go in a 0600 root-owned file instead. systemd reads it as root
# before dropping to User=, so the service account never needs access to it.
$SUDO install -d -m 755 "$(dirname "$ENV_FILE")"
$SUDO install -m 600 /dev/null "$ENV_FILE"
$SUDO tee "$ENV_FILE" >/dev/null <<ENVEOF
# Written by install_systemd.sh — contains secrets, keep at mode 600.
AGENT_ROLE=edge
AGENT_TOKEN="$AGENT_TOKEN"
AGENT_HOST="$AGENT_HOST"
AGENT_PORT="$AGENT_PORT"
MAC_URL="$MAC_URL"
MAC_TOKEN="$MAC_TOKEN"
# State lives under StateDirectory=, not \$HOME: the unit runs with ProtectHome.
AGENT_HISTORY=$STATE_DIR/history.db
COO_MANIFEST=$STATE_DIR/manifest.json
PYTHONDONTWRITEBYTECODE=1
# Without this, Python block-buffers stdout and journalctl shows nothing the
# service printed until a 8KB buffer fills.
PYTHONUNBUFFERED=1
ENVEOF
$SUDO chmod 600 "$ENV_FILE"

# --- the unit --------------------------------------------------------------
$SUDO tee "$UNIT" >/dev/null <<UNITEOF
[Unit]
Description=Coo edge — the always-on front door
# AGENT_HOST=tailscale fails closed if the tailnet isn't up, so wait for
# tailscaled; Restart= covers the case where it starts but isn't connected yet.
After=network-online.target tailscaled.service
Wants=network-online.target

[Service]
Type=simple
User=$COO_USER
WorkingDirectory=$REPO
EnvironmentFile=$ENV_FILE
ExecStart=$PYTHON $REPO/kernel.py
Restart=always
RestartSec=15

# /var/lib/coo, created and chowned by systemd: the history DB is every request
# you have ever made, so it is not world-readable.
StateDirectory=coo
StateDirectoryMode=0700

NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
# read-only rather than yes: the checkout usually lives under /home.
ProtectHome=read-only
ProtectKernelTunables=yes
ProtectControlGroups=yes
# AF_NETLINK is not optional — netutil.tailnet_ip() shells out to \`ip addr\`,
# which talks to the kernel over a netlink socket.
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX AF_NETLINK

[Install]
WantedBy=multi-user.target
UNITEOF

$SUDO systemctl daemon-reload
$SUDO systemctl enable --now "$UNIT_NAME"

echo "Installed $UNIT_NAME"
echo "  unit:   $UNIT"
echo "  env:    $ENV_FILE (mode 600 — contains your tokens)"
echo "  state:  $STATE_DIR (history.db, manifest.json)"
echo "  user:   $COO_USER"
echo "  edge:   $AGENT_HOST:$AGENT_PORT -> node at $MAC_URL"
echo
echo "Check it:  systemctl status $UNIT_NAME"
echo "Logs:      journalctl -u $UNIT_NAME -f"
