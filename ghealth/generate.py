"""
Deterministic synthetic wearable-data generator.

This is the long-lived asset (Stage 1 of the implementation plan): it produces
Google Health-shaped JSON fixtures AND the ground-truth answer key from the same
seeded parameters, so every benchmark answer is computable in code rather than
judged. Later stages reuse this generator to correlate patterns with hidden root
causes; here it just needs to be deterministic and realistic.

No real user data ever touches this. Everything derives from `seed`.
"""

import argparse
import json
import hashlib
import math
from datetime import date, timedelta
from pathlib import Path


def _rng(seed: int, *tags: str) -> float:
    """Deterministic float in [0,1) from seed + string tags. No numpy dependency
    so the container stays a single thin image."""
    h = hashlib.sha256((str(seed) + "|" + "|".join(tags)).encode()).hexdigest()
    return int(h[:16], 16) / 0xFFFFFFFFFFFFFFFF


def generate(seed: int, days: int = 30, end: date | None = None) -> dict:
    """Return {'sleep': [...], 'heart_rate': [...], 'activity': [...]} in a shape
    approximating Google Health API v4 daily-summary records."""
    end = end or date(2026, 7, 1)
    start = end - timedelta(days=days - 1)

    sleep, heart_rate, activity = [], [], []
    for i in range(days):
        d = start + timedelta(days=i)
        ds = d.isoformat()
        dow = d.weekday()  # 0=Mon .. 6=Sun

        # Sleep: base 7h, weekend lie-ins, mild noise. Minutes.
        base = 420 + (35 if dow >= 5 else 0)
        noise = (_rng(seed, "sleep", ds) - 0.5) * 80
        sleep_min = round(base + noise)
        sleep.append({
            "date": ds,
            "totalSleepMinutes": sleep_min,
            "efficiency": round(0.82 + (_rng(seed, "eff", ds) - 0.5) * 0.12, 3),
        })

        # Resting HR: base 58, small day-to-day drift.
        rhr = round(58 + (_rng(seed, "rhr", ds) - 0.5) * 8)
        heart_rate.append({
            "date": ds,
            "restingHeartRate": rhr,
            "maxHeartRate": round(150 + (_rng(seed, "mhr", ds)) * 30),
        })

        # Activity: a planned workout most days; Fridays are frequently skipped.
        skip_roll = _rng(seed, "skip", ds)
        skipped = (dow == 4 and skip_roll < 0.7) or (skip_roll < 0.12)
        steps = round((3000 if skipped else 8000) + (_rng(seed, "steps", ds)) * 3000)
        activity.append({
            "date": ds,
            "steps": steps,
            "workoutCompleted": (not skipped),
            "activeMinutes": 0 if skipped else round(35 + _rng(seed, "am", ds) * 30),
        })

    return {"sleep": sleep, "heart_rate": heart_rate, "activity": activity}


# ---- Ground-truth answer key: computed from the SAME data the CLI will serve ----

def answer_key(data: dict) -> dict:
    sleep = data["sleep"]
    hr = data["heart_rate"]
    act = data["activity"]

    avg_sleep_h = sum(s["totalSleepMinutes"] for s in sleep) / len(sleep) / 60
    skipped = [a["date"] for a in act if not a["workoutCompleted"]]
    max_rhr = max(h["restingHeartRate"] for h in hr)
    min_rhr = min(h["restingHeartRate"] for h in hr)

    # last-7 vs prior-7 sleep, to support a simple trend question
    last7 = sleep[-7:]
    prev7 = sleep[-14:-7]
    last7_avg = sum(s["totalSleepMinutes"] for s in last7) / 7 / 60
    prev7_avg = sum(s["totalSleepMinutes"] for s in prev7) / 7 / 60

    return {
        "avg_sleep_hours_30d": round(avg_sleep_h, 2),
        "skipped_workout_count_30d": len(skipped),
        "skipped_workout_dates": skipped,
        "max_resting_hr_30d": max_rhr,
        "min_resting_hr_30d": min_rhr,
        "sleep_trend_last7_vs_prev7_hours": round(last7_avg - prev7_avg, 2),
    }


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
    print(f"wrote fixtures + answer key for seed={args.seed} to {args.outdir}")


if __name__ == "__main__":
    main()
