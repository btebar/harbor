"""
Harbor verifier for the ghealth Q&A task.

Reads the agent's /app/answer.txt, compares it to the ground truth in answer_key.json
(baked from the same seed the mock API served this trial), and writes the reward to
/logs/verifier/reward.txt per Harbor's verifier contract. Single question per trial:
the active question id comes from the QUESTION_ID env var, so one template yields many
trials across the QUESTION_ID x SEED sweep.
"""

import json
import os
import re
from pathlib import Path

ANSWER = Path(os.environ.get("ANSWER_PATH", "/app/answer.txt"))
KEY = Path(os.environ.get("ANSWER_KEY", "/tests/answer_key.json"))
QUESTIONS = Path(os.environ.get("QUESTIONS", "/tests/questions.json"))
QID = os.environ.get("QUESTION_ID")
REWARD_OUT = Path(os.environ.get("REWARD_PATH", "/logs/verifier/reward.txt"))
DETAIL_OUT = Path(os.environ.get("DETAIL_PATH", "/logs/verifier/ghealth_detail.json"))


def _first_number(text: str):
    m = re.search(r"-?\d+(?:\.\d+)?", text)
    return float(m.group()) if m else None


def main():
    questions = {q["id"]: q for q in json.loads(QUESTIONS.read_text())["questions"]}
    q = questions[QID]
    key = json.loads(KEY.read_text())
    expected = key[q["answer_key_field"]]

    detail = {"question_id": QID, "category": q["category"], "expected": expected}

    if not ANSWER.exists():
        detail["error"] = "no answer file produced"
        reward = 0.0
    else:
        raw = ANSWER.read_text().strip()
        got = _first_number(raw)
        detail["raw_answer"] = raw
        detail["parsed_answer"] = got
        if got is None:
            detail["error"] = "no number parsed from answer"
            reward = 0.0
        elif q["match"] == "exact":
            reward = 1.0 if got == float(expected) else 0.0
        else:  # tolerance
            reward = 1.0 if abs(got - float(expected)) <= q["tolerance"] else 0.0

    detail["reward"] = reward

    REWARD_OUT.parent.mkdir(parents=True, exist_ok=True)
    REWARD_OUT.write_text(str(reward))
    DETAIL_OUT.write_text(json.dumps(detail, indent=2))
    print(json.dumps(detail, indent=2))


if __name__ == "__main__":
    main()
