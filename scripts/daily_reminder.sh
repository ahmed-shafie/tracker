#!/usr/bin/env bash
# Print today's roadmap reminders. Mails them too when MAILTO is set and `mail` is available.
# Cron example: 0 8 * * * /path/to/tracker/scripts/daily_reminder.sh
set -euo pipefail

cd "$(dirname "$0")/.."

REMINDERS="$(python -m roadmap_tracker.cli remind --no-upcoming)"
SUMMARY="$(python -m roadmap_tracker.cli status)"
BODY="$(printf '%s\n\n%s\n' "$SUMMARY" "$REMINDERS")"

echo "=== $(date +%F) ==="
echo "$BODY"

if [[ -n "${MAILTO:-}" ]] && command -v mail >/dev/null 2>&1; then
    echo "$BODY" | mail -s "Roadmap reminders $(date +%F)" "$MAILTO"
fi
