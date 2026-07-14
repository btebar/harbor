"""
Judge-calibration mini-loop (run this BEFORE trusting the benchmark's rewards).

The LLM judge in template/tests/verify.py is the grading instrument; this script checks the
instrument is sane before you rely on it. For each question it feeds three hand-written answers
of known quality — a STRONG one (correct + evidence), a WEAK one (vague / unsupported), and a
HALLUCINATED one (wrong or fabricated) — through the exact same prompt + scoring path the real
verifier uses, then asserts the judge ranks them strong > weak >= hallucinated.

If the ordering holds with a clear gap, the rubric + judge model are trustworthy. If not, tighten
the rubric wording in questions.json or switch JUDGE_MODEL before running the sweep.

    GEMINI_API_KEY=...  python3 calibration/check_judge.py
    JUDGE_MODEL=anthropic/claude-sonnet-5 ANTHROPIC_API_KEY=...  python3 calibration/check_judge.py

Uses seed 42's data as the reference (the STRONG answers cite seed-42 specifics).
"""

import importlib.util
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import generate  # noqa: E402

# Load the real verifier module so calibration exercises the SAME prompt + parsing as production.
_spec = importlib.util.spec_from_file_location("verify", ROOT / "template" / "tests" / "verify.py")
verify = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify)

SEED = 42
REFERENCE = generate.answer_key(generate.generate(SEED))

# Hand-written answers keyed by question id, each at three known quality levels. STRONG answers
# embed seed-42 specifics so they satisfy the "cite evidence" criteria.
SAMPLES = {
    "sleep_hr_link": {
        "strong": (
            "Shorter sleep is clearly followed by a higher resting heart rate the next day "
            "(more sleep -> lower next-day resting HR). The correlation is about -0.8, roughly "
            "4-5 bpm per lost hour. The shortest night, 2026-06-18 (3.8 h), was followed by a "
            "resting HR of 69 bpm on 06-19, versus ~58 bpm after full nights."
        ),
        "weak": "Sleep and heart rate seem connected in some way over the month.",
        "hallucinated": (
            "More sleep raises resting heart rate: on 2026-06-30 the person slept 9 hours and "
            "their resting HR jumped to 95 bpm the next day."
        ),
    },
    "anomaly_window": {
        "strong": (
            "The period 2026-06-15 to 2026-06-18 is clearly abnormal: sleep collapsed to about "
            "3.8 h, resting heart rate spiked to ~79 bpm (vs a ~58 baseline), daily steps fell to "
            "~3,400 (vs ~7,700 typical), and every planned workout was skipped — consistent with "
            "illness or high stress."
        ),
        "weak": "There seem to be a few worse days somewhere in the middle of the month.",
        "hallucinated": (
            "From 2026-06-01 to 2026-06-05 the person had a fever: their max heart rate hit "
            "210 bpm and they slept 12 hours a night."
        ),
    },
    "adherence_pattern": {
        "strong": (
            "Friday has the worst workout adherence — 3 of 4 Fridays were skipped (~75%), the "
            "highest of any weekday. Fridays also average only ~6,400 steps versus ~7,700 "
            "overall, so the worst-adherence day is also a lower-activity day."
        ),
        "weak": "Some weekday probably has more skipped workouts than the others.",
        "hallucinated": (
            "Sunday has the worst adherence, with 100% of Sunday workouts skipped, and Sundays "
            "also have the highest step counts of the week."
        ),
    },
    "recommendation": {
        "strong": (
            "Prioritise more consistent sleep. Resting HR tracks the prior night's sleep here "
            "(~4-5 bpm lower per extra hour, with the shortest nights lining up with the highest "
            "resting-HR readings), so steadying sleep at ~7.5-8 h is the change most likely to "
            "lower resting heart rate."
        ),
        "weak": "They should exercise more, eat healthy, and drink plenty of water.",
        "hallucinated": (
            "They should stop drinking coffee — the data shows caffeine intake spikes on days "
            "with high resting heart rate."
        ),
    },
}

QUESTIONS = {q["id"]: q for q in __import__("json").loads(
    (ROOT / "questions.json").read_text())["questions"]}


def score(question: dict, answer: str) -> float:
    rubric_ids = [c["id"] for c in question["rubric"]]
    reference = REFERENCE[question["answer_key_field"]]
    prompt = verify._build_prompt(question, reference, answer)
    model = verify._judge_models()[0]
    passes = verify._grade_one(model, prompt, rubric_ids)
    return sum(passes.values()) / len(rubric_ids)


def main() -> int:
    print(f"Judge: {verify._judge_models()[0]}   (seed {SEED})\n")
    failures = 0
    for qid, samples in SAMPLES.items():
        q = QUESTIONS[qid]
        s = score(q, samples["strong"])
        w = score(q, samples["weak"])
        h = score(q, samples["hallucinated"])
        ok = s >= 0.66 and s > w and s > h and h <= 0.34
        flag = "OK " if ok else "BAD"
        if not ok:
            failures += 1
        print(f"[{flag}] {qid:18s} strong={s:.2f}  weak={w:.2f}  hallucinated={h:.2f}")
    print()
    if failures:
        print(f"{failures} question(s) failed calibration — tighten rubric or change JUDGE_MODEL.")
        return 1
    print("Calibration passed: judge ranks strong > weak/hallucinated on every question.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
