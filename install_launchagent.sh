#!/bin/bash
# install_launchagent.sh — keep Coo running across logins and reboots.
#
# "Text your Mac home" only works if the Mac is actually listening, so the
# kernel shouldn't depend on you remembering to run it in a terminal.
#
#   AGENT_TOKEN=... ./install_launchagent.sh                  # both halves here
#   AGENT_ROLE=mac MAC_TOKEN=... ./install_launchagent.sh      # node only
#
# AGENT_ROLE picks what this Mac runs, and that decides which settings the
# agent needs:
#   all  (default) edge + node on this Mac — AGENT_TOKEN, and the node stays
#        on loopback where only the local edge can reach it
#   mac  the node only, with the edge on a VPS — MAC_TOKEN, tailnet-only
#   edge the front door only, with the node elsewhere — AGENT_TOKEN, MAC_URL,
#        MAC_TOKEN (mostly for testing; on a VPS use systemd instead)
#
# Re-run it any time you change a setting; it replaces the existing agent.
# Uninstall:  launchctl bootout gui/$(id -u)/com.coo.kernel
#             rm ~/Library/LaunchAgents/com.coo.kernel.plist

set -euo pipefail

LABEL="com.coo.kernel"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="$(command -v python3)"
LOG="$HOME/Library/Logs/coo-kernel.log"

AGENT_ROLE="${AGENT_ROLE:-all}"
case "$AGENT_ROLE" in
  all|edge|mac) ;;
  *) echo "AGENT_ROLE must be one of: all, edge, mac (got '$AGENT_ROLE')" >&2
     exit 1 ;;
esac

MAC_PORT="${MAC_PORT:-8766}"

esc() { python3 -c 'import html,sys; print(html.escape(sys.argv[1]))' "$1"; }

ENV_XML=""
add_env() { ENV_XML+="    <key>$1</key><string>$(esc "$2")</string>"$'\n'; }

add_env AGENT_ROLE "$AGENT_ROLE"
# Python block-buffers stdout when it is a file rather than a terminal, so
# without this the log stays empty for hours and is useless at exactly the
# moment you open it.
add_env PYTHONUNBUFFERED "1"

# --- the front door (roles: all, edge) ------------------------------------
if [ "$AGENT_ROLE" != "mac" ]; then
  : "${AGENT_TOKEN:?AGENT_TOKEN must be set. Generate one: export AGENT_TOKEN=\$(openssl rand -hex 32)}"

  # Default to tailnet-only: reachable from your iPhone anywhere, but not from
  # whatever Wi-Fi you happen to join. Set AGENT_HOST=127.0.0.1 to keep it local.
  AGENT_HOST="${AGENT_HOST:-tailscale}"
  AGENT_PORT="${AGENT_PORT:-8765}"

  # Where the node is. On one machine that's loopback; with the node split off
  # it is the Mac's 100.x address, and then the edge needs MAC_TOKEN too.
  MAC_URL="${MAC_URL:-http://127.0.0.1:$MAC_PORT}"
  if [ "$AGENT_ROLE" = "edge" ] && [ -z "${MAC_TOKEN:-}" ]; then
    echo "AGENT_ROLE=edge needs MAC_TOKEN — the node's own secret, not AGENT_TOKEN." >&2
    exit 1
  fi

  add_env AGENT_TOKEN "$AGENT_TOKEN"
  add_env AGENT_HOST "$AGENT_HOST"
  add_env AGENT_PORT "$AGENT_PORT"
  add_env MAC_URL "$MAC_URL"
fi

# --- the node and its model (roles: all, mac) -----------------------------
if [ "$AGENT_ROLE" != "edge" ]; then
  # In `all` mode the node answers only the edge on this machine, so loopback
  # is right and MAC_TOKEN is optional. Split off, it is exposed to the tailnet
  # and the token is what stands between the tailnet and this Mac's apps.
  if [ "$AGENT_ROLE" = "mac" ]; then
    MAC_HOST="${MAC_HOST:-tailscale}"
    : "${MAC_TOKEN:?MAC_TOKEN must be set for AGENT_ROLE=mac. Generate one: export MAC_TOKEN=\$(openssl rand -hex 32)}"
  else
    MAC_HOST="${MAC_HOST:-127.0.0.1}"
  fi

  AGENT_PROVIDER="${AGENT_PROVIDER:-openai}"
  OPENAI_BASE_URL="${OPENAI_BASE_URL:-http://localhost:11434/v1}"
  AGENT_MODEL="${AGENT_MODEL:-llama3:8b}"

  add_env MAC_HOST "$MAC_HOST"
  add_env MAC_PORT "$MAC_PORT"
  add_env AGENT_PROVIDER "$AGENT_PROVIDER"
  add_env OPENAI_BASE_URL "$OPENAI_BASE_URL"
  add_env AGENT_MODEL "$AGENT_MODEL"
  # Only the node resolves, so only the node needs a provider key. Passed
  # through when set: a hosted provider is unusable without one.
  [ -n "${ANTHROPIC_API_KEY:-}" ] && add_env ANTHROPIC_API_KEY "$ANTHROPIC_API_KEY"
  [ -n "${OPENAI_API_KEY:-}" ] && add_env OPENAI_API_KEY "$OPENAI_API_KEY"
fi

[ -n "${MAC_TOKEN:-}" ] && add_env MAC_TOKEN "$MAC_TOKEN"

mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"

cat > "$PLIST" <<PLISTEOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$(esc "$PYTHON")</string>
    <string>$(esc "$REPO/kernel.py")</string>
  </array>
  <key>WorkingDirectory</key><string>$(esc "$REPO")</string>
  <key>EnvironmentVariables</key>
  <dict>
$ENV_XML  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <!-- A host of 'tailscale' fails fast if the tailnet isn't up yet at login;
       KeepAlive plus this throttle retries until Tailscale connects. -->
  <key>ThrottleInterval</key><integer>15</integer>
  <key>StandardOutPath</key><string>$(esc "$LOG")</string>
  <key>StandardErrorPath</key><string>$(esc "$LOG")</string>
</dict>
</plist>
PLISTEOF

# The plist holds your tokens, so keep it owner-readable only.
chmod 600 "$PLIST"

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"

echo "Installed $LABEL"
echo "  plist:  $PLIST (chmod 600 — contains your tokens)"
echo "  log:    $LOG"
echo "  role:   $AGENT_ROLE"
[ "$AGENT_ROLE" != "mac" ]  && echo "  edge:   $AGENT_HOST:$AGENT_PORT -> node at $MAC_URL"
[ "$AGENT_ROLE" != "edge" ] && echo "  node:   $MAC_HOST:$MAC_PORT"
echo
echo "Check it:  launchctl print gui/$(id -u)/$LABEL | head -20"
echo "Logs:      tail -f $LOG"
