# Source data and attribution

- Upstream repository: <https://github.com/AI4MS/mat_agent_bench>
- Pinned commit: `9e08a8b791e4e91c916cf6289d0ab478d048a773`
- Question bank: 213 questions — 178 simulation, 15 material
  characterization, 10 search and interpretation, 10 end-to-end research.
- Grader: the official `mat_bench` 0.6.3 package (with its `[validators]`
  extra), installed into the `mat-bench-base:0.6.3` image built from
  `tools/mat-base`.
- The `PXRD_pawley_303K_001_20260616` question is transformed locally by
  `prepare.py` to the `eval_results.json` / `checks` schema and a one-sided
  wR ≤ 25% criterion. The transformation is applied only to the generated,
  private question bank; the public repository does not carry the official
  reference answers.

`prepare.py` downloads the official question bank tarball at the pinned commit
into `vendor/` and generates one Harbor task per question. The generated tasks
contain the official prompts and reference answers in their `tests/`
directories; they are excluded by `.gitignore` and must stay private. The
solver must never receive `tests/` or the reference answers.

The original adapter code and documentation in this repository (for example
`prepare.py`, `tools/`, the job templates and `PROTOCOL.md`) are licensed under
the Apache License 2.0; see `LICENSE`. The upstream question bank, prompts,
reference answers and grader retain the upstream authors' terms. No separate
upstream licence file or licence metadata was present in the upstream
repository at the pinned commit; consult the upstream project for its terms.
