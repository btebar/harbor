"""
Stamp out the Harbor dataset for the ghealth Stage-2 interpretation sweep.

Like Stage 1, the benchmark is a QUESTION_ID x SEED sweep and Harbor has no native matrix, so
we expand it into one valid Harbor task directory per (question, seed) under dataset/.
Everything is generated from template/ plus generate.py, so this script is the single source of
truth: edit the templates, re-run `python3 build_dataset.py`, done.

Per task we write:
  environment/                 build context (Dockerfile w/ litellm, mock API, entrypoint)
  environment/health_data.json deterministic data for this SEED (agent-facing, served by mock)
  tests/                       verifier, injected at verify time only
  tests/answer_key.json        computed reference FACTS for this SEED, HIDDEN from the agent
  tests/questions.json         question defs + rubrics
  solution/                    oracle (solve.sh + oracle_answer.py)
  instruction.md               the single interpretation question for this task
  task.toml                    Harbor manifest with QUESTION_ID/SEED/category + judge env baked in
"""

import json
import shutil
from pathlib import Path

import generate  # local module; deterministic data + reference-facts generator

ROOT = Path(__file__).parent
TEMPLATE = ROOT / "template"
DATASET = ROOT / "dataset"

SEEDS = [42, 43, 44, 45, 46]
DAYS = 30


def _copy_tree(src: Path, dst: Path) -> None:
    shutil.copytree(src, dst)


def build_task(question: dict, seed: int, questions_doc: dict) -> None:
    qid = question["id"]
    name = f"{qid}-seed{seed}"
    task_dir = DATASET / name
    if task_dir.exists():
        shutil.rmtree(task_dir)

    # Deterministic data + reference facts from the same seed.
    data = generate.generate(seed, DAYS)
    key = generate.answer_key(data)

    # environment/ (Docker build context) + the agent-facing data file.
    _copy_tree(TEMPLATE / "environment", task_dir / "environment")
    (task_dir / "environment" / "health_data.json").write_text(json.dumps(data, indent=2))

    # tests/ (verify-time only) + the hidden reference facts + question definitions.
    _copy_tree(TEMPLATE / "tests", task_dir / "tests")
    (task_dir / "tests" / "answer_key.json").write_text(json.dumps(key, indent=2))
    (task_dir / "tests" / "questions.json").write_text(json.dumps(questions_doc, indent=2))

    # solution/ (oracle-only).
    _copy_tree(TEMPLATE / "solution", task_dir / "solution")

    # Rendered per-task manifest + instruction.
    task_toml = (TEMPLATE / "task.toml.tmpl").read_text().format(
        name=name, qid=qid, seed=seed, category=question["category"]
    )
    (task_dir / "task.toml").write_text(task_toml)

    instruction = (TEMPLATE / "instruction.md.tmpl").read_text().format(
        prompt=question["prompt"]
    )
    (task_dir / "instruction.md").write_text(instruction)


def main() -> None:
    questions_doc = json.loads((ROOT / "questions.json").read_text())
    questions = questions_doc["questions"]

    if DATASET.exists():
        shutil.rmtree(DATASET)
    DATASET.mkdir(parents=True)

    count = 0
    for question in questions:
        for seed in SEEDS:
            build_task(question, seed, questions_doc)
            count += 1

    print(f"wrote {count} tasks ({len(questions)} questions x {len(SEEDS)} seeds) to {DATASET}")


if __name__ == "__main__":
    main()
