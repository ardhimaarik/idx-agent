#!/bin/sh
# Stop and remove the IDX Agent systemd services. Your data (backend/data) and .env are kept.
set -eu
for s in idx-agent-backend idx-agent-dashboard; do
  sudo systemctl disable --now "$s" 2>/dev/null || true
  sudo rm -f "/etc/systemd/system/$s.service"
  echo "removed $s"
done
sudo systemctl daemon-reload
