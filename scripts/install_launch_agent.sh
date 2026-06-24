#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LABEL="com.gary.newsbot"
PLIST="$HOME/Library/LaunchAgents/com.gary.newsbot.plist"
PYTHON_BIN="${PYTHON_BIN:-$PROJECT_DIR/.venv/bin/python}"
UID_VALUE="$(id -u)"
DOMAIN="gui/$UID_VALUE"
SERVICE="$DOMAIN/$LABEL"

if [[ ! -x "$PYTHON_BIN" ]]; then
  echo "Python executable not found at $PYTHON_BIN"
  echo "Create the virtual environment first: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"
  exit 1
fi

mkdir -p "$HOME/Library/LaunchAgents"

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PYTHON_BIN</string>
    <string>-u</string>
    <string>-m</string>
    <string>gary_news_bot</string>
    <string>serve</string>
  </array>
  <key>WorkingDirectory</key>
  <string>$PROJECT_DIR</string>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>ThrottleInterval</key>
  <integer>30</integer>
  <key>ProcessType</key>
  <string>Background</string>
  <key>StandardOutPath</key>
  <string>$PROJECT_DIR/newsbot.out.log</string>
  <key>StandardErrorPath</key>
  <string>$PROJECT_DIR/newsbot.err.log</string>
</dict>
</plist>
EOF

plutil -lint "$PLIST" >/dev/null

if launchctl print "$SERVICE" >/dev/null 2>&1; then
  launchctl bootout "$SERVICE" >/dev/null 2>&1 || launchctl bootout "$DOMAIN" "$PLIST" >/dev/null 2>&1 || true
  for _ in 1 2 3 4 5; do
    if ! launchctl print "$SERVICE" >/dev/null 2>&1; then
      break
    fi
    sleep 1
  done
fi

if ! launchctl bootstrap "$DOMAIN" "$PLIST"; then
  echo "Initial launchctl bootstrap failed; retrying after clearing any stale service state..." >&2
  launchctl bootout "$SERVICE" >/dev/null 2>&1 || launchctl bootout "$DOMAIN" "$PLIST" >/dev/null 2>&1 || true
  sleep 2
  launchctl bootstrap "$DOMAIN" "$PLIST"
fi

launchctl enable "$SERVICE"
launchctl kickstart -k "$SERVICE"
launchctl print "$SERVICE" >/dev/null

echo "Installed and started $LABEL"
echo "LaunchAgent: $PLIST"
