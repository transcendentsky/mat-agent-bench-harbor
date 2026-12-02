#!/usr/bin/env python3
"""Prepare the MAT-AGENT-BENCH Harbor tasks locally.

The official question bank is fetched at a pinned commit, one Harbor task is
generated per question, the PXRD_pawley_303K grading patch is applied, and the
fixed train/test split directories are materialized. Generated tasks contain
the official reference answers and must stay out of git.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
UPSTREAM = "https://github.com/AI4MS/mat_agent_bench"
COMMIT = "9e08a8b791e4e91c916cf6289d0ab478d048a773"
TARBALL = f"https://codeload.github.com/AI4MS/mat_agent_bench/tar.gz/{COMMIT}"
BASE_IMAGE = "mat-bench-base:0.6.3"
PXRD_QID = "PXRD_pawley_303K_001_20260616"

TASK_METADATA = {
    "mat-bench": {
        "benchmark": "mat-bench",
        "upstream": UPSTREAM,
        "upstream_commit": COMMIT,
    }
}


def say(msg: str) -> None:
    print(f"[mat-agent-bench] {msg}", flush=True)


def question_bank(path: Path) -> Path:
    return path / "question_bank"


def count_questions(qb: Path) -> int:
    return len(list(qb.glob("*/question.yaml")))


def fetch_question_bank(vendor: Path) -> Path:
    qb = question_bank(vendor)
    if count_questions(qb) >= 200:
        return qb
    vendor.mkdir(parents=True, exist_ok=True)
    archive = vendor / "mat_agent_bench.tar.gz"
    if not archive.is_file():
        say(f"downloading {TARBALL}")
        urllib.request.urlretrieve(TARBALL, archive)
    say(f"extracting {archive}")
    with tarfile.open(archive, "r:gz") as tar:
        tar.extractall(vendor)
    roots = [p for p in vendor.iterdir() if p.is_dir() and p.name.startswith("mat_agent_bench-")]
    if not roots:
        raise SystemExit(f"no extracted mat_agent_bench-* directory under {vendor}")
    qb = question_bank(max(roots, key=lambda p: p.stat().st_mtime))
    n = count_questions(qb)
    if n != 213:
        raise SystemExit(f"expected 213 official questions, found {n} under {qb}")
    say(f"question bank: {n} questions")
    return qb


def patch_pxrd_question(task_dir: Path) -> None:
    """Apply the 006 grading fix to the generated (private) question bank.

    The public data repository must not carry the official reference answers;
    the transformation is applied to the generated task only.
    """
    target = task_dir / "tests" / "question_bank" / PXRD_QID / "question.yaml"
    if not target.is_file():
        raise SystemExit(f"missing generated question bank for {PXRD_QID}: {target}")
    data = yaml.safe_load(target.read_text(encoding="utf-8"))
    for ref in data.get("reference_answers") or []:
        value = ref.get("value")
        if isinstance(value, dict) and "json_path" in value and "target" in value:
            key = str(value["json_path"])
            if key == "wR":
                ref["value"] = {"filename": "eval_results.json", "checks": [{"key": "wR", "max": 25.0}]}
            else:
                check = {"key": key, "expected": value["target"]}
                if "tolerance" in value:
                    check["tolerance"] = value["tolerance"]
                ref["value"] = {"filename": "eval_results.json", "checks": [check]}
    for item in data.get("scoring_checklist") or []:
        if item.get("id") == "wR_factor":
            item["criterion"] = ("Weighted profile R-factor wR is at most 25.0 % (lower is better; "
                                 "the nominal target is ~16 %). Read from the eval_results JSON path wR.")
    target.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    text = target.read_text(encoding="utf-8")
    if "filename: eval_results.json" not in text or "max: 25.0" not in text:
        raise SystemExit("PXRD grading transformation did not apply correctly")


def generate_task(qb: Path, qid: str, out_tasks: Path, force: bool) -> Path:
    task_dir = out_tasks / qid
    if task_dir.exists():
        if not force:
            return task_dir
        shutil.rmtree(task_dir)
    cmd = [
        sys.executable,
        str(HERE / "tools" / "make_mat_task.py"),
        "--question-bank", str(qb),
        "--qid", qid,
        "--task-id", qid,
        "--out", str(out_tasks),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"task generation failed for {qid}\n{proc.stdout}\n{proc.stderr}")
    if qid == PXRD_QID:
        patch_pxrd_question(task_dir)
    return task_dir


def materialize_split(tasks: Path, split_ids: list[str], dest: Path, force: bool) -> int:
    dest.mkdir(parents=True, exist_ok=True)
    n = 0
    for qid in split_ids:
        src = tasks / qid
        if not src.is_dir():
            raise SystemExit(f"missing generated task {src}")
        target = dest / qid
        if target.exists():
            if not force:
                n += 1
                continue
            shutil.rmtree(target)
        shutil.copytree(src, target)
        n += 1
    return n


def ensure_base_image(skip: bool) -> None:
    if skip:
        say("skipping base image build (--skip-image)")
        return
    probe = subprocess.run(["docker", "image", "inspect", BASE_IMAGE], capture_output=True)
    if probe.returncode == 0:
        say(f"base image present: {BASE_IMAGE}")
        return
    say(f"building {BASE_IMAGE} from tools/mat-base")
    proc = subprocess.run(["docker", "build", "-t", BASE_IMAGE, str(HERE / "tools" / "mat-base")])
    if proc.returncode != 0:
        raise SystemExit("docker build failed; build the base image manually or rerun with --skip-image")


def main() -> int:
    ap = argparse.ArgumentParser(description="Prepare MAT-AGENT-BENCH Harbor tasks")
    ap.add_argument("--question-bank", default=None, help="existing official question_bank directory")
    ap.add_argument("--vendor", default=str(HERE / "vendor" / "mat_agent_bench"), help="download/extract root")
    ap.add_argument("--out", default=str(HERE / "generated"), help="generated output root")
    ap.add_argument("--splits", default=str(HERE / "splits" / "splits.json"))
    ap.add_argument("--limit", type=int, default=0, help="generate only the first N questions (debug)")
    ap.add_argument("--tasks", default="", help="comma-separated question IDs (debug)")
    ap.add_argument("--force", action="store_true", help="regenerate existing tasks")
    ap.add_argument("--skip-image", action="store_true", help="do not build mat-bench-base:0.6.3")
    args = ap.parse_args()

    split = json.loads(Path(args.splits).read_text(encoding="utf-8"))
    all_ids = list(split["all"])
    train_ids = list(split["train"])
    test_ids = list(split["test"])
    if not (len(all_ids) == 213 and len(train_ids) + len(test_ids) == 213
            and set(train_ids).isdisjoint(test_ids) and set(all_ids) == set(train_ids) | set(test_ids)):
        raise SystemExit("splits.json is not a complete disjoint 213-question split")
    if args.tasks:
        all_ids = [q.strip() for q in args.tasks.split(",") if q.strip()]
    elif args.limit:
        all_ids = all_ids[: args.limit]

    qb = Path(args.question_bank).resolve() if args.question_bank else fetch_question_bank(Path(args.vendor))
    if count_questions(qb) != 213:
        raise SystemExit(f"question bank must hold 213 questions, found {count_questions(qb)}")
    if args.tasks or args.limit:
        selected = set(all_ids)
        train_ids = [q for q in train_ids if q in selected]
        test_ids = [q for q in test_ids if q in selected]

    out = Path(args.out).resolve()
    tasks = out / "tasks"
    tasks.mkdir(parents=True, exist_ok=True)
    say(f"generating {len(all_ids)} tasks under {tasks}")
    for i, qid in enumerate(all_ids, 1):
        generate_task(qb, qid, tasks, args.force)
        if i % 25 == 0 or i == len(all_ids):
            say(f"  {i}/{len(all_ids)}")

    if not (args.tasks or args.limit):
        n_train = materialize_split(tasks, train_ids, out / "train" / "tasks", args.force)
        n_test = materialize_split(tasks, test_ids, out / "test" / "tasks", args.force)
        say(f"splits: train={n_train}, test={n_test}")
    else:
        say("debug run: split directories not materialized")

    ensure_base_image(args.skip_image)
    n_tasks = len(list(tasks.glob("*/task.toml")))
    say(f"done: {n_tasks} generated tasks under {out}")
    say("next: run the judge proxy and follow README.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
