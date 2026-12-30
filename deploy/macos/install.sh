#!/bin/sh
# Run IDX Agent as macOS login services (launchd): both start at login and restart if they crash.
#   backend   : uv run idx-agent serve        (API :8000, scheduler, Telegram bot), under `caffeinate -s`:
#               the Mac doesn't sleep while plugged in (display still sleeps; on battery it sleeps as usual)
#   dashboard : npm run build && npm start    (http://localhost:3000)
# Logs: backend/data/logs/. Remove with ./uninstall.sh. Nothing runs while the Mac sleeps (e.g. on battery).
set -eu
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
AGENTS="$HOME/Library/LaunchAgents"
LOGS="$REPO/backend/data/logs"
UV="$(command -v uv)"
NPM="$(command -v npm)"
PATH_VALUE="$(dirname "$UV"):$(dirname "$NPM"):/usr/bin:/bin:/usr/sbin:/sbin"
mkdir -p "$AGENTS" "$LOGS"

write() {  # label workdir command
  cmd="$(printf '%s' "$3" | sed 's/&/\&amp;/g')"  # XML-escape
  cat > "$AGENTS/$1.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$1</string>
  <key>WorkingDirectory</key><string>$2</string>
  <key>ProgramArguments</key><array><string>/bin/sh</string><string>-c</string><string>$cmd</string></array>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>$PATH_VALUE</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>StandardOutPath</key><string>$LOGS/$1.log</string>
  <key>StandardErrorPath</key><string>$LOGS/$1.log</string>
</dict></plist>
PLIST
  launchctl bootout "gui/$(id -u)/$1" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$AGENTS/$1.plist"
  echo "installed $1"
}

write local.idx-agent.backend "$REPO/backend" "exec /usr/bin/caffeinate -s '$UV' run idx-agent serve"
write local.idx-agent.dashboard "$REPO/dashboard" "'$NPM' run build && exec '$NPM' run start"
echo "Logs: $LOGS  ·  status: launchctl list | grep idx-agent"
