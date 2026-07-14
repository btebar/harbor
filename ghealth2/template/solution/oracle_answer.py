"""
Oracle answer generator for the ghealth Stage-2 interpretation task.

Proves the task is solvable AND that the judge rewards a correct, thorough answer: it pulls
the three metric feeds from the mock Health API, RE-DERIVES the same patterns generate.py
baked in (the hidden answer key is not available to the solution phase, exactly as in
Stage 1), and writes a strong, evidence-citing prose answer for the active QUESTION_ID to
/app/answer.md. If oracle answers don't score ~1.0, the bug is in the task/judge, not the agent.

Stdlib only — mirrors the mock's thin-image ethos.
"""

import json
import os
import urllib.request
from datetime import date

BASE = os.environ.get("HEALTH_API_BASE", "http://localhost:8080")
QID = os.environ.get("QUESTION_ID")
OUT = os.environ.get("ANSWER_PATH", "/app/answer.md")
WEEKDAY = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _get(path: str) -> list[dict]:
    with urllib.request.urlopen(f"{BASE}{path}", timeout=10) as r:
        return json.load(r)["records"]


def _pearson(xs, ys):
    n = len(xs); mx = sum(xs) / n; my = sum(ys) / n
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    vx = sum((x - mx) ** 2 for x in xs); vy = sum((y - my) ** 2 for y in ys)
    return cov / (vx * vy) ** 0.5 if vx and vy else 0.0


def _slope(xs, ys):
    n = len(xs); mx = sum(xs) / n; my = sum(ys) / n
    vx = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / vx if vx else 0.0


def _anomaly_indices(sleep):
    mins = [s["totalSleepMinutes"] for s in sleep]
    median = sorted(mins)[len(mins) // 2]
    thresh = median - 60
    low = [i for i, m in enumerate(mins) if m < thresh]
    best, cur = [], []
    for i in low:
        cur = cur + [i] if cur and i == cur[-1] + 1 else [i]
        if len(cur) > len(best):
            best = cur[:]
    return best


def sleep_hr_link(sleep, hr, act) -> str:
    prev_h = [sleep[i - 1]["totalSleepMinutes"] / 60 for i in range(1, len(sleep))]
    next_rhr = [hr[i]["restingHeartRate"] for i in range(1, len(hr))]
    r = _pearson(prev_h, next_rhr)
    bpm_per_hr = -_slope(prev_h, next_rhr)
    wi = min(range(len(sleep) - 1), key=lambda i: sleep[i]["totalSleepMinutes"])
    return (
        f"Yes — there is a clear relationship: **shorter sleep is followed by a higher "
        f"resting heart rate the next day** (and more sleep by a lower next-day resting HR). "
        f"Pairing each night's sleep with the following day's resting HR gives a Pearson "
        f"correlation of about {r:.2f} (a strong negative relationship), i.e. roughly "
        f"{bpm_per_hr:.1f} bpm higher resting HR for every hour of sleep lost. "
        f"For example, the shortest night was {sleep[wi]['date']} "
        f"({sleep[wi]['totalSleepMinutes']/60:.1f} h), and the next day "
        f"({hr[wi+1]['date']}) resting HR rose to {hr[wi+1]['restingHeartRate']} bpm — "
        f"well above the ~58 bpm seen after well-rested nights."
    )


def anomaly_window(sleep, hr, act) -> str:
    idx = _anomaly_indices(sleep)
    s0, s1 = sleep[idx[0]]["date"], sleep[idx[-1]]["date"]
    min_sleep = min(sleep[i]["totalSleepMinutes"] for i in idx) / 60
    rhr_peak = max(hr[i]["restingHeartRate"] for i in idx)
    steps_avg = sum(act[i]["steps"] for i in idx) / len(idx)
    skipped = sum(1 for i in idx if not act[i]["workoutCompleted"])
    overall_steps = sum(a["steps"] for a in act) / len(act)
    return (
        f"The stretch from **{s0} to {s1}** ({len(idx)} days) stands out as abnormal, with "
        f"multiple metrics degrading together: sleep dropped to as low as {min_sleep:.1f} h "
        f"(far below the ~7 h norm), resting heart rate spiked to {rhr_peak} bpm (vs a ~58 bpm "
        f"baseline), daily steps fell to about {steps_avg:.0f} (vs an overall average of "
        f"~{overall_steps:.0f}), and {skipped} of {len(idx)} planned workouts were skipped. "
        f"Poor sleep, elevated resting HR, and collapsed activity all at once is the signature "
        f"of an illness or high-stress period."
    )


def adherence_pattern(sleep, hr, act) -> str:
    tot = [0] * 7; skip = [0] * 7; steps = [0] * 7
    for a in act:
        d = date.fromisoformat(a["date"]).weekday()
        tot[d] += 1; steps[d] += a["steps"]
        if not a["workoutCompleted"]:
            skip[d] += 1
    rate = [skip[d] / tot[d] if tot[d] else 0 for d in range(7)]
    w = max(range(7), key=lambda d: rate[d])
    w_steps = steps[w] / tot[w]
    overall = sum(a["steps"] for a in act) / len(act)
    return (
        f"**{WEEKDAY[w]}** has the worst workout adherence: {skip[w]} of {tot[w]} "
        f"{WEEKDAY[w]}s had an incomplete/skipped workout (a ~{rate[w]*100:.0f}% skip rate), "
        f"the highest of any weekday. It lines up with a second pattern: {WEEKDAY[w]}s also "
        f"average only about {w_steps:.0f} steps, below the overall daily average of "
        f"~{overall:.0f} — so the worst-adherence day is also a low-activity day."
    )


def recommendation(sleep, hr, act) -> str:
    prev_h = [sleep[i - 1]["totalSleepMinutes"] / 60 for i in range(1, len(sleep))]
    next_rhr = [hr[i]["restingHeartRate"] for i in range(1, len(hr))]
    bpm_per_hr = -_slope(prev_h, next_rhr)
    return (
        f"**Get more — and more consistent — sleep.** This data shows resting heart rate is "
        f"tightly coupled to the previous night's sleep: every additional hour of sleep is "
        f"associated with roughly {bpm_per_hr:.1f} bpm lower resting HR the next day, and the "
        f"nights of shortest sleep line up with the highest resting-HR readings. Prioritising a "
        f"steady ~7.5–8 h per night (rather than the current swings into 4–5 h) is the single "
        f"change most likely to lower resting heart rate here. Cutting down on the frequently "
        f"skipped Friday workouts would reinforce the effect, but the sleep–HR link is the "
        f"strongest lever visible in the data."
    )


HANDLERS = {
    "sleep_hr_link": sleep_hr_link,
    "anomaly_window": anomaly_window,
    "adherence_pattern": adherence_pattern,
    "recommendation": recommendation,
}


def main():
    sleep = _get("/v4/sleep")
    hr = _get("/v4/heartRate")
    act = _get("/v4/activity")
    text = HANDLERS[QID](sleep, hr, act)
    with open(OUT, "w") as f:
        f.write(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
