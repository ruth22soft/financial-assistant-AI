#!/usr/bin/env bash
# Keep the Telegram bot running in the background (Linux), so the evening check and the Sunday
# summary arrive whether or not you have a terminal open. It restarts itself if it crashes and
# starts again when the computer starts.
#
#   scripts/install-bot-service.sh            install and start
#   scripts/install-bot-service.sh remove     stop and remove
#
# Day to day:
#   systemctl --user status money-assistant-bot     is it running?
#   journalctl --user -u money-assistant-bot -f     what is it doing?
#   systemctl --user stop money-assistant-bot       stop it (start: same with "start")
#
# To pause only the scheduled messages, send /off to the bot (and /on to resume).
# The computer still has to be on and online: a sleeping laptop sends nothing until it wakes,
# and then sends that evening's check late rather than skipping it.
set -euo pipefail
NAME=money-assistant-bot
UNIT="$HOME/.config/systemd/user/$NAME.service"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

if [[ "${1:-}" == "remove" ]]; then
  systemctl --user disable --now "$NAME" 2>/dev/null || true
  rm -f "$UNIT"
  systemctl --user daemon-reload
  echo "Removed. The bot no longer runs in the background."
  exit 0
fi

[[ -x "$ROOT/.venv/bin/python" ]] || { echo "Set up the project first: python -m venv .venv && .venv/bin/pip install -r requirements.txt"; exit 1; }
grep -q '^TELEGRAM_BOT_TOKEN=.' "$ROOT/.env" 2>/dev/null || { echo "Put TELEGRAM_BOT_TOKEN in .env first (see README)."; exit 1; }

mkdir -p "$(dirname "$UNIT")"
cat > "$UNIT" <<UNIT
[Unit]
Description=Money Assistant Telegram bot
After=network-online.target
Wants=network-online.target

[Service]
WorkingDirectory=$ROOT
ExecStart=$ROOT/.venv/bin/python -m money_agent telegram --quiet
Restart=always
RestartSec=15
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=default.target
UNIT

systemctl --user daemon-reload
systemctl --user enable --now "$NAME"
# Keep it running after you log out (may ask for your password; skipped if not allowed).
loginctl enable-linger "$USER" 2>/dev/null || echo "Note: the bot stops when you log out (enable-linger wasn't allowed)."
echo "Installed. The bot is running in the background:"
systemctl --user --no-pager status "$NAME" | head -5
