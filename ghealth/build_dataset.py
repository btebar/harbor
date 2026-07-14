"""
Stamp out the Harbor dataset for the ghealth Q&A sweep.

The full benchmark is a QUESTION_ID x SEED sweep. Harbor has no native matrix, so we
expand the sweep into one valid Harbor task directory per (question, seed) under
dataset/. Run the whole thing with:

    harbor run -d dataset --agent gemini-cli --model google/gemini-3.1-flash-lite

Everything is generated from template/ plus generate.py, so this script is the single
source of truth: edit the templates, re-run `python3 build_dataset.py`, done.

Per task we write:
  environment/                 build context (Dockerfile, mock API, entrypoint)
  environment/health_data.json deterministic data for this SEED (agent-facing, served
                               by the mock API)
  tests/                       verifier, injected at verify time only
  tests/answer_key.json        ground truth for this SEED, HIDDEN from the agent
  tests/questions.json         question definitions + match rules
  solution/solve.sh            oracle
  instruction.md               the single question for this task
  task.toml                    Harbor manifest with QUESTION_ID/SEED baked in
"""

import json
import shutil
from pathlib import Path

import generate  # local module; deterministic data + answer-key generator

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

    # Deterministic data + ground truth from the same seed.
    data = generate.generate(seed, DAYS)
    key = generate.answer_key(data)

    # environment/ (Docker build context) + the agent-facing data file.
    _copy_tree(TEMPLATE / "environment", task_dir / "environment")
    (task_dir / "environment" / "health_data.json").write_text(
        json.dumps(data, indent=2)
    )

    # tests/ (verify-time only) + the hidden answer key + question definitions.
    _copy_tree(TEMPLATE / "tests", task_dir / "tests")
    (task_dir / "tests" / "answer_key.json").write_text(json.dumps(key, indent=2))
    (task_dir / "tests" / "questions.json").write_text(
        json.dumps(questions_doc, indent=2)
    )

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

    print(
        f"wrote {count} tasks "
        f"({len(questions)} questions x {len(SEEDS)} seeds) to {DATASET}"
    )


if __name__ == "__main__":
    main()
