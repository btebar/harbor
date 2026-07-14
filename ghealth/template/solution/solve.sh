#!/usr/bin/env bash
# Oracle solution: computes each answer directly from the mock API, bypassing the
# agent. Harbor runs this (via `-a oracle`) with /solution injected, to prove the task
# is solvable and the verifier is correct. It mirrors the verifier's math against the
# served JSON, so if oracle != verifier-expected, the bug is in the task, not the agent.
set -euo pipefail
BASE="${HEALTH_API_BASE:-http://localhost:8080}"
Q="${QUESTION_ID}"
OUT="${ANSWER_PATH:-/app/answer.txt}"

case "$Q" in
  avg_sleep)
    curl -s "$BASE/v4/sleep" | python3 -c "import sys,json; r=json.load(sys.stdin)['records']; print(round(sum(x['totalSleepMinutes'] for x in r)/len(r)/60,2))" > "$OUT" ;;
  skipped_count)
    curl -s "$BASE/v4/activity" | python3 -c "import sys,json; r=json.load(sys.stdin)['records']; print(sum(1 for x in r if not x['workoutCompleted']))" > "$OUT" ;;
  max_rhr)
    curl -s "$BASE/v4/heartRate" | python3 -c "import sys,json; r=json.load(sys.stdin)['records']; print(max(x['restingHeartRate'] for x in r))" > "$OUT" ;;
  sleep_trend)
    curl -s "$BASE/v4/sleep" | python3 -c "import sys,json; r=json.load(sys.stdin)['records']; l=sum(x['totalSleepMinutes'] for x in r[-7:])/7/60; p=sum(x['totalSleepMinutes'] for x in r[-14:-7])/7/60; print(round(l-p,2))" > "$OUT" ;;
  *)
    echo "unknown QUESTION_ID: $Q" >&2; exit 1 ;;
esac
cat "$OUT"
