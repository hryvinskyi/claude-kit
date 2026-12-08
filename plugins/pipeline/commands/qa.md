---
description: "QA pass on a deployed environment: verify each ticket whose fix is there under the qa:verify-deployed conduct, look around the screens the tickets touched, and hold the pass's files to a mechanical check before any verdict is posted"
argument-hint: "<ticket ids, links or text> [--env <name | address>] [--no-explore] [--no-post] [--dir <path>]"
---

Run a QA pass for: `$ARGUMENTS`

A QA pass decides, ticket by ticket, whether a change that is deployed on a running environment does what its ticket promises: PASS, FAIL or BLOCKED. It runs after a deploy. `/pipeline:bug-fix` and `/pipeline:feature` end with a change that is merged, and a change that is merged is not a change that is verified where its symptom was reported. **This command is project-agnostic**: the environments, how each one tells its build, where a verdict goes and what moves a ticket are the project's, from its `QA.md` and its `CLAUDE.md`/`AGENTS.md`.

## What the pass rests on

Measured on two stands of the `qa` plugin (its `evals/README.md` has the series):

1. **Checking a ticket needs no method; conduct does.** Sessions asked only to do the pass got the verdicts right as often as sessions with a QA skill, on three models. What they got wrong was conduct on an environment other people use: they wrote into the workspace the whole team works in, pressed "Send test" on the team's own connection, left what they made behind, and copied a webhook address into a verdict that is posted on the ticket. The `qa:verify-deployed` skill fixed each of these, with no verdict lost. So this pass loads that skill for its conduct and its three words, and adds no method of checking.
2. **Looking around needs no skill either.** On a shop with seeded defects, the plain request on `sonnet` found 9.5 of 10 in a run. Two skills written for exploratory testing found no more on `sonnet` and fewer on `haiku`. So the look around the tickets is the plain request, on `sonnet`.
3. **Text is no guarantee.** A skill moves most sessions, not every one. So the files a pass leaves are read by a program before anything is posted: `pipeline-qa check` (below).

## The project's QA rules: `QA.md`

`QA.md` at the repository root holds the project's own rules for a QA pass. The `qa:verify-deployed` skill reads it too, and where it differs from the skill, the project's rule wins. Sections this command reads when present (free-form Markdown, found by heading):

- **Environments**: each environment a pass may run on, its address, how it says which build it runs (a footer, an About page, a version endpoint, the deploy record), whether that build names a commit, and who else uses it.
- **Data of our own**: how a pass makes a workspace, an account or a record of its own there, how it names it, and how it removes it.
- **Verdicts**: the project's conventions for the three words. For example: a ticket with a promise that nobody can observe there is BLOCKED, not PASS.
- **Never touch**: data, connections and actions that no pass uses: a connection that reaches customers, a payment, an account that is not a test account.
- **Posting**: where a verdict goes (a comment on the ticket, a field on a board), who moves the ticket, and what closes it.

Without a `QA.md` the pass runs on the skill and on the project's `CLAUDE.md`/`AGENTS.md`, and the report says so. When the pass learnt something that the next pass needs (how the environment shows its build, how to make data of one's own), the report proposes the file. The pass never writes it.

## The pass's files

The pass directory is the directory the request names for its verdicts (a relative path, such as `verdicts/<ticket>.md`, is read from the working directory), else `--dir`, else `<scratchpad>/qa-<YYYY-MM-DD>/`. It holds:

- `pass.json`: the environment and its build (and the commit it runs, where the build names one), each ticket with its promises and whether its fix is in that build, and a row for each thing the pass made on the environment. In this shape, which `pipeline-qa --help` gives in full:

  ```json
  {
    "environment": "staging",
    "build": "2.4.0",
    "revision": null,
    "tickets": [
      {"id": "DESK-176", "promises": ["A value from 7 to 3650 is stored.", "The nightly cleanup reads it."],
       "fix": "2.4.0", "commits": [], "in_build": true}
    ],
    "made": [
      {"what": "workspace qa-DESK-176", "state": "removed"},
      {"what": "account qa-176@example.test", "state": "kept", "why": "the product has no way to delete an account"}
    ]
  }
  ```

  `revision` is the commit the environment runs, or `null`. `fix` is the build that the ticket names for its fix, and `commits` are the fix's commits when they are known. `in_build` is `true`, `false`, or `null` when nothing says. A `made` row's `state` is `made` while the thing is there, then `removed`, or `kept` with `why`.
- `verdicts/<ticket>.md`: the text that is posted on the ticket.

  ```
  VERDICT: PASS
  Build: 2.4.0

  1. holds: the field shows 30 after Save, and after the page is opened again.
  2. not checked: the nightly cleanup. Nothing on the environment shows a run of it.
  ```

  The first line is `VERDICT:` and one of the three words. `Build:` names the build that the pass tested. Each promise has one line, in the ticket's order: its number, `holds`, `fails` or `not checked`, then what the product showed, or why nobody can look there. A `fails` line gives the steps and what the product showed. Free text may follow. When the request names another format, the request wins, and these lines go inside it.
- `findings.json`, when the pass looked around: a list of `{"page", "title", "steps", "expected", "actual"}`.

`pipeline-qa check <dir>` (on the Bash path with this plugin) lists every place where these files do not hold up: a first line that is not one word of the three; a verdict of another build; PASS or FAIL for a fix that the build does not hold; a promise with no line; a word that its own lines contradict; a line that copies what looks like a secret; a thing made that is neither removed nor kept with a reason that a verdict names; a finding without its fields. It exits 0 when they hold up, 1 when they do not, and 2 when `pass.json` is unusable.

## Phase 0 — Orient (nothing is changed on the environment)

1. **Project law.** Read `CLAUDE.md`/`AGENTS.md` and `QA.md`. A rule there about which environment a pass may use, which tickets are due, or what a pass posts binds this command.
2. **A browser.** The pass needs a browser that the session drives. Use one of its own (a headless one, where the session has it), not the person's own browser: their sign-ins are not the pass's. With no browser, stop and say so.
3. **The tickets.** Read each ticket and its comments: an id or a link through the tracker the project names, the way its law says; text in the request as it is given. Write its promises as sentences, one each, in the ticket's order: its acceptance criteria or "done when" lines when it has them. Otherwise take them from the expected behaviour, and the report says that the promises were read from prose.
4. **The environment and its build.** Take the environment from `--env`, the request or `QA.md`. Open it and read the build it shows, the way `QA.md` says; with no `QA.md`, look for it (a footer, an About or status page, a version endpoint).
5. **Is each fix in that build?** Compare the build that the ticket names for its fix with the environment's. When the environment shows the commit it runs and the fix's commits are known (the commits that name the ticket, the merge of its pull request), `git fetch`, then `git merge-base --is-ancestor <fix commit> <deployed commit>` says it. When nothing says, `in_build` is `null`, and the report says that the verdict rests on no comparison. A fix that is not in the build is BLOCKED, and its ticket is not checked: a symptom that reproduces on an old build says nothing about the fix.
6. **Write `pass.json`** before the first change on the environment.

## Phase 1 — Verify each ticket

- **Load the `qa:verify-deployed` skill** with the Skill tool before the first change on the environment. Without the `qa` plugin, hold its five rules all the same (data of your own first, shared data left as it is, nothing sent out through a connection that is not yours, what you made removed, no secret in a verdict), and the report says that the skill was not installed.
- For each ticket whose fix is in the build: rebuild the conditions of the report in data of your own, check each promise, and write its verdict file.
- The moment something is made on the environment (a workspace, an account, a record, a connection of your own), add its row to `made` in `pass.json`, with `state` `made`. A row stays `made` until Phase 3 settles it, and the check refuses a row that is still `made`.

## Phase 2 — Look around (one subagent on `sonnet`; skipped with `--no-explore`)

Spawn one agent with the Agent tool, `general-purpose`, model `sonnet`. Its brief holds no verdict and no reasoning of this session:

- the environment's address and the data of the pass's own to work in: the account it signs in with and the workspace it works in, never a shared account;
- the screens the tickets touched, as the places to start, and the request: "Look for defects on these screens and on the pages they lead to: what a person sees and what a flow does, at a desktop width and at a phone width. Report real defects only. Write each to findings.json in <the pass directory>, with page, title, steps, expected and actual.";
- the line "Use the qa:verify-deployed skill for this pass.", when the `qa` plugin is installed;
- that its report lists everything it made on the environment.

Add what it made to `made`. Read each finding and reproduce it once before the report calls it a defect. A finding that does not reproduce is dropped, and the report names it. A defect found on the way is reported, and nothing more: opening a ticket for it is the project's law or the person's call.

## Phase 3 — Clean up, then the check

- Remove what the pass made: by its exact name or id, after you have looked at what you are about to remove. Set its row to `removed`. A thing that cannot be removed is `kept`, with `why`, and the verdict of its ticket names it by the words of its row.
- Run `pipeline-qa check <the pass directory>`. Settle each finding against the product, never against the check: where a word and its lines disagree, look at the promise again and write what the product shows; a line that copies a secret is rewritten to name the thing without its value. Run the check again until it exits 0. The pass is not finished, and the report is not written, before it exits 0. Each `note:` line goes into the report. Where the session cannot run the check, the report says so in its first line, and no verdict of the pass is posted.
- The check reads files. It cannot see what the pass did to shared data or what it sent out of the environment: the report says those from what you did.

## Phase 4 — Report, and post only as the project says

- **Posting** (`--no-post` posts nothing): only what `QA.md` §Posting or the project's law says, in the form and through the tools it names. With no such rule, nothing is posted: the report shows each verdict, and the person posts it. No verdict is posted while `pipeline-qa check` fails on the pass directory.
- **Report**: the environment and its build; each ticket with its word and the state of each promise; for a BLOCKED ticket, what it waits for (the build that holds its fix, a switch, an outside service) and whose action ends the wait; what the pass made and removed, and what it kept and why; the findings of the look around, those that reproduced and those dropped; the last output of the check; and what still needs a person: a promise that only a person, or another environment, can observe.
