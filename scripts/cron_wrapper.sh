#!/usr/bin/env bash
# Generic routine wrapper for daily-newsletter: 21:00 (validate-and-prepare) and optional 23:00 (reminder) Europe/London runs.
# Non-destructive: NEVER scans or deletes previous days' files or daily-headlines-latest.txt.
#
# Suggested crontab (TZ=Europe/London) on an always-on host or cloud runner:
#   0 21 * * * /home/antigravity/daily-newsletter/scripts/cron_wrapper.sh validate-and-prepare >> /home/antigravity/daily-newsletter/state/cron.log 2>&1
#   0 23 * * * /home/antigravity/daily-newsletter/scripts/cron_wrapper.sh reminder >> /home/antigravity/daily-newsletter/state/cron.log 2>&1

set -euo pipefail

export TZ="Europe/London"
BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODE="${1:-validate-and-prepare}"
DATE_STR="${2:-$(date +%Y-%m-%d)}"
BRIEFING_MD="${BASE_DIR}/output/速报-${DATE_STR}.md"
POINTER_FILE="${BASE_DIR}/daily-headlines-latest.txt"

mkdir -p "${BASE_DIR}/output" "${BASE_DIR}/state"

echo "[$(date -Iseconds)] daily-newsletter mode=${MODE} date=${DATE_STR}"

case "${MODE}" in
  validate-and-prepare)
    if [[ ! -f "${BRIEFING_MD}" ]]; then
      echo "ERROR: Briefing draft missing: ${BRIEFING_MD}. Run the daily-newsletter AI routine first." >&2
      exit 1
    fi
    python3 "${BASE_DIR}/scripts/validate_briefing.py" "${BRIEFING_MD}" --date "${DATE_STR}"
    python3 "${BASE_DIR}/scripts/prepare_dispatch.py" "${BRIEFING_MD}" --date "${DATE_STR}"
    ;;

  reminder)
    REMINDER_KEY="headlines-reminder-${DATE_STR}"
    if [[ ! -s "${POINTER_FILE}" ]]; then
      MSG="⏰ 晚间提醒（${DATE_STR}）：未能读取今日「速报」播客链接（daily-headlines-latest.txt 缺失或为空），请检查 21:00 生成任务日志。"
    else
      AUDIO_REF="$(head -n 1 "${POINTER_FILE}")"
      MSG=$'⏰ 晚间提醒：别忘了收听今天的「速报」播客（'"${DATE_STR}"$'）！\n🎧 播客音频：'"${AUDIO_REF}"
    fi
    echo "[REMINDER] idempotency_key=${REMINDER_KEY}"
    printf '%s\n' "${MSG}"
    ;;

  *)
    echo "Usage: $0 {validate-and-prepare|reminder} [YYYY-MM-DD]" >&2
    exit 2
    ;;
esac
