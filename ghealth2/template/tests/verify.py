"""
Harbor verifier for the ghealth Stage-2 interpretation task — LLM-as-judge.

Stage 1 graded a single number by exact/tolerance match. Here the agent writes a free-text
analysis to /app/answer.md, so the verifier grades it with an LLM judge:

  1. Look up the active question (QUESTION_ID) and its rubric in tests/questions.json.
  2. Load the computed ground-truth "reference facts" for that question from
     tests/answer_key.json (baked from the same seed the mock API served — HIDDEN from the
     agent, injected into /tests only at verify time).
  3. Ask the judge model(s) to mark EACH rubric criterion pass/fail, given the question, the
     agent's answer, the rubric, and the reference facts.
  4. reward = fraction of criteria passed (continuous 0-1), averaged across judges if a panel
     is configured. Written to /logs/verifier/reward.txt per Harbor's contract; a full
     per-criterion/per-judge breakdown goes to /logs/verifier/ghealth2_detail.json.

The judge is called through litellm, so JUDGE_MODEL can name any provider
(gemini/…, anthropic/…, openai/…). Set JUDGE_MODELS (comma-separated) for a multi-judge panel.

Fail-closed: any missing key, network error, or unparseable judge response yields reward 0.0
with the error recorded, so a broken judge never silently passes an answer.
"""

import json
import os
import re
from pathlib import Path

ANSWER = Path(os.environ.get("ANSWER_PATH", "/app/answer.md"))
KEY = Path(os.environ.get("ANSWER_KEY", "/tests/answer_key.json"))
QUESTIONS = Path(os.environ.get("QUESTIONS", "/tests/questions.json"))
QID = os.environ.get("QUESTION_ID")
REWARD_OUT = Path(os.environ.get("REWARD_PATH", "/logs/verifier/reward.txt"))
DETAIL_OUT = Path(os.environ.get("DETAIL_PATH", "/logs/verifier/ghealth2_detail.json"))


def _judge_models() -> list[str]:
    panel = os.environ.get("JUDGE_MODELS", "").strip()
    if panel:
        return [m.strip() for m in panel.split(",") if m.strip()]
    return [os.environ.get("JUDGE_MODEL", "gemini/gemini-3.1-flash-lite").strip()]


def _extract_json(text: str) -> dict:
    """Pull the first balanced {...} object out of a model response (handles code fences,
    prose wrappers, etc.)."""
    start = text.find("{")
    if start == -1:
        raise ValueError("no JSON object in judge response")
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return json.loads(text[start:i + 1])
    raise ValueError("unbalanced JSON in judge response")


def _build_prompt(question: dict, reference: dict, answer_text: str) -> str:
    lines = [
        "You are a strict grader for a wearable-data analysis question.",
        "",
        "QUESTION POSED TO THE ANALYST:",
        question["prompt"],
        "",
        "GROUND-TRUTH REFERENCE FACTS (computed from the same data; treat as authoritative):",
        json.dumps(reference, indent=2),
        "",
        "THE ANALYST'S ANSWER (grade THIS):",
        answer_text.strip() or "(empty answer)",
        "",
        "RUBRIC — decide pass/fail for EACH criterion independently:",
    ]
    for c in question["rubric"]:
        lines.append(f'- id "{c["id"]}": {c["criterion"]}')
    lines += [
        "",
        "Grade only against the reference facts and the analyst's answer. Be strict: if the",
        "answer is vague, contradicts the facts, or invents specifics, mark the relevant",
        "criteria fail. Reply with ONLY a JSON object of this exact shape (no prose, no code",
        "fences):",
        '{"criteria": {'
        + ", ".join(f'"{c["id"]}": {{"pass": true, "reason": "..."}}'
                    for c in question["rubric"])
        + "}}",
    ]
    return "\n".join(lines)


def _grade_one(model: str, prompt: str, rubric_ids: list[str]) -> dict:
    """Call one judge model; return {crit_id: bool}. Raises on transport/parse failure."""
    import litellm

    resp = litellm.completion(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
        num_retries=2,
    )
    content = resp["choices"][0]["message"]["content"]
    parsed = _extract_json(content)
    crits = parsed.get("criteria", {})
    # Fail-closed on any criterion the judge omitted.
    return {cid: bool(crits.get(cid, {}).get("pass", False)) for cid in rubric_ids}


def main():
    questions = {q["id"]: q for q in json.loads(QUESTIONS.read_text())["questions"]}
    q = questions[QID]
    rubric_ids = [c["id"] for c in q["rubric"]]
    reference = json.loads(KEY.read_text())[q["answer_key_field"]]

    detail = {"question_id": QID, "category": q["category"],
              "judges": _judge_models(), "rubric_ids": rubric_ids}

    if not ANSWER.exists() or not ANSWER.read_text().strip():
        detail["error"] = "no answer produced at /app/answer.md"
        _write(0.0, detail)
        return

    answer_text = ANSWER.read_text()
    detail["answer_chars"] = len(answer_text)
    prompt = _build_prompt(q, reference, answer_text)

    per_judge = {}
    errors = []
    for model in _judge_models():
        try:
            per_judge[model] = _grade_one(model, prompt, rubric_ids)
        except Exception as e:  # noqa: BLE001 — any judge failure must fail closed, not crash
            errors.append(f"{model}: {type(e).__name__}: {e}")

    if not per_judge:
        detail["error"] = "all judges failed"
        detail["judge_errors"] = errors
        _write(0.0, detail)
        return

    # Per-criterion pass RATE across the judge panel, then reward = mean over criteria.
    per_criterion = {
        cid: sum(v[cid] for v in per_judge.values()) / len(per_judge)
        for cid in rubric_ids
    }
    reward = sum(per_criterion.values()) / len(rubric_ids)

    detail["per_judge"] = per_judge
    detail["per_criterion_pass_rate"] = {k: round(v, 3) for k, v in per_criterion.items()}
    detail["passed_threshold"] = (
        sum(1 for v in per_criterion.values() if v >= 0.5) >= q["pass_threshold"]
    )
    if errors:
        detail["judge_errors"] = errors
    _write(round(reward, 4), detail)


def _write(reward: float, detail: dict) -> None:
    detail["reward"] = reward
    REWARD_OUT.parent.mkdir(parents=True, exist_ok=True)
    REWARD_OUT.write_text(str(reward))
    DETAIL_OUT.write_text(json.dumps(detail, indent=2))
    print(json.dumps(detail, indent=2))


if __name__ == "__main__":
    main()
