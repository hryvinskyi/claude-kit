## Phase 2 — Run the shared review in Codex

Use `pipeline-review-codex` for waves and deltas. It runs the kit's `workflows/review.js` with fresh
read-only Codex CLI sessions. Use a private, ignored scratch directory per review. Keep it until
triage and reporting finish. The CLI must be signed in. Each agent consumes the current profile's
model allowance. Give the user a progress update when a pass finishes.

The class selects the passes. S uses B, M uses A and B plus C on security paths, and L uses A, B and C.
Every wave includes mechanical checks. Regular waves add a native Codex review. Reviewers run in parallel. Each
completed pass sends its candidate findings to fresh verifiers. The workflow groups and ranks the
results. A delta has one reviewer and the same verification and ranking. Codex uses the configured
model and the workflow's effort, capped at xhigh.

For existing prose in README or docs Markdown/text files, class S only, append `--light` to the wave
when at most three files and 30 changed lines are involved. Keep the independent B pass, verification,
required checks and delta review. This omits the native pass only. Use a regular wave for any logic,
risk, project requirement for the native pass, code examples, uncertain scope or rejected light request.

Finish all edits before starting the wave. Pass `--tree=<CP1>` with the full Git tree id from Phase 0
for a checkout review. For a delta use the new post-fix tree and the prior checkpoint as base.
Keep the same flags on resume. Use the supplied file alone for an external `--diff` with no base.
The runner checks the diff against the named tree before spending any calls. Keep the checkout
unchanged while it holds the review lock. Queue fixes until results arrive, then review the delta.
If external changes invalidate the run, use fresh inputs and a fresh directory.

The CLI inherits the configured profile. `PIPELINE_CODEX_MODEL` selects the primary model and
`PIPELINE_CODEX_LIGHT_MODEL` optionally selects a model for formatting, grouping and mechanical checks.
Keep independent reviewers and verifiers on the primary model. `PIPELINE_CODEX_MAX_CALLS` limits actual
CLI calls per invocation, including native conversion and retries. Report gaps if that limit is reached.
Read `budget.cli_calls`, `budget.cache_hits` and `budget.missing_usage` for actual execution counts.
`budget.used` counts logical workflow requests including replay. Inspect the result even on exit 0.
Resolve every plausible item in the working copy before recording a fix.

{{rules}}

Write the argument object to `<scratchpad>/wave.json`. Use the absolute paths of the brief files from Phase 1.

{{arguments}}

Run `pipeline-review-codex <scratchpad>/wave.json` in the checkout. If the shim is unavailable,
run `node "${CLAUDE_PLUGIN_ROOT}/bin/review-codex.mjs" <scratchpad>/wave.json`.
Record the elapsed time. The command prints the result path and saves the original wave in
`review-workflow.json` and the working copy in `review-result.json`. Read the result before triage.

- Exit 0 means every requested pass returned. Findings still require triage.
- Exit 1 means the run could not complete. Read the error. Never reuse an earlier report as this run.
- Exit 2 means incomplete coverage or failing gates. Report every unavailable or dead member,
  unverified finding, failed gate and unchecked item. Run missing checks under the project's
  normal rules, especially those requiring writes. Never describe a partial review as clean.

After an interruption or a transient failure, repeat the same command with `--resume`.
It reuses valid completed answers from this run only. If the checkout, brief or result changed,
start in a fresh directory. If the CLI is unavailable, use the same passes with Codex subagents,
verify each candidate independently and explicitly report the manual fallback and its gaps.
