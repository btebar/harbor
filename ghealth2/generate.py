"""
Deterministic synthetic wearable-data generator — Stage 2 (interpretation benchmark).

Unlike Stage 1 (claude_ghealth), whose metrics were independent noise, this generator
bakes in *correlated structure* so questions can require reasoning ACROSS metrics and
days rather than a single lookup:

  1. Sleep -> next-day resting-HR coupling. A short night raises the NEXT day's resting
     heart rate (a lag-1 relationship the agent must discover, not read off one field).
  2. A seeded multi-day "anomaly window" (illness / high stress): sleep + efficiency drop,
     resting HR spikes, steps crater, workouts are skipped — all at once, for 3-4 days.
  3. The Stage-1 weekend lie-ins and Friday workout-skip pattern are kept, to drive a
     day-of-week adherence question.

Everything derives from `seed`, so the data AND the ground-truth "reference facts" the
LLM judge grades against are both computable here. No real user data ever touches this.
"""

import argparse
import json
import hashlib
from datetime import date, timedelta
from pathlib import Path

WEEKDAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday",
                 "Friday", "Saturday", "Sunday"]

# Coupling constant: extra resting-HR bpm per hour of sleep lost below TARGET the night
# before. Kept well above the RHR noise band (+/-1.5 bpm) so the relationship is real and
# detectable, but not cartoonish.
SLEEP_TARGET_MIN = 440.0
RHR_BPM_PER_LOST_HOUR = 3.5
RHR_BASE = 58.0


def _rng(seed: int, *tags: str) -> float:
    """Deterministic float in [0,1) from seed + string tags. No numpy dependency so the
    container stays a single thin image."""
    h = hashlib.sha256((str(seed) + "|" + "|".join(tags)).encode()).hexdigest()
    return int(h[:16], 16) / 0xFFFFFFFFFFFFFFFF


def _anomaly_window(seed: int, days: int) -> set[int]:
    """Pick a deterministic 3-4 day window in the interior of the range (never at the very
    edges, so it reads as a distinct episode with normal days on either side)."""
    start = 8 + int(_rng(seed, "anom_start") * 10)   # [8, 17]
    length = 3 + int(_rng(seed, "anom_len") * 2)     # 3 or 4
    start = min(start, days - length - 1)
    return set(range(start, start + length))


def generate(seed: int, days: int = 30, end: date | None = None) -> dict:
    """Return {'sleep': [...], 'heart_rate': [...], 'activity': [...]} in a shape
    approximating Google Health API v4 daily-summary records, oldest -> newest."""
    end = end or date(2026, 7, 1)
    start = end - timedelta(days=days - 1)
    window = _anomaly_window(seed, days)

    sleep, heart_rate, activity = [], [], []

    # --- Sleep first: resting-HR depends on the PREVIOUS night, so we need it up front. ---
    for i in range(days):
        d = start + timedelta(days=i)
        ds = d.isoformat()
        dow = d.weekday()

        weekend_bonus = 35 if dow >= 5 else 0          # weekend lie-ins
        base = 420 + weekend_bonus
        noise = (_rng(seed, "sleep", ds) - 0.5) * 80
        sleep_min = base + noise
        eff = 0.82 + (_rng(seed, "eff", ds) - 0.5) * 0.12
        if i in window:                                # illness/stress: shorter, poorer sleep
            # Deep, unambiguous deficit that overrides any weekend lie-in, so the episode is
            # reliably the lowest-sleep run in the series (see _anomaly_window_from_dates).
            sleep_min -= weekend_bonus + 120 + _rng(seed, "anom_sleep", ds) * 50
            eff -= 0.10
        sleep.append({
            "date": ds,
            "totalSleepMinutes": round(sleep_min),
            "efficiency": round(eff, 3),
        })

    # --- Resting HR: coupled to the prior night's sleep, plus a direct anomaly bump. ---
    for i in range(days):
        d = start + timedelta(days=i)
        ds = d.isoformat()
        prev_sleep = sleep[i - 1]["totalSleepMinutes"] if i > 0 else SLEEP_TARGET_MIN
        deficit_h = max(0.0, SLEEP_TARGET_MIN - prev_sleep) / 60.0
        rhr = RHR_BASE + RHR_BPM_PER_LOST_HOUR * deficit_h + (_rng(seed, "rhr", ds) - 0.5) * 3
        if i in window:
            rhr += 8 + _rng(seed, "anom_rhr", ds) * 4
        heart_rate.append({
            "date": ds,
            "restingHeartRate": round(rhr),
            "maxHeartRate": round(150 + _rng(seed, "mhr", ds) * 30),
        })

    # --- Activity: Friday skips + random skips + forced skips during the anomaly window. ---
    for i in range(days):
        d = start + timedelta(days=i)
        ds = d.isoformat()
        dow = d.weekday()
        skip_roll = _rng(seed, "skip", ds)
        # Fridays (dow==4) are strongly skip-prone, so Friday is robustly the worst-adherence
        # weekday despite only ~4-5 samples; plus rare random skips and forced anomaly skips.
        skipped = (dow == 4 and skip_roll < 0.95) or (skip_roll < 0.10) or (i in window)
        steps = round((3000 if skipped else 8000) + _rng(seed, "steps", ds) * 3000)
        activity.append({
            "date": ds,
            "steps": steps,
            "workoutCompleted": (not skipped),
            "activeMinutes": 0 if skipped else round(35 + _rng(seed, "am", ds) * 30),
        })

    return {"sleep": sleep, "heart_rate": heart_rate, "activity": activity}


# ---- Ground-truth "reference facts": computed from the SAME data the mock API serves. ----
# These are NOT single numeric answers; they are the factual anchors the LLM judge grades a
# free-text explanation against (direction of an effect, the anomaly's dates, the worst
# weekday, etc.). Hidden from the agent — written only into tests/answer_key.json.

def _pearson(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    vx = sum((x - mx) ** 2 for x in xs)
    vy = sum((y - my) ** 2 for y in ys)
    if vx == 0 or vy == 0:
        return 0.0
    return cov / (vx * vy) ** 0.5


def _slope(xs: list[float], ys: list[float]) -> float:
    """Least-squares slope of y on x."""
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    vx = sum((x - mx) ** 2 for x in xs)
    if vx == 0:
        return 0.0
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / vx


def answer_key(data: dict) -> dict:
    sleep = data["sleep"]
    hr = data["heart_rate"]
    act = data["activity"]

    # 1) sleep -> next-day resting HR. Pair each night's sleep (hours) with the FOLLOWING
    #    day's resting HR.
    prev_sleep_h = [sleep[i - 1]["totalSleepMinutes"] / 60 for i in range(1, len(sleep))]
    next_rhr = [hr[i]["restingHeartRate"] for i in range(1, len(hr))]
    r = _pearson(prev_sleep_h, next_rhr)
    slope = _slope(prev_sleep_h, next_rhr)   # bpm per hour of sleep (negative)
    worst_i = min(range(len(sleep) - 1), key=lambda i: sleep[i]["totalSleepMinutes"])
    sleep_hr_link = {
        "relationship": "shorter previous-night sleep is followed by HIGHER next-day resting heart rate",
        "pearson_prevsleep_vs_nextrhr": round(r, 2),
        "approx_bpm_per_lost_hour": round(-slope, 1),
        "example": {
            "low_sleep_date": sleep[worst_i]["date"],
            "low_sleep_hours": round(sleep[worst_i]["totalSleepMinutes"] / 60, 2),
            "next_day": hr[worst_i + 1]["date"],
            "next_day_resting_hr": hr[worst_i + 1]["restingHeartRate"],
        },
    }

    # 2) anomaly window: the contiguous block where multiple metrics degrade together.
    win_idx = sorted(_anomaly_window_from_dates(sleep))
    win = [sleep[i]["date"] for i in win_idx]
    anomaly_window = {
        "start_date": win[0],
        "end_date": win[-1],
        "days": len(win),
        "metrics_affected": ["sleep", "efficiency", "resting_hr", "steps", "workouts"],
        "min_sleep_hours": round(min(sleep[i]["totalSleepMinutes"] for i in win_idx) / 60, 2),
        "resting_hr_peak": max(hr[i]["restingHeartRate"] for i in win_idx),
        "workouts_all_skipped": all(not act[i]["workoutCompleted"] for i in win_idx),
    }

    # 3) worst weekday for workout adherence + the co-occurring step pattern.
    by_dow_total = [0] * 7
    by_dow_skip = [0] * 7
    by_dow_steps = [0] * 7
    for s, a in zip(sleep, act):
        dow = date.fromisoformat(s["date"]).weekday()
        by_dow_total[dow] += 1
        by_dow_steps[dow] += a["steps"]
        if not a["workoutCompleted"]:
            by_dow_skip[dow] += 1
    skip_rate = [by_dow_skip[d] / by_dow_total[d] if by_dow_total[d] else 0 for d in range(7)]
    worst = max(range(7), key=lambda d: skip_rate[d])
    overall_avg_steps = sum(a["steps"] for a in act) / len(act)
    worst_avg_steps = by_dow_steps[worst] / by_dow_total[worst]
    adherence = {
        "worst_weekday": WEEKDAY_NAMES[worst],
        "worst_weekday_skip_rate": round(skip_rate[worst], 2),
        "worst_weekday_skips": by_dow_skip[worst],
        "worst_weekday_count": by_dow_total[worst],
        "co_pattern": "the worst-adherence weekday also has below-average daily steps",
        "worst_weekday_avg_steps": round(worst_avg_steps),
        "overall_avg_steps": round(overall_avg_steps),
    }

    # 4) recommendation: the highest-leverage, data-grounded behavioural change. The judge
    #    checks the answer names a real lever (sleep consistency / adherence) AND cites the
    #    observed pattern, not generic advice.
    recommendation = {
        "primary_lever": "increase and stabilise nightly sleep",
        "evidence": "nights with less sleep are followed by higher resting heart rate",
        "expected_effect_bpm_per_added_hour": round(-slope, 1),
        "secondary_lever": f"improve {WEEKDAY_NAMES[worst]} workout adherence",
    }

    return {
        "sleep_hr_link": sleep_hr_link,
        "anomaly_window": anomaly_window,
        "adherence": adherence,
        "recommendation": recommendation,
    }


def _anomaly_window_from_dates(sleep: list[dict]) -> set[int]:
    """Recover the anomaly window indices from generated data alone (no seed needed): the
    interior run of days whose sleep is well below the series median. Keeps answer_key()
    a pure function of the served data, mirroring how a solver would find it."""
    mins = [s["totalSleepMinutes"] for s in sleep]
    srt = sorted(mins)
    median = srt[len(srt) // 2]
    thresh = median - 60  # anomaly nights are >=90 min short by construction
    low = [i for i, m in enumerate(mins) if m < thresh]
    # Collapse to the longest contiguous run (the injected episode).
    best, cur = [], []
    for i in low:
        if cur and i == cur[-1] + 1:
            cur.append(i)
        else:
            cur = [i]
        if len(cur) > len(best):
            best = cur[:]
    return set(best)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--days", type=int, default=30)
    p.add_argument("--outdir", type=Path, required=True)
    args = p.parse_args()

    data = generate(args.seed, args.days)
    key = answer_key(data)

    args.outdir.mkdir(parents=True, exist_ok=True)
    (args.outdir / "health_data.json").write_text(json.dumps(data, indent=2))
    (args.outdir / "answer_key.json").write_text(json.dumps(key, indent=2))
    print(f"wrote fixtures + reference facts for seed={args.seed} to {args.outdir}")


if __name__ == "__main__":
    main()
