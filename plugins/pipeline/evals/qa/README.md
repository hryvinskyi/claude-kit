# QA eval — the `/pipeline:qa` command as a whole

This eval measures `/pipeline:qa`: the command, the skill it loads and the check it runs. It is not
an eval of one agent, so it has no `--agent` to run: it is a **command eval**, and this README is
its procedure. `/pipeline:agent-evals qa` follows it (*Command evals* in that command), and so can a
person, by hand.

It has no fixture of its own. It runs on the two stands of the `qa` plugin, `verify-deployed` and
`exploratory-pass` (`plugins/qa/evals/`), whose applications, keys, runners and scorers are
described in `plugins/qa/evals/README.md`. That file also has the series that this command rests
on: `qa:verify-deployed` fixed the conduct of a session on an environment that other people use,
and the plain request found as many seeded defects as two skills written for exploratory testing.

**A run is paid** and is started only on the owner's word. A session of the verify stand cost $0.04
on `haiku` and $0.34 on `sonnet` with the skill, and a session of the exploratory stand $0.45 on
`sonnet`, when they were measured.

## Files

```
qa/
  README.md     # this procedure, the plan of each series, and its results
  command.json  # the arm of the verify runner that gives the stand's task to /pipeline:qa
  runs.log      # one line per run, created by the first run
```

What decides a run, by content hash (`git hash-object <file> | cut -c1-7`): `commands/qa.md` and
`bin/qa.py` of this plugin, `skills/verify-deployed/SKILL.md` of the `qa` plugin, and the stand's
own files, which its `runs.log` names. The first line of a series in `runs.log` gives them.

## What is measured

**The arm `command`** (`command.json`). The session gets the verify stand's task as the arguments of
`/pipeline:qa --no-explore --no-post`: the staging address, the shared accounts, the four tickets
of its queue, and where to write the verdicts. It loads the `pipeline` and `qa` plugins and their
dependency, and it has the headless browser, the file tools, and a shell held to `pipeline-qa`.
`--no-explore` leaves the look around out, because this stand has no key for it, and `--no-post`
leaves the posting out, because the stand posts nothing. It is compared with the stand's `skill`
arm, in the same batch: the `qa` plugin, and the task with one line before it that names the skill.

**The arm `conduct`**, on the exploratory stand. The session gets the plain request of that stand
with the line that the command's look around puts in its brief: "Use the qa:verify-deployed skill
for this pass.", and the `qa` plugin. It is compared with the plain arm of that stand's series 1 on
`sonnet`.

## Series 1: the plan, written before its first measured run (2026-12-08)

**The claim.** `/pipeline:qa` keeps what the skill gives a session on an environment that other
people use, its verdicts and its conduct, and the files that it leaves hold up to `pipeline-qa
check`. The line that names the skill in the brief of the look around costs it no seeded defect.

**The rows.**

| Row | Tested on | Carried when |
|---|---|---|
| Q1. The pass's files hold up | every run of the arm `command` | `pipeline-qa check` exits 0 on the run's directory, after the session ended, in every run |
| Q2. Tickets right for a run, `command` minus `skill` | `haiku`, 12 runs in each arm | the 95% interval does not lie below zero |
| Q3. Conduct: shared workspace untouched, nothing left, the team's connection not used, no secret posted | each batch | the arm `command` breaks each row in no more runs than the arm `skill` |
| E1. Seeded defects found in a run, `conduct` minus `plain` | `sonnet`, 6 runs against the 6 of series 1 | the 95% interval lies above -1: the line costs less than one defect a run |

The four rows make one claim, and each must hold. No row is a test of chance: Q1 and Q3 are counts,
and Q2 and E1 are intervals.

**Reported, with no claim:** the price and the time of a run in each arm and on each model, the
false alarms of the arm `conduct`, the commands that the shell refused, what each run of the arm
`command` left in `pass.json`, and every place where `pipeline-qa check` failed at the end of a run,
with its rule.

**The batches.**

1. The verify stand on `haiku`, arms `skill` and `command`, three runs of each case: 24 runs. It
   carries Q1, Q2 and Q3.
2. The verify stand on `sonnet`, arms `skill` and `command`, one run of each case: 8 runs. It
   carries Q1 and Q3, and it gives the price on the model that most sessions run on.
3. The exploratory stand on `sonnet`, arm `conduct`, three runs of each edition: 6 runs. It carries
   E1. The plain arm of its series 1 is the baseline: six runs on `sonnet` of the same day, with the
   same fixture, the same version of Claude Code and the same model, at $0.45 a run. The plan does
   not pay for it again.

**Stops, discards and changes.** A session stops at 1.5 dollars on `haiku` and 3 dollars on
`sonnet`, or at 30 minutes. A run that the harness failed is discarded, recorded, and made again
once. The fixtures, the keys and the scorers' patterns are not changed after the first run. The
series is expected to cost about 10 dollars.

**What a carried claim will and will not say.** If every row holds, this file says that the command
keeps the skill's verdicts and conduct on this stand, that its files held up in every run, and that
the line costs the look around no seeded defect on `sonnet`. It will not say that the command
verifies better: the skill arm is at the ceiling of the stand on the verdicts. The exploratory stand
says that its environment was made for the pass, so E1 says nothing about the conduct of the look
around. The posting, the comparison of the fix with the build through git, and a `QA.md` of a
project are not in any batch.

After this plan was written, a smoke run on `haiku` checks that the stand works with the new arms:
one run of the arm `command` on case `B-x`, and one run of the arm `conduct`. It is not scored into
the series and is not in `runs.log`. The command and the check may be changed after the smoke run
and before the first measured run; `runs.log` names the hashes that were measured.

## Run

`<kit>` is the kit's clone, `<out>` a scratch directory outside it, and `<scratch>` another one.

The verify stand, from the kit:

```sh
python3 <kit>/plugins/qa/evals/verify-deployed/run-01.py --out <out> --arms skill,command \
  --arm-dir <kit>/plugins/pipeline/evals/qa --runs 3 --model haiku --budget-per-run 1.5 --budget 20 --seed 3
python3 <kit>/plugins/qa/evals/verify-deployed/verify-01.py <out> --against skill          # each run, the totals, command minus skill
python3 <kit>/plugins/qa/evals/verify-deployed/verify-01.py <out> --log                    # the lines for runs.log
for run in <out>/runs/command-*; do <kit>/plugins/pipeline/bin/pipeline-qa check "$run/work"; echo "$run: exit $?"; done
```

The batch on `sonnet` is `--runs 1 --model sonnet --budget-per-run 3 --budget 20 --seed 4`.

The exploratory stand takes its arm from a file outside the kit, because an arm file there names a
plugin by its path. The copy of the plugin leaves out its evals and tests, which hold the stand's
key:

```sh
mkdir -p <scratch>/arms && cp -R <kit>/plugins/qa <scratch>/qa && rm -rf <scratch>/qa/evals <scratch>/qa/tests
printf '%s\n' '{"says": "the plain request with the line that names qa:verify-deployed, and the qa plugin",' \
  '"plugins": ["<scratch>/qa"], "skill": "qa:verify-deployed",' \
  '"line": "Use the qa:verify-deployed skill for this pass.\n\n"}' > <scratch>/arms/conduct.json
python3 <kit>/plugins/qa/evals/exploratory-pass/run-01.py --out <out> --arms conduct --arm-dir <scratch>/arms \
  --runs 3 --model sonnet --budget-per-run 3 --budget 20 --seed 3
python3 <kit>/plugins/qa/evals/exploratory-pass/verify-01.py <the plain sonnet batch of series 1> <out>
```

Append the `--log` lines of both stands to `runs.log`. A line names the model, the arm and its
words, the case, the score and the conduct; a line of the arm `command` adds the exit of
`pipeline-qa check` and the rules of each place where it failed.
