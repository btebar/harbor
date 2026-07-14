#!/bin/bash
# Harbor verifier entrypoint. Runs as `bash /tests/test.sh` after the agent finishes;
# Harbor injects this tests/ directory (including the hidden answer_key.json) into the
# container at /tests only now, so the agent never had a chance to read the answer key.
set -uo pipefail

mkdir -p /logs/verifier
python3 /tests/verify.py
