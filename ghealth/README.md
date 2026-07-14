# ghealth Q&A benchmark (Stage 1)

Single-turn benchmark measuring how reliably an agent pulls and computes answers from
wearable data. In this **mock-only** stage the agent queries a **deterministic mock
Health API** over HTTP; a real `ghealth` CLI can be swapped in later without touching
the task logic.

## How it works

- **Mock the data source.** Each trial's container runs `mock_health_api.py`, serving
  wearable data over `http://localhost:8080`. The agent answers by `curl`-ing it. This
  keeps ground truth stable and keeps real health data out of the project entirely (the
  open **G2 governance** item never blocks Stage 1).
- **Generator = ground truth.** `generate.py` emits both the health JSON and the answer
  key from one seed, so the verifier grades against computed truth — no LLM judge at
  this stage (judges arrive in Stage 2). The answer key is written into `tests/`, which
  Harbor injects into the container **only at verify time**, so the agent can never read
  it.
- **One template, many trials.** `build_dataset.py` expands the `QUESTION_ID × SEED`
  sweep (4 questions × 5 seeds = 20 tasks) into one valid Harbor task dir each. Fresh
  seeds mean the agent can't memorize answers.

## Layout

```
template/                 single source of truth for every task
  environment/            Docker build context (Harbor builds ONLY this dir)
    Dockerfile            python + curl; bakes health_data.json, runs the mock API
    mock_health_api.py    stdlib mock of the Health API v4
    entrypoint.sh         starts the mock API, then hands the container to Harbor
  tests/                  verifier — injected at /tests at verify time (agent can't see)
    test.sh               Harbor entrypoint -> writes reward to /logs/verifier/reward.txt
    verify.py             grades /app/answer.txt against the hidden answer key
  solution/solve.sh       oracle — proves the task is solvable + the verifier is correct
  task.toml.tmpl          Harbor manifest template (QUESTION_ID/SEED baked per task)
  instruction.md.tmpl     the single question the agent sees
generate.py               deterministic data + answer-key generator
questions.json            the Q&A items, each tied to an answer-key field + match rule
build_dataset.py          stamps template/ + generate.py -> dataset/ (20 tasks)
dataset/                  generated; gitignored
```

## Run it

```bash
# 1. Generate the 20 task directories.
python3 build_dataset.py

# 2. Prove the task is solvable and the verifier is correct (should score 20/20).
harbor run -p dataset --agent oracle

# 3. Baseline a real agent across the sweep.
harbor run -p dataset --agent gemini-cli --model google/gemini-3.1-flash-lite
```

`-p dataset` points Harbor at the directory of task subdirs: because `dataset/` is not
itself a task, Harbor enumerates the valid task dirs inside it. To run a single task
during development, point `-p` at one of them, e.g.
`harbor run -p dataset/avg_sleep-seed42 --agent oracle`.

> Use `-p` (a local path), **not** `-d`. The `-d/--dataset` flag resolves a
> registered/remote dataset by name and will report "Dataset dataset not found" for a
> local directory.

## Notes on Harbor conventions

- A valid Harbor task dir needs `task.toml`, `environment/`, `instruction.md`, and a
  test script (`tests/test.sh`). The Docker **build context is `environment/` only** —
  anything the image needs at build time must live there. `tests/` and `solution/` are
  copied into the container at runtime (solution only for the oracle agent).
- The verifier writes its score to `/logs/verifier/reward.txt` (a single float), not to
  a task-defined reward file.
- There is no native `matrix` field; the sweep is expanded into task dirs by
  `build_dataset.py`.

## Next (Stage 2)

Add interpretation tasks (trend/anomaly/correlation) whose explanations are scored by an
LLM-judge criterion, and run the judge-calibration mini-loop against hand labels. The
generator already injects the Friday-skip pattern and a sleep drift that Stage 2's
correlation questions can build on.
