#!/usr/bin/env bash
# Oracle solution: writes a reference-quality analysis for the active QUESTION_ID by pulling
# the mock API and re-deriving the baked-in patterns (it cannot read the hidden answer key).
# Harbor runs this via `--agent oracle` with /solution injected, to prove the task is solvable
# and that the judge rewards a correct, thorough answer.
set -euo pipefail
export ANSWER_PATH="${ANSWER_PATH:-/app/answer.md}"
python3 /solution/oracle_answer.py
cat "$ANSWER_PATH"
