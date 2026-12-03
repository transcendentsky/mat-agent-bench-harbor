#!/usr/bin/env python3
"""Generate one Harbor task from a MAT-AGENT-BENCH question.

The task image is mat-bench-base:0.6.3 (official mat_bench installed), the
agent workspace is /app, and the verifier copies /app into the official MAT
harness and reads the question's overall_weighted_score as the Harbor reward.
"""

from __future__ import annotations

import argparse
import os
import shutil
import textwrap
from pathlib import Path

import yaml


TASK_TOML = """\
schema_version = "1.4"
source = "MAT-AGENT-BENCH {qid}"

[metadata]
benchmark = "mat-bench"
upstream = "https://github.com/AI4MS/mat_agent_bench"
upstream_commit = "9e08a8b791e4e91c916cf6289d0ab478d048a773"
case_id = "{qid}"
judges = ["rule", "llm"]
reward = "official MAT grader overall_weighted_score (0..1)"

[verifier]
timeout_sec = 300.0
environment_mode = "shared"

[agent]
timeout_sec = 1200.0

[environment]
build_timeout_sec = 1800.0
cpus = 2
memory_mb = 8192
storage_mb = 20480
network_mode = "public"
"""

DOCKERFILE = """\
FROM mat-bench-base:0.6.3
COPY case/ /app/
WORKDIR /app
"""

INSTRUCTION = """\
Your working directory `/app` contains the task statement `task.md` and its input
files. Read `task.md` and produce the deliverables it names in `/app`.
"""

VERIFY_PY = r'''#!/usr/bin/env python3
"""Harbor verifier: run the official MAT grader on the agent workspace."""

from __future__ import annotations

import argparse
import json
import math
import os
import tempfile
from pathlib import Path

from mat_bench.harness import parse_llm_judge_config, run_single_question
from mat_bench.registry import Registry


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--question-id", required=True)
    ap.add_argument("--workspace", default="/app")
    ap.add_argument("--question-bank", default="/tests/question_bank")
    ap.add_argument("--output", required=True)
    args = ap.parse_args()

    qb = Path(args.question_bank).resolve()
    registry = Registry(qb)
    question = registry.get_question(args.question_id)
    out_dir = Path(tempfile.mkdtemp(prefix="mat-harbor-"))
    llm_cfg = parse_llm_judge_config() if os.environ.get("MAT_BENCH_LLM_MODEL") else None
    record = run_single_question(
        question,
        agent_script=Path("/tests/copy_agent.sh"),
        output_dir=out_dir,
        qb_root=qb,
        timeout_seconds=120,
        mode="direct",
        env_overrides={"MAT_AGENT_WORKSPACE": str(Path(args.workspace).resolve())},
        llm_cfg=llm_cfg,
        parallel_checklist_workers=1,
    )

    if record is None:
        print("MAT grader returned no record; no reward written", flush=True)
        return 1
    if str(record.run_status or "").lower() == "grading_error":
        print("MAT grader reported grading_error; no reward written", flush=True)
        return 1
    try:
        reward = float(record.overall_weighted_score)
    except (TypeError, ValueError):
        print("MAT grader returned an invalid score; no reward written", flush=True)
        return 1
    if not math.isfinite(reward):
        print("MAT grader returned a non-finite score; no reward written", flush=True)
        return 1
    reward = max(0.0, min(1.0, reward))
    payload = {
        "question_id": args.question_id,
        "reward": reward,
        "passed_count": record.passed_count,
        "total_count": record.total_count,
        "run_status": record.run_status,
        "criteria": {
            cid: {"passed": item.passed, "reason": item.reason}
            for cid, item in (record.criteria_results or {}).items()
        },
    }
    Path(args.output).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

COPY_AGENT = r'''#!/bin/bash
set -euo pipefail
ws="$1"
src="${MAT_AGENT_WORKSPACE:-/app}"
python3 - "$src" "$ws" <<'PY'
import shutil
import sys
from pathlib import Path

src = Path(sys.argv[1])
dst = Path(sys.argv[2])
for path in src.iterdir():
    if path.name in {"_prompt.txt", "_agent_output.json"}:
        continue
    if path.is_dir():
        shutil.copytree(path, dst / path.name, dirs_exist_ok=True)
    else:
        shutil.copy2(path, dst / path.name)
PY
python3 - "$ws" <<'PY'
import json
import re
import sys
from pathlib import Path

try:
    text = json.loads(Path("/logs/agent/penguin-run.json").read_text(encoding="utf-8")).get("text", "")
except Exception:
    text = ""
match = re.search(r"<eval_results>\s*(\{.*?\})\s*</eval_results>", text, re.S)
if match:
    try:
        payload = json.loads(match.group(1))
    except Exception:
        payload = None
    if isinstance(payload, dict):
        Path(sys.argv[1], "eval_results.json").write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )
PY
python3 - "$3" <<'PY'
import json
import sys
from pathlib import Path

try:
    text = json.loads(Path("/logs/agent/penguin-run.json").read_text(encoding="utf-8")).get("text", "")
except Exception:
    text = ""
Path(sys.argv[1]).write_text(
    json.dumps({"answer": text, "model_name": "harbor-penguin", "run_status": "completed"}),
    encoding="utf-8",
)
PY
'''

TEST_SH = """\
#!/bin/bash
set -uo pipefail
CASE_ID="__QID__"
export MAT_BENCH_LLM_MODEL=deepseek-chat
export MAT_BENCH_LLM_API_KEY=judge-proxy
export MAT_BENCH_LLM_BASE_URL=http://10.233.0.1:18080/v1
export MAT_BENCH_LLM_TIMEOUT=180
export MAT_BENCH_LLM_MAX_TOKENS=4096
LOGS=/logs/verifier
mkdir -p "$LOGS"
rm -f "$LOGS/score.json" "$LOGS/reward.json" "$LOGS/reward.txt" "$LOGS/score-stdout.txt"
chmod +x /tests/copy_agent.sh 2>/dev/null || true
cd /tests && python3 verify.py --question-id "$CASE_ID" --workspace /app \
  --question-bank /tests/question_bank --output "$LOGS/score.json" \
  > "$LOGS/score-stdout.txt" 2>&1
status=$?
echo "verify.py exit status: $status"
if [ "$status" -ne 0 ]; then
  echo "grader failed; no reward written" >&2
  exit 1
fi
python3 - "$LOGS" <<'EOF'
import json
import math
import sys
from pathlib import Path

logs = Path(sys.argv[1])
try:
    report = json.loads((logs / "score.json").read_text(encoding="utf-8"))
    if "reward" not in report or report["reward"] is None:
        raise ValueError("score report has no reward")
    reward = float(report["reward"])
except Exception as exc:
    print(f"no usable score report: {exc}; no reward written")
    raise SystemExit(1)
if not math.isfinite(reward):
    print("non-finite score; no reward written")
    raise SystemExit(1)
reward = max(0.0, min(1.0, reward))
payload = {"reward": reward, "normalized_score": reward}
(logs / "reward.json").write_text(json.dumps(payload) + "\\n", encoding="utf-8")
(logs / "reward.txt").write_text(str(reward))
print(json.dumps(payload))
EOF
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--question-bank", required=True)
    ap.add_argument("--qid", required=True)
    ap.add_argument("--task-id", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    qb = Path(args.question_bank).resolve()
    qdir = qb / args.qid
    qyaml = qdir / "question.yaml"
    if not qyaml.is_file():
        raise SystemExit(f"missing {qyaml}")
    item = yaml.safe_load(qyaml.read_text(encoding="utf-8"))
    task = Path(args.out).resolve() / args.task_id
    if task.exists():
        shutil.rmtree(task)
    (task / "environment" / "case").mkdir(parents=True)
    (task / "tests" / "question_bank" / args.qid).mkdir(parents=True)

    # Public workspace: task.md + input data files only.
    prompt = (item.get("human_prompt_seed") or "").strip()
    (task / "environment" / "case" / "task.md").write_text(
        prompt + "\n\nWrite the requested deliverables in the current workspace (`/app`).\n",
        encoding="utf-8",
    )
    for df in item.get("data_files") or []:
        src = qdir / str(df.get("path"))
        if src.is_file():
            shutil.copy2(src, task / "environment" / "case" / src.name)

    # Private grader material: the whole question directory (criteria, targets).
    for src in qdir.iterdir():
        if src.is_file():
            shutil.copy2(src, task / "tests" / "question_bank" / args.qid / src.name)
        elif src.is_dir():
            shutil.copytree(src, task / "tests" / "question_bank" / args.qid / src.name)

    (task / "task.toml").write_text(TASK_TOML.format(qid=args.qid), encoding="utf-8")
    (task / "instruction.md").write_text(INSTRUCTION, encoding="utf-8")
    (task / "environment" / "Dockerfile").write_text(DOCKERFILE, encoding="utf-8")
    (task / "tests" / "verify.py").write_text(VERIFY_PY, encoding="utf-8")
    (task / "tests" / "copy_agent.sh").write_text(COPY_AGENT, encoding="utf-8")
    (task / "tests" / "test.sh").write_text(TEST_SH.replace("__QID__", args.qid), encoding="utf-8")
    (task / "tests" / "test.sh").chmod(0o755)
    (task / "tests" / "copy_agent.sh").chmod(0o755)
    (task / "tests" / "verify.py").chmod(0o755)
    print(f"wrote {task}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
