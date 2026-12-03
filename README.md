# MAT-AGENT-BENCH Harbor tasks (213 questions, train/test split)

This repository prepares the full [MAT-AGENT-BENCH](https://github.com/AI4MS/mat_agent_bench)
question bank as Harbor tasks. It is the data repository for the
`mat-agent-bench`, `mat-agent-bench-train`, and `mat-agent-bench-test` Benchmark
packages in
[Prism-Shadow/penguin-harness-benchmark](https://github.com/Prism-Shadow/penguin-harness-benchmark).

- Upstream: `AI4MS/mat_agent_bench` at commit
  `9e08a8b791e4e91c916cf6289d0ab478d048a773`.
- 213 questions: 178 simulation, 15 material_characterization,
  10 search_and_interpretation, 10 end_to_end_research.
- Each task runs in `mat-bench-base:0.6.3` (the official `mat_bench` package with
  `[validators]`) and its verifier calls the official MAT grader on the agent
  workspace. The Harbor reward is the official `overall_weighted_score` (0..1).
- The fixed split is a **community split**, not an official MAT split:
  107 Train / 106 Test, stratified by task type (`splits/splits.json`, seed 42).
  The complete package uses all 213; the Train+Test packages are disjoint and
  exhaustive.

## Repository layout

```text
prepare.py                 download → generate 213 tasks → materialize splits
splits/splits.json         fixed community split: all / train / test, seed 42
tools/make_mat_task.py     one-task generator (official mat_bench 0.6.3)
tools/mat-base/            Dockerfile and source for mat-bench-base:0.6.3
tools/judge_proxy.py       local OpenAI-compatible DeepSeek judge proxy
job.yaml                   example Harbor job for the complete 213-question set
job-train.yaml             example Harbor job for the Train split
job-test.yaml              example Harbor job for the Test split
SOURCE.md                  upstream provenance and licence position
LICENSE                    Apache-2.0 for this repository's original code
requirements.txt           PyYAML only (the generator reads question.yaml)
```

Generated tasks (`generated/`) and the downloaded upstream checkout (`vendor/`)
contain the official reference answers and must stay out of git; `.gitignore`
covers them.

## Prepare locally

Requirements: Python 3.11+, Docker with Compose v2, `uv`, `tar`, and network
access to GitHub, Docker Hub and the Debian/PyPI mirrors.

```bash
python3 -m pip install -r requirements.txt
python3 prepare.py
```

`prepare.py`:

1. downloads `AI4MS/mat_agent_bench` at the pinned commit into `vendor/` (or uses
   `--question-bank <dir>` when you already have the official question bank);
2. generates one Harbor task per question under `generated/tasks/<question-id>/`;
3. applies the 006 grading fix by transforming the generated
   `PXRD_pawley_303K_001_20260616` question bank in place (`eval_results.json` /
   `checks` schema and the one-sided wR ≤ 25% criterion); the official
   reference answers never enter this repository;
4. copies the fixed split tasks to `generated/train/tasks/` and
   `generated/test/tasks/`;
5. builds `mat-bench-base:0.6.3` from `tools/mat-base` if it is missing
   (`--skip-image` skips the build, `--force` regenerates tasks).

Useful options: `--tasks <qid,...>` and `--limit N` for a debug generation
without materializing the split directories; `--question-bank` to avoid the
download; `--out` to choose another output root.

## Judge proxy (required for LLM-judged criteria)

The official MAT grader mixes deterministic checks with `llm_binary_judge`
criteria. The task's verifier calls an OpenAI-compatible endpoint at
`http://10.233.0.1:18080/v1` on the shared Docker network; the proxy holds the
DeepSeek key on the host, so the real key never enters a task container.

```bash
# once per host: the shared network used by the tasks
docker network create --subnet 10.233.0.0/16 penguin-bench

# create a private key file once; never commit it or put the key on a command line
mkdir -p ~/.config/mat-bench && chmod 700 ~/.config/mat-bench
${EDITOR:-vi} ~/.config/mat-bench/judge.key   # paste the DeepSeek key, save, quit
chmod 600 ~/.config/mat-bench/judge.key

# on the host, keep the proxy running while evaluating
python3 tools/judge_proxy.py --host 0.0.0.0 --port 18080 \
  --api-key-file ~/.config/mat-bench/judge.key
```

The proxy forwards Chat Completions requests to DeepSeek (default
`https://api.deepseek.com/v1/chat/completions`); see the header of
`tools/judge_proxy.py`. Without it the deterministic criteria still run, but the
LLM-judge criteria fail and the official score is incomplete.

## Run a task or a split

Prepare the shared Harbor adapter once from the Benchmark repository's `main`
branch and follow its [shared run instructions](https://github.com/Prism-Shadow/penguin-harness-benchmark/blob/main/README.md#running-a-task-for-agents):

```bash
git clone --branch main --depth 1 --filter=blob:none --sparse \
  https://github.com/Prism-Shadow/penguin-harness-benchmark.git penguin-benchmark-adapter
git -C penguin-benchmark-adapter sparse-checkout set agents
export ADAPTER_DIR="$(git -C penguin-benchmark-adapter rev-parse --show-toplevel)/agents"
git -C "$ADAPTER_DIR" rev-parse HEAD
```

One trial of one generated task (run from this checkout):

```bash
export PYTHONPATH="$ADAPTER_DIR"
uvx --from harbor==0.23.0 harbor run -p generated/tasks -i <question-id> \
  -a penguin_agent:PenguinAgent -m <provider>/<model_id> \
  --ak thinking=<level> --ak penguin_version=<penguin version> \
  --ak run_timeout=10m --ak max_turns=50 \
  --extra-docker-compose "$ADAPTER_DIR/shared-network.yaml" \
  --agent-setup-timeout-multiplier 2.5 -k 1 -n 1 \
  --job-name <job name> -o jobs -y
```

For a whole split, edit the placeholder `model_name` in `job-train.yaml` /
`job-test.yaml` (and the thinking level/versions if needed), then:

```bash
export PYTHONPATH="$ADAPTER_DIR"
uvx --from harbor==0.23.0 harbor run -c job-test.yaml \
  --extra-docker-compose "$ADAPTER_DIR/shared-network.yaml" -y
```

The job files set `n_concurrent_trials: 4`, one attempt, `run_timeout: 10m`,
`max_turns: 50`, and a 1,200-second Harbor agent timeout. Change the model,
thinking and budgets explicitly for an experiment and record them; the package
statements give the per-task launch.

## Evaluation protocol

See [PROTOCOL.md](PROTOCOL.md) for the fixed split, the one-run-per-question
setting, metrics, retries and reporting rules. In short:

- Train and Test are disjoint and exhaust the 213 questions; use Train for
  optimization and Test only for held-out evaluation. Do not select a version on
  Test.
- One trial per question; never rerun a trial after the agent ran. Execution
  failures (no `agent_execution.started_at`, `server_failed`, `config_failed`,
  requests=0) and grader failures (missing reward, grader crash,
  `grading_error`) are not zero scores; record them separately. A grader
  failure can be regraded from the saved answer without rerunning the solver,
  with the retry disclosed.
- Score = `verifier_result.rewards.reward` × 100. Report question pass (all
  criteria), criteria passed/total, mean weighted score, with the exact adapter
  commit, model, thinking level, budgets and judge endpoint.
- The LLM judge introduces noise; the judge proxy and its model/version must be
  recorded with the results. These are not the official MAT leaderboard scores.

## Attribution and privacy

The question bank, prompts and reference answers belong to
[AI4MS/mat_agent_bench](https://github.com/AI4MS/mat_agent_bench); the grader is
the official `mat_bench` 0.6.3 package. See [SOURCE.md](SOURCE.md),
`tools/mat-base/README.md` and the upstream repository for attribution and
licence terms. The generated tasks
contain the reference answers in their `tests/` directories; keep
`generated/`, `vendor/`, `jobs/` and raw traces private and never ship them to a
solver. `splits/splits.json`, `prepare.py`, `tools/` and the job
templates are the public content of this repository.
