#!/bin/bash
# Switch an existing moonraker-telegram-bot installation from the original repository (nlef) to the
# Creo2005 fork: bot code, Python dependencies and the Moonraker update source in moonraker.conf.
# Usage: ./scripts/switch_to_fork.sh [path/to/moonraker.conf]
set -eu

FORK_URL="https://github.com/Creo2005/moonraker-telegram-bot.git"
BOT_DIR=$(dirname "$(dirname "$(realpath "$0")")")
BOT_ENV="${HOME}/moonraker-telegram-bot-env"
MOONRAKER_CONF="${1:-${HOME}/printer_data/config/moonraker.conf}"

echo "###### Switching bot code in ${BOT_DIR} to ${FORK_URL}"
cd "${BOT_DIR}"
git remote set-url origin "${FORK_URL}"
git fetch origin
git checkout -q -B master origin/master
git reset -q --hard origin/master
git log --oneline -1

echo "###### Installing Python dependencies"
"${BOT_ENV}/bin/pip" install -q -r scripts/requirements.txt

echo "###### Updating Moonraker update source in ${MOONRAKER_CONF}"
if [ -f "${MOONRAKER_CONF}" ]; then
  cp "${MOONRAKER_CONF}" "${MOONRAKER_CONF}.bak-$(date +%Y%m%d-%H%M%S)"
  python3 - "${MOONRAKER_CONF}" "${FORK_URL}" <<'PYEOF'
import re
import sys

path, fork = sys.argv[1], sys.argv[2]
with open(path, newline="") as fh:
    text = fh.read()
nl = "\r\n" if "\r\n" in text else "\n"
lines = text.split(nl)
section = "[update_manager moonraker-telegram-bot]"
start = next((i for i, l in enumerate(lines) if l.strip().lower() == section), None)
if start is None:
    print(f"No {section} section found, add it as described in README to get updates from the fork.")
    sys.exit(0)
end = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
origin = next((i for i in range(start + 1, end) if re.match(r"\s*origin\s*[:=]", lines[i])), None)
if origin is None:
    lines.insert(start + 1, f"origin: {fork}")
    print("origin added")
elif fork in lines[origin]:
    print("origin already points to the fork")
else:
    print(f"origin: {lines[origin].split(':', 1)[1].strip()} -> {fork}")
    lines[origin] = f"origin: {fork}"
with open(path, "w", newline="") as fh:
    fh.write(nl.join(lines))
PYEOF
else
  echo "moonraker.conf not found, pass its path as the first argument if it is elsewhere."
fi

echo "###### Restarting Moonraker and the bot"
sudo systemctl restart moonraker
sudo systemctl restart 'moonraker-telegram-bot*'
echo "###### Done. In Fluidd/Mainsail the bot now updates from ${FORK_URL}"
