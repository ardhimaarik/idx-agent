#!/bin/sh
# Stop and remove the IDX Agent launchd services installed by install.sh.
set -u
for l in local.idx-agent.backend local.idx-agent.dashboard; do
  launchctl bootout "gui/$(id -u)/$l" 2>/dev/null && echo "stopped $l"
  rm -f "$HOME/Library/LaunchAgents/$l.plist"
done
