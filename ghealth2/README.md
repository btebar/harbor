# ghealth Q&A benchmark — Stage 2 (interpretation, LLM-judged)

Sibling to `claude_ghealth` (Stage 1). Where Stage 1 measured whether an agent can pull a
**single number** from wearable data and compute it, Stage 2 measures whether it can **reason
across metrics and days** — spot a lagged correlation, isolate a multi-day anomaly, connect a
behavioral pattern to an outcome — and **explain** the finding. Answers are free text, graded by
an **LLM-as-judge** against a per-criterion rubric plus computed ground-truth facts.

The data is still fully mocked and deterministic: a real `ghealth` CLI could be swapped in later
without touching the task logic.

## What's different from Stage 1

- **Correlated data, not independent noise.** `generate.py` bakes in structure the agent must
  *discover*: (1) a **sleep → next-day resting-HR coupling** (short nights raise the next day's
  resting HR), (2) a seeded **multi-day anomaly window** (illness/stress: sleep down, resting HR
  up, steps down, workouts skipped, all at once), plus the kept weekend lie-ins and a strong
  **Friday workout-skip** pattern.
- **Free-text answers.** The agent writes an analysis to `/app/answer.md` (not a number).
- **LLM-judge verifier.** `tests/verify.py` asks a judge model to mark each rubric criterion
  pass/fail, given the question, the agent's answer, the rubric, and the computed **reference
  facts** (hidden ground truth). **reward = fraction of criteria passed** (continuous 0–1).
- **Provider-agnostic + panel-capable judge.** The judge is called through `litellm`, so
  `JUDGE_MODEL` can name any provider. Set `JUDGE_MODELS` (comma-separated) for a multi-judge
  panel; per-criterion pass rates are averaged across judges.

Ground truth is still **computed** from the same seed that feeds the mock API (`answer_key()` in
`generate.py`), so the judge grades against real facts rather than guessing.

## The questions (× 5 seeds = 20 tasks)

| id | reasoning it requires |
|----|-----------------------|
| `sleep_hr_link` | lagged correlation: poor sleep → higher next-day resting HR |
| `anomaly_window` | cross-metric anomaly: find the illness/stress window across sleep+HR+activity |
| `adherence_pattern` | grouped pattern: worst weekday for workouts + its step co-pattern |
| `recommendation` | grounded recommendation: one data-justified change to lower resting HR |

Each has a 3-criterion rubric (see `questions.json`), one of them an **anti-hallucination**
criterion, so vague or fabricated answers are penalized.

## Layout

```
generate.py                deterministic data + computed reference-facts key (the coupling lives here)
questions.json             4 interpretation questions, each with a judge rubric
build_dataset.py           expands questions × seeds → dataset/ (20 Harbor task dirs)
template/                  single source of truth for every task
  environment/             Docker build context (Harbor builds ONLY this dir)
    Dockerfile             python + curl + `pip install litellm` (judge client, verify-time)
    mock_health_api.py     stdlib mock of Health API v4 (reused from Stage 1)
    entrypoint.sh          starts the mock API, then hands the container to Harbor
  tests/                   verifier — injected at /tests at verify time (agent can't see)
    test.sh                Harbor entrypoint -> writes reward to /logs/verifier/reward.txt
    verify.py              LLM-judge: grades /app/answer.md against rubric + hidden facts
  solution/                oracle — proves solvability + that the judge rewards a good answer
    solve.sh, oracle_answer.py
  task.toml.tmpl           Harbor manifest (QUESTION_ID/SEED/category + judge env baked per task)
  instruction.md.tmpl      the single interpretation question the agent sees
calibration/check_judge.py judge sanity harness (strong > weak > hallucinated) — run before trusting rewards
dataset/                   generated; gitignored
```

## Run it

```bash
# 1. Generate the 20 task directories.
python3 build_dataset.py

# 2. Calibrate the judge FIRST — confirm it ranks known-good > vague > wrong answers.
GEMINI_API_KEY=...  python3 calibration/check_judge.py

# 3. Oracle: prove the task is solvable and the judge rewards a correct, thorough answer.
#    (Judge keys are read from the host env and passed into the verifier via [verifier.env].)
GEMINI_API_KEY=...  harbor run -p dataset --agent oracle          # expect rewards ~1.0

# 4. Baseline agent models — the whole point is to SEPARATE reasoners (expect a spread).
GEMINI_API_KEY=...  harbor run -p dataset --agent gemini-cli --model google/gemini-3.1-flash-lite
GEMINI_API_KEY=...  harbor run -p dataset --agent gemini-cli --model google/gemini-3.1-flash
GEMINI_API_KEY=...  harbor run -p dataset --agent gemini-cli --model google/gemini-3.1-pro
```

`-p dataset` points Harbor at the directory of task subdirs. To run one task during development:
`harbor run -p dataset/sleep_hr_link-seed42 --agent oracle`.

> Use `-p` (a local path), **not** `-d` (which resolves a registered/remote dataset by name).

## Judge configuration

Set on the **host**; `[verifier.env]` templates them into the verifier at verify time.

| env var | purpose | default |
|---------|---------|---------|
| `JUDGE_MODEL` | single judge model (litellm id) | `gemini/gemini-3.1-flash-lite` |
| `JUDGE_MODELS` | comma-separated panel; overrides `JUDGE_MODEL` | *(unset)* |
| `GEMINI_API_KEY` / `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` | provider key the judge model needs | *(unset)* |

Cheaper/stronger judges: `gemini/gemini-3.1-flash-lite` (cheap) · `gemini/gemini-3.1-pro-preview`
(hardest grading) · panel e.g. `JUDGE_MODELS=gemini/gemini-3.1-flash-lite,anthropic/claude-sonnet-5`.
When comparing **agent** models, hold the judge fixed so a reward delta reflects the agent, not
the grader.

## Notes on Harbor conventions

- A valid Harbor task dir needs `task.toml`, `environment/`, `instruction.md`, and a test script
  (`tests/test.sh`). The Docker **build context is `environment/` only**. `tests/` and `solution/`
  are injected at runtime (solution only for the oracle agent), so the hidden `answer_key.json`
  never reaches the agent.
- The verifier runs **inside the task container**; `allow_internet = true` (set in `task.toml`)
  lets the judge call out over the network at verify time.
- The verifier writes its score to `/logs/verifier/reward.txt` (a single float) and a full
  per-criterion/per-judge breakdown to `/logs/verifier/ghealth2_detail.json`.
- No native `matrix` field; the sweep is expanded into task dirs by `build_dataset.py`.

## Reliability notes

- **Judge variance** is minimized by temperature 0, explicit binary per-criterion output, and
  supplying the ground-truth reference facts. If a question still grades noisily, tighten its
  rubric wording or use a `JUDGE_MODELS` panel and average.
- **Oracle vs generator** duplicate the derivations (the oracle re-derives from the served data
  because it can't read the hidden key) — keep the two in sync when you change a pattern.
