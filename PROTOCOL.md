# MAT-AGENT-BENCH evaluation protocol

This file defines the fixed split and the experimental settings for the
`mat-agent-bench`, `mat-agent-bench-train`, and `mat-agent-bench-test` Benchmark
packages. It follows the split/job conventions of the
`penguin-harness-benchmark` repository.

## Fixed community split

MAT-AGENT-BENCH does not ship an official Train/Test split. This repository
fixes a deterministic **community split** over the official 213 questions:

- algorithm: within each `task_type`, sort question ids and shuffle with
  `random.Random(42)`, then alternate Train/Test;
- result: **107 Train / 106 Test**, disjoint and exhaustive
  (`splits/splits.json` holds the exact ids and counts);
- complete package: all **213** questions (`mat-agent-bench`);
- Train package: 107 (`mat-agent-bench-train`); Test package: 106
  (`mat-agent-bench-test`).

The split is not an official MAT-AGENT-BENCH split. Report it explicitly in any
result that uses it. The complete package is for final whole-benchmark
evaluation; use Train for optimization/iteration and keep Test held out.

## Trials and budgets

- One independent trial per question; one attempt in the default job.
- Caps: `run_timeout=10m`, `max_turns=50` per question; the Harbor agent timeout
  is 1,200 seconds and setup timeout 900 seconds.
- Concurrency: at most 4 trials on one machine (the shared Docker network is
  `10.233.0.0/16`); keep every slot busy.
- Each question gets a fresh container/session. The verifier runs after the
  agent stops; the solver must not see `tests/` or the reference answers.
- Record the adapter commit, PenguinHarness version, model pair, thinking level,
  run_timeout/max_turns, judge endpoint/model/version, and any tool/network
  changes. These settings must be identical between Train and Test arms.

## Metrics and failures

- Score one question as `100 * verifier_result.rewards.reward`; the official MAT
  grader combines rule criteria and LLM binary judges.
- Report per question: `passed` (all criteria passed), criteria
  `passed_count/total_count`, and `mean_weighted_score`.
- Report split aggregates with a fixed denominator (107 Train, 106 Test, or 213
  complete). Never drop execution failures silently.
- A trial has no score if the reward is missing, the grader crashed or reported
  `grading_error`, or the agent never ran (`server_failed`, `config_failed`, or
  requests=0). Record it separately; do not record it as 0. For a grader
  failure, preserve `score-stdout.txt` and the saved answer and regrade from
  that answer without rerunning the solver when possible, disclosing the retry.
- Retry the solver only for a trial whose agent never ran; use a new job name
  and state the repair. Never rerun a trial after the agent has run, including a
  low score.
- The LLM judge contributes noise; keep the judge proxy output and the exact
  judge model/version with the raw trial artifacts.

## Judge and data privacy

The judge proxy is required for a complete official score; run it on the host
with the DeepSeek key in a private key file (`--api-key-file`, mode 0600) and
expose it through the shared network (`10.233.0.1:18080`). The key must never be
committed, passed on a command line or written into a job file. Generated tasks
contain the official reference answers and are excluded from git; keep them, the
job directories and raw traces private.
