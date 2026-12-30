#!/bin/sh
# Run IDX Agent on a Raspberry Pi (64-bit Raspberry Pi OS) as two systemd services that start at boot
# and restart if they crash:
#   idx-agent-backend   : uv run idx-agent serve   (API on 127.0.0.1:8000, scheduler, Telegram bot)
#   idx-agent-dashboard : npm run start            (http://<pi-address>:3000 on your network)
# Run it as your normal user (not root); it asks for sudo to write the services.
# Re-run it after `git pull` to update: it re-syncs, rebuilds the dashboard and restarts both.
# Logs: journalctl -u idx-agent-backend -f   ·   remove with ./uninstall.sh
set -eu
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
USER_NAME="$(id -un)"
UV="$(command -v uv || echo "$HOME/.local/bin/uv")"
NPM="$(command -v npm || true)"

[ "$(id -u)" -ne 0 ] || { echo "Run this as your normal user, not with sudo."; exit 1; }
[ -x "$UV" ] || { echo "uv not found. Install it: curl -LsSf https://astral.sh/uv/install.sh | sh"; exit 1; }
[ -n "$NPM" ] || { echo "npm not found. Install Node.js 22 (see README, 'Run it on a Raspberry Pi')."; exit 1; }
NODE_MAJOR="$(node -p 'process.versions.node.split(".")[0]')"
[ "$NODE_MAJOR" -ge 20 ] || { echo "Node $NODE_MAJOR is too old for Next.js 16; install Node 22."; exit 1; }
[ -f "$REPO/backend/.env" ] || { echo "backend/.env is missing: copy backend/.env.example (or your Mac's .env) first."; exit 1; }

echo "1/3 backend: installing Python and packages (first run takes a few minutes)"
(cd "$REPO/backend" && "$UV" sync --no-dev)
echo "2/3 dashboard: installing packages and building"
(cd "$REPO/dashboard" && "$NPM" ci && "$NPM" run build)

PATH_VALUE="$(dirname "$UV"):$(dirname "$NPM"):/usr/local/bin:/usr/bin:/bin"
unit() {  # name description workdir command
  sudo tee "/etc/systemd/system/$1.service" >/dev/null <<UNIT
[Unit]
Description=$2
Wants=network-online.target
After=network-online.target

[Service]
User=$USER_NAME
WorkingDirectory=$3
Environment=PATH=$PATH_VALUE
ExecStart=$4
Restart=always
RestartSec=30

[Install]
WantedBy=multi-user.target
UNIT
}
echo "3/3 services"
unit idx-agent-backend "IDX Agent backend (API, scheduler, Telegram)" "$REPO/backend" "$UV run --no-dev idx-agent serve"
unit idx-agent-dashboard "IDX Agent dashboard" "$REPO/dashboard" "$NPM run start"
sudo systemctl daemon-reload
sudo systemctl enable idx-agent-backend idx-agent-dashboard
sudo systemctl restart idx-agent-backend idx-agent-dashboard
echo "Done. Open http://$(hostname).local:3000 (or http://$(hostname -I | cut -d' ' -f1):3000)."
echo "Status: systemctl status idx-agent-backend idx-agent-dashboard  ·  logs: journalctl -u idx-agent-backend -f"
