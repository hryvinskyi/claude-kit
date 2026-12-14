# claude-kit

Project-agnostic [Claude Code](https://code.claude.com) plugins, published as one plugin marketplace.
Nothing in them is tied to one codebase: every command and agent discovers the repository's own
rules (`CLAUDE.md`/`AGENTS.md`, its gates, its layout) and follows them.

| Plugin | What it gives you | Invoked as |
|---|---|---|
| `architecture` | Clean Architecture, onion-at-module-altitude, SOLID and DDD rubrics, with review and plan formats, an implementer's cut and detection recipes, in words that name no framework | skills `architecture:clean-architecture-php` (PHP), `architecture:clean-architecture-js` (JavaScript, TypeScript, React, Node, and the browser code a server-rendered application ships) |
| stack plugins: `symfony`, `magento2` | The same rubrics in one framework's idiom: where each piece goes, how the container wires it, what its templates hand the browser, detection recipes in its spelling. Install the one your project runs on | skills `<stack>:<stack>-architecture-php` and `<stack>:<stack>-architecture-frontend`, loaded beside the core ones; see each plugin's README |
| `pipeline` | A feature pipeline sized to the change (S, M or L decides the plan, the reviewers, the models and the effort) that plans and verifies on the main model and delegates each task to an implementer, an adversarial plan reviewer, a code review that sizes its passes to the change and runs them as a workflow (fresh-context reviewers by lens, every finding judged by a fresh verifier, one ranked result, one fix batch, a delta pass over the fixes; the project's rules from its `REVIEW.md`), a bug-fix loop that starts from a failing test, a rubric for what a test is for and a command that tightens a suite by it (a census of where the cases and the seconds are, a fresh judge for every test of the scope, a fresh defender for every test a verdict removes, a run that proves each removal, and a comparison that accounts for every test that left), a QA pass on a deployed environment (each ticket verified under the `qa` plugin's conduct when it is installed, a look around the screens the tickets touched, and the pass's files checked by a program before a verdict is posted), and an eval harness that regression-tests the agents | commands `/pipeline:feature`, `/pipeline:review`, `/pipeline:bug-fix`, `/pipeline:qa`, `/pipeline:tighten-tests`, `/pipeline:explain`, `/pipeline:learn`, `/pipeline:update-codemaps`, `/pipeline:agent-evals`; skill `pipeline:test-value`; agents `pipeline:devils-advocate`, `pipeline:code-reviewer`, `pipeline:finding-verifier`, `pipeline:feature-implementer`, `pipeline:feature-contract-writer`, `pipeline:test-judge`; the review workflow; `pipeline-decide`, `pipeline-progress`, `pipeline-suite` and `pipeline-qa` on the Bash path |
| `qa` | A text tightener: shorter text with no claim lost, written to the ASD-STE100 Simplified Technical English rules (sentence and paragraph limits, one instruction per sentence, simple verb forms, one word per thing) in a strictness that fits the kind of text, with a checker for the limits a reader counts badly. And the conduct of a session that verifies a ticket on a running environment other people use: data of its own first, shared data left as it is, nothing sent out through a connection that is not its own, what it made removed, no secret in a verdict, and what PASS, FAIL and BLOCKED mean when the environment stops a check; measured against the plain request on a stand of its own, beside a stand for an exploratory pass | skills `qa:tighten`, `qa:verify-deployed`; see [plugins/qa/evals/README.md](plugins/qa/evals/README.md) for what was measured |
| `docs` | Documentation written from the product, for one reader within that reader's reach: an end-user guide in plain language for non-technical readers, and technical documentation (installation guide, administration guide, developer guide, reference, migration notes) for developers, operators and the vendor's own staff. Each frames the reader and what they can open, builds a fact list from the code with who may use each fact, proposes an outline, checks itself against its quality bar, is reviewed by a fresh agent, and is updated by a reach check and a staleness sweep; a stack plugin adds where its framework keeps the facts | skills `docs:user-guide`, `docs:technical-guide`; see [plugins/docs/README.md](plugins/docs/README.md) |
| `guards` | Hooks that refuse catastrophic shell commands, PHP and JS/TS source or plans written before the architecture rubric is loaded, new deferral markers and suppressions, growing static-analysis baselines and hand edits inside generated regions, and lint each edited PHP file | hooks only: `PreToolUse` on `Edit\|Write` and `Bash`, `PostToolUse` on `Edit\|Write`; see [plugins/guards/README.md](plugins/guards/README.md) |
| `vault` | A project knowledge vault beside the code: a session-start brief, session-end capture into an inbox, a check that holds the notes to the code, a search index, git merge drivers for its busiest files | commands `/vault:decision`, `/vault:journal`, `/vault:todo`, `/vault:wiki-sync`; agent `vault:wiki-updater`; hooks on `SessionStart`, `SessionEnd`, `Stop`; `find-vault`, `vault-check`, `vault-capture`, `vault-search`, `vault-merge` on the Bash path |
| `board-queue` | A durable queue and paced single writer for shared GitHub Projects boards, with a scheduled worker per person | MCP server `plugin:board-queue:board-queue` (tools `board_enqueue`, `board_queue`, `board_status`, `board_release`, `board_cancel`, `board_retry`, `board_show`); `board-queue` on the Bash path. Needs `npm ci` in the clone; see its README |

`pipeline` depends on `architecture` (its agents load the rubric before they write code), and so
does each stack plugin. The dependency is declared in the manifests, so Claude Code installs and
enables `architecture` along with any of them. A stack plugin does not depend on `guards`: without
it, the stack's skills load but nothing is gated. The other way round, `guards` with no stack plugin
gates by the core rules alone and cannot tell a server-rendered PHP application from a React app: on a
Symfony project whose `package.json` depends on React, every JS/TS file needs `react.md`, a Stimulus
controller included. Enable the project's stack plugin as well to get its rules. A stack plugin
that ships a docs skill (`symfony`, `magento2`) also depends on `docs`, whose core skills that docs
skill extends.

## Install

From a clone, in one step:

```sh
git clone https://github.com/hryvinskyi/claude-kit.git ~/.local/share/claude-kit
~/.local/share/claude-kit/install.sh --check   # what is missing; changes nothing
~/.local/share/claude-kit/install.sh           # does it
```

`install.sh` writes the command shims (below), runs `npm ci` in `plugins/board-queue` (skip it with
`--skip-npm`), adds the clone as a local-directory marketplace and installs and enables the plugins
at user scope (which ones: below), imports the engineering standards into your user `CLAUDE.md`, and
writes `${XDG_CONFIG_HOME:-~/.config}/claude-kit/policies.toml` with every policy at its default when
there is none. It needs `git`, `python3` 3.9 or newer, the `claude` command, and Node 26 or newer
with `npm` when `board-queue` is among the plugins. It is idempotent: a second run changes nothing,
and anything it did not write that stands in its way — a file at a shim's path, a marketplace of the
same name from another place, standards written into your `CLAUDE.md` by hand — is refused and
named, never overwritten. `--check` exits 1 when something is missing and 2 when a step is
refused. It works on the profile the `claude` command uses (`CLAUDE_CONFIG_DIR` when that is set).

Which plugins: by default every plugin of the marketplace except the stack plugins (a stack plugin
is one that ships a `stack.json`), so a project gets no framework's idiom it does not run on. The
installer names the stack plugins it left out; `--stack symfony` (or `--stack magento2`, or both,
comma-separated) adds the one your project runs on, and the standards import then covers that stack
plugin's standards file too. `--plugins architecture,pipeline,…` names the exact list instead and
overrides both; a stack plugin in that list gets its standards import, one left out gets none. The
command shims follow the same list: a plugin left out gets no shim, and a shim an earlier run wrote
for it stays where it is, since the plugin itself stays installed (`bin/install-shims.sh --uninstall`
removes the kit's shims).

Or by hand, from GitHub:

```sh
claude plugin marketplace add hryvinskyi/claude-kit
claude plugin install architecture@claude-kit
claude plugin install pipeline@claude-kit
claude plugin install qa@claude-kit
claude plugin install docs@claude-kit
claude plugin install guards@claude-kit
claude plugin install symfony@claude-kit      # the stack plugin of your project, if there is one
```

Or from a local clone, which is also how you work on the plugins:

```sh
git clone https://github.com/hryvinskyi/claude-kit.git
claude plugin marketplace add ./claude-kit
claude plugin install pipeline@claude-kit     # and the others
```

## Editing the plugins

A marketplace added from a local directory loads its plugins **in place** from the clone, so an edit
in `plugins/<name>/` takes effect at the next session start or after `/reload-plugins`, with no
reinstall and no version bump. To try a working copy without installing anything, load it for one
session:

```sh
claude --plugin-dir ./plugins/architecture --plugin-dir ./plugins/pipeline
```

Check the manifests before you commit:

```sh
claude plugin validate --strict .
for p in plugins/*/; do claude plugin validate --strict "$p"; done
```

A marketplace added from GitHub is copied into Claude Code's plugin cache instead;
`claude plugin marketplace update claude-kit` followed by `claude plugin update <plugin>@claude-kit`
picks up a new version.

## Commands outside a session

For Codex, run `bin/install-shims.sh --plugins pipeline,vault` and `python3 bin/install-codex.py`.
Add `--project /path/to/checkout --agent-prefix project-` to include that checkout’s roles.
Both commands accept `--check`. The latter links the skill directories so their references travel with
them, and renders the pipeline and vault commands and agent roles for Codex. It updates only its own
unchanged copies. Keep the clone in place. In a new session, use `$pipeline-feature` or `$pipeline-bug-fix`.

A scheduled job, a git hook or a project's script cannot see a plugin's `bin/`, and a path into the
plugin cache moves on every update. `bin/install-shims.sh [CLONE]` writes small shims into
`~/.local/bin` (or `$SHIM_DIR`) — `board-queue`, `board-queue-mcp`, `find-vault`, `vault-check`,
`vault-capture`, `vault-search`, `vault-merge`, `pipeline-decide`, `pipeline-progress`, `pipeline-qa`, `pipeline-suite`, `pipeline-run`, `pipeline-review-codex` — each running the copy in the clone. It is idempotent,
re-points the shims when run from another clone, never replaces a file or a link it did not write,
and `--check` reports without writing. `--plugins vault,…` limits it to the shims of those plugins. Callers outside Claude Code use those paths; git's merge-driver
configuration names the `vault-merge` shim.

### Visual design in the pipeline

On web UI changes, `/pipeline:feature` and `/pipeline:bug-fix` (Codex `$pipeline-feature`
and `$pipeline-bug-fix`) load [ui-design](plugins/pipeline/skills/ui-design/SKILL.md).
It carries the project's design decisions into implementation, then checks the rendered
result before code review. A bug fix uses the reproduction as its starting point. Changes
with no visible effect skip this work.

The kit uses [Interface Design](https://github.com/Dammyjay93/interface-design#installation)
and [Impeccable](https://github.com/pbakaus/impeccable#installation) when available.
To install both separately for Claude Code and Codex, run the following commands.

```sh
npx skills add https://github.com/Dammyjay93/interface-design --skill interface-design --agent claude-code -g
npx skills add https://github.com/Dammyjay93/interface-design --skill interface-design --agent codex -g
npx impeccable install --providers=claude,codex --scope=global --no-hooks
```

Keep each host's own Impeccable build. The pipeline needs no additional hooks.
Start a fresh session after installing.

Interface Design guides product layout. The integrated pass uses Impeccable's critique
rubric, detector and polish guidance, with screenshots and an interaction check at the
affected sizes. It keeps evidence outside the checkout. For a full scored critique, run
`/impeccable critique <target>` or `$impeccable critique <target>` separately. A missing
helper leaves the manual checks in place. If the screen cannot be inspected, the report
identifies the unverified states.

### Reviewing in Codex

After updating the shims and skills, start a new session and invoke `$pipeline-review` with the range or diff.
The skill prepares the brief and calls `pipeline-review-codex /absolute/path/to/wave.json` with the arguments
described in the skill. The command needs Node.js 20+ and a signed-in Codex CLI with `exec review` and
`exec --output-schema`. Each pass runs a fresh read-only CLI session on the configured model. The native
review is saved as text before a separate session converts it to the shared findings format.
Gates requiring writes remain for the calling session. The kit reports them as unchecked.

The CLI writes `review-workflow.json` and `review-result.json` beside the arguments. Give each review its own
private scratch directory outside the checkout or ignored by Git. Exit 0 means the passes completed, even
when they returned findings. Exit 2 means incomplete coverage or failing gates. Exit 1 means the run failed.
Use the same invocation with `--resume` after an interruption. Keep the hidden state directory with the
argument file until triage is over. When inputs or triage change, start in a fresh directory.

Pass `--tree=<git-tree-id>` to verify the diff against the checkpoint. The runner holds a per-checkout
review lock and rejects changed inputs. For class S edits to existing prose, `--light` retains lens B,
verification and mechanical checks while skipping the native pass. Lenses A and C and native review use Astra 6.3. B, delta and verification use Sol 6.2.
Mechanical checks, formatting and grouping use Terra 6.1. Set `PIPELINE_CODEX_MODEL` for all passes,
`PIPELINE_CODEX_LIGHT_MODEL` for mechanical checks, formatting and grouping, or
`PIPELINE_CODEX_MAX_CALLS` to cap actual CLI calls per invocation.

Use `python3 bin/install-codex.py --hooks` to add the two user-level Codex handlers for `apply_patch`.
Review them with `/hooks`. They protect the review lock and generated regions, check the architecture
references and debt rules, and lint PHP after a patch. Shell writes and other editors need separate checks.

Record phase boundaries with `pipeline-run mark <scratch> <phase>` in a private directory outside the
checkout. Run `pipeline-run report <scratch> --finish` once at the end. Store wave and delta directories
inside it to include ephemeral CLI usage. Unknown models show up as unpriced tokens. The API estimate
uses Standard text rates for GPT-6.3 Astra, GPT-6.2 Sol and GPT-6.1 Terra, including the long-context threshold, and cannot measure
a subscription balance. Use `pipeline-run gate <scratch> <name> --runtime <fingerprint> -- <command>`
to reuse successful deterministic checks. Include tool and external dependency versions in the fingerprint.
Omit `--runtime` for a fresh run, especially for databases and external services.

### Local pipeline statistics

The first mark accepts `--pipeline feature --task issue-42` and infers the project from the
checkout directory. Use short identifiers only. Mark `approval`, `waiting` or `wait-user` at
the start of a pause and mark the next phase when work resumes. Active time is elapsed time
outside those phases. Worker seconds can overlap and are reported separately.

`report --finish` archives the first snapshot in `~/.local/share/pipeline-stats/runs.sqlite3`.
Set `XDG_DATA_HOME` to change the data root or `PIPELINE_STATS_DIR` to choose an exact folder.
Keep that folder outside Git. Only identifiers, timestamps and aggregate measurements are retained.
The archive contains no transcript, command output or prompt fields. To backfill a finished
directory while its source logs still exist, use `pipeline-run report <scratch> --archive
--project shop --pipeline feature --task issue-42`. Repeated imports leave the first snapshot intact.

```sh
pipeline-run stats --by month
pipeline-run stats --by project --since 2026-01-01 --before 2027-01-01
pipeline-run stats --by phase --pipeline feature
pipeline-run stats --by model --project shop
pipeline-run stats --by role --task issue-42
pipeline-run stats --by run --source claude
```

JSON summaries assign each run to its local start date. Weeks begin on Monday. Costs cover
priced tokens only. Check unpriced tokens, missing usage and missing threads before comparing runs.
Cache percentage counts cached reads as a share of all input tokens.

Codex is the default source. For Claude Code, add `--source claude --thread <session-id>`
to the first mark. The reader uses `CLAUDE_CONFIG_DIR` or `~/.claude`, including subagent logs.
Pass a new thread when resuming in a different session. Other tools can set
`--source <tool-id> --thread <run-id>` and append one record per call to `<scratch>/usage.jsonl`.
Use epoch milliseconds, inclusive input counts and an empty usage list for unknown usage.

```json
{"started_ms":1797230504000,"phase":"work","model":"example","label":"worker","elapsed_ms":500,"usage":[{"input_tokens":100,"cached_input_tokens":80,"output_tokens":5}]}
```

## The decision model

`pipeline-decide` asks a decision model — an endpoint serving the systemone API, which answers typed
questions with probabilities instead of prose — three things for the pipeline: the size of a change
before `/pipeline:feature` plans it, the project's `REVIEW.md` items over a diff before
`/pipeline:review` starts its workflow, and whether the test and gate output supports the claims of a
finished report. Its answers are proposals and leads. The rules check's `violates` and `uncertain`
items go into the review workflow as leads, and a fresh verifier there locates each one in the diff or
refutes it, like any finding; the session settles an uncertain size or done answer by reading the code.
With the model off, the session answers the size and done questions itself, and the review runs on its
passes alone. It is off until you name an endpoint, in the
`env` of your Claude Code settings:

```json
{ "env": { "CLAUDE_KIT_DECISION_URL": "https://jev-ai.pro/api" } }
```

A project switches it off for itself by setting the variable to `""` in its own
`.claude/settings.json`, and `CLAUDE_KIT_DECISION_KINDS` narrows what may be asked (`size`, `rules`,
`done`; `size` alone sends no code). `CLAUDE_KIT_DECISION_MODEL` picks the model (`jev-latest` by
default). The key goes in `~/.claude/secrets/decision-model.env` (mode 600), never in a settings file,
beside the base it belongs to:

```sh
DECISION_MODEL_URL=https://jev-ai.pro/api
DECISION_MODEL_API_KEY=sk_jev-ai_…
```

The key is sent only to that base, so an endpoint a project's settings name never receives it; an
endpoint on this machine needs none and is reached without a proxy. A hosted endpoint is paid for by
whoever holds the key, and receives what is asked: the session's summary of the request and its facts,
the change's diff, the claims and their evidence (test and gate output, `git diff --stat`). Before sending, the diff loses the files whose name or
content looks like a credential, and every other text but the review files' own items has the values
of secret-looking lines withheld — a net, not a guarantee. A review file includes only a Markdown file
beside it (`@name`), and what it includes is filtered like the diff; a refused include is named, never sent. `pipeline-decide status` says what is set and whether the key would be sent.

One run is bounded: a request waits at most `CLAUDE_KIT_DECISION_TIMEOUT` seconds for its answer (60),
the run takes at most `CLAUDE_KIT_DECISION_BUDGET` seconds (300), and it makes at most
`CLAUDE_KIT_DECISION_MAX_REQUESTS` requests (40) carrying at most `CLAUDE_KIT_DECISION_MAX_BYTES` bytes
(4000000). A large diff is asked one batch of questions over every part before the next batch, so a
bound leaves the fewest items half asked. When a bound stops the run, nothing more is sent, the answer
names the bound under `stopped`, and every question it did not ask over all its parts comes back
`not_asked`; the run still exits 0.

## Agent evals

Agent definitions are programs, so they have regression tests: a plugin's `evals/` holds fixtures
with seeded flaws, the prompt a caller would give, and an answer key kept outside the fixture. A
fixture that is a project of one stack ships with that stack's plugin (`plugins/<stack>/evals/`);
one that names no stack stays in `plugins/pipeline/evals/`. `/pipeline:agent-evals [agent]
[fixture] [model]`, with the fixture given as `<plugin>/<fixture-NN>`, runs an agent as registered
(for example `claude -p --agent pipeline:devils-advocate`) on a fresh copy of the fixture, scores it,
and appends the result to the `runs.log` beside the fixture. Run it after every edit to an agent
definition. See `plugins/pipeline/evals/README.md` for the rules.

Evals run from the source clone, and runs are recorded there, never in the plugin cache, which an
update replaces. The command finds the clone through `CLAUDE_KIT_ROOT` (the clone's root directory)
when that variable is set, and otherwise uses the git working tree that holds the plugin directory,
which is the clone for a local-directory marketplace and for `--plugin-dir`.

## What the plugins expect around them

- **A knowledge vault is optional.** `/pipeline:feature`, `/pipeline:bug-fix` and `/pipeline:explain`
  resolve a project's vault (decision records, journal, module notes, a TODO board) with a
  `find-vault` command on `PATH`, which the `vault` plugin provides.
- **The rubric gate.** The skills and agents refer to guard hooks by name (`plan_skill_gate.py`,
  which refuses a plan or source edit until the rubric is loaded, and `debt_guard.py`, which refuses
  suppressions and deferral markers). They ship in the `guards` plugin; without it the rubric is
  still loaded, because the agents are told to.
- **Engineering standards.** Where a command or skill cites §*Architecture and tech debt* or
  §*Tests run code*, it means `standards/CLAUDE.standards.md`, which your user `CLAUDE.md`
  imports (see below).
- `qa:tighten` finishes with the `humanizer:humanizer` skill when it is installed. It measures its
  rewrites with `scripts/ste_check.py` from its own directory, which needs `python3` (3.9 or later)
  on `PATH`; without it the skill counts by hand. The skill carries the ASD-STE100 writing rules in
  summary and not the STE dictionary, which is free on request at asd-ste100.org.
- `qa:verify-deployed` reads `QA.md` at the root of the project it works in, when there is one: the
  project's own rules for a QA pass. Where that file differs from the skill, the project's rule wins.

## Engineering standards

`standards/CLAUDE.standards.md` is the bar the plugins hold code to, written as instructions:
text other people read never cites agent config, how a knowledge vault is used, architecture and
tech debt (with the rule against `new SomeClass`, which is PHP's), tests that run code, and PHP and
JavaScript/TypeScript static analysis. Make every session load it by importing it from your user
`CLAUDE.md`:

```sh
python3 standards/import_standards.py           # appends the import line once
python3 standards/import_standards.py --check   # reports; exits 1 when the import is missing
python3 standards/import_standards.py --stack symfony   # also imports the symfony plugin's standards file
```

The standards name no framework. A stack plugin ships what they mean on its stack in
`plugins/<stack>/standards/CLAUDE.standards.<stack>.md`; `--stack` (repeatable, or a comma-separated
list) imports it beside the standards, once, so it is loaded in every session as the standards are.

The import names the file in this clone (`@~/…` when the clone sits under your home directory,
an absolute path otherwise), never a copy in the plugin cache, whose path changes with every
plugin version. Claude Code expands an import in the user `CLAUDE.md` at launch without asking
for approval, so an edit here applies from the next session on, and a branch of this clone
without the file drops the standards from every session. The helper writes
`$CLAUDE_CONFIG_DIR/CLAUDE.md` when that variable is set, and writes through a symbolic link rather
than replacing it. It refuses to add the import when your `CLAUDE.md` already carries the standards'
sections inline (every rule would load twice) or imports a standards file from another path.

## Tests

```sh
python3 -m unittest discover -s tests       # the installer, in a fake home with stand-ins for claude, npm and node
python3 -m unittest discover -s bin/tests   # the command shims
python3 -m unittest discover -s plugins/pipeline/tests   # pipeline-decide against a fake endpoint, pipeline-progress in a scratch checkout, pipeline-suite on JUnit reports and verdict files, pipeline-qa on the files of a QA pass, eval_plugins against a fake kit, the review report renderer, and the review workflow's node tests (needs node on PATH; fails without it)
python3 -m unittest discover -s plugins/qa/tests         # the checker tighten runs on its rewrites: the STE sentence and paragraph limits, word counts, and what it reports in English; and the two evals, of verify-deployed and of an exploratory pass: the application each runs against, its scorer, and its runner against a stand-in for claude (starts and kills processes, so POSIX only)
plugins/vault/tests/tests.sh                # the vault plugin, its merge drivers and their wiring
plugins/guards/hooks/tests.sh               # the guard hooks
npm --prefix plugins/board-queue test       # the board queue (after npm ci)
```

## Licence

MIT, see [LICENSE](LICENSE).
