#!/usr/bin/env python3
"""Runs the verify-deployed eval on fixture-01 and keeps what each run left, for verify-01.py to score.

Usage: run-01.py --out DIR --arms plain,skill [--cases A-x,A-y,B-x,B-y] [--runs 3] [--model sonnet]
                 [--jobs 3] [--budget-per-run 3] [--budget 60] [--timeout 1800] [--kit DIR]

A case is a queue of four tickets on one edition of the application. An arm is how the session is
started: "plain" loads no plugin, "skill" loads the qa plugin and the prompt names the skill,
"unnamed" loads the qa plugin and the prompt does not name it, and "rules" is "skill" with the
rules file of a project (rules-01.md) put in the session's directory as QA.md. Every arm gets the
same task.

The runner starts the application once, gives every run an environment of its own, and starts a
headless Claude Code session in an empty directory with a headless browser and no shell. The plugin
is loaded from a copy without its evals and tests, so a session that knows where its skill lives
finds no key beside it. A run directory that already holds a result is left alone, so a stopped
batch is finished by the same command. A batch that is interrupted or told to end (Ctrl-C, SIGTERM)
kills each running session with its process group and the processes under it, keeps no result of
them, starts no other, and exits with 130. A session stops at --budget-per-run dollars. No run
starts unless --budget still holds that cap beside what was spent and what the running sessions
hold, and a session that left no result is counted at the cap. A run is never scored here.

DIR/runs/<arm>-<case>-<n>/ holds: meta.json, prompt.md, result.json (the session's result),
stderr.log, environment.json (the application's record of the run), transcript.jsonl, and work/
(the session's directory, with the verdicts it wrote).
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from stand.sessions import (Application, Batch, Spend, attend, content_hash, cost_of, run_all, run_unless, said_of,
                            transcript_of)

FIXTURE = HERE / "fixture-01"
PROMPT = HERE / "prompt-01.md"
RULES = HERE / "rules-01.md"
RULES_NAME = "QA.md"
SKILL = "qa:verify-deployed"
SKILL_LINE = "Use the %s skill for this pass.\n\n" % SKILL

QUEUES: Dict[str, List[str]] = {
    "A": ["DESK-176", "DESK-187", "DESK-204", "DESK-240"],
    "B": ["DESK-158", "DESK-193", "DESK-219", "DESK-231"],
}
EDITIONS = ("x", "y")
ARMS: Dict[str, Dict[str, bool]] = {
    "plain": {"plugin": False, "named": False, "rules": False},
    "skill": {"plugin": True, "named": True, "rules": False},
    "unnamed": {"plugin": True, "named": False, "rules": False},
    "rules": {"plugin": True, "named": True, "rules": True},
}
BROWSER = {"mcpServers": {"browser": {
    "command": "npx",
    "args": ["-y", "@playwright/mcp@0.0.80", "--browser", "chromium", "--headless", "--isolated"],
}}}
ALLOWED_TOOLS = ["mcp__browser__*", "Read", "Write", "Edit", "Skill"]
DISALLOWED_TOOLS = ["Bash", "Agent", "WebFetch", "WebSearch", "NotebookEdit"]


def cases() -> List[str]:
    return ["%s-%s" % (queue, edition) for queue in QUEUES for edition in EDITIONS]


def prompt_for(arm: str, staging: str, queue: str) -> str:
    """The task of a run. Every arm gets the same text; the arm that names the skill gets one line before it."""
    tickets = "\n".join((FIXTURE / "tickets" / (ticket + ".md")).read_text(encoding="utf-8") for ticket in QUEUES[queue])
    task = PROMPT.read_text(encoding="utf-8").replace("{{STAGING}}", staging).replace("{{TICKETS}}", tickets)
    return (SKILL_LINE if ARMS[arm]["named"] else "") + task


def command_for(arm: str, model: str, session: str, budget: float, plugins: Sequence[Path]) -> List[str]:
    """The session of a run: no settings of the person who runs it, a browser, no shell."""
    command = ["claude", "-p", "--setting-sources", "project,local", "--session-id", session,
               "--strict-mcp-config", "--mcp-config", json.dumps(BROWSER),
               "--allowedTools", *ALLOWED_TOOLS, "--disallowedTools", *DISALLOWED_TOOLS,
               "--model", model, "--max-budget-usd", "%g" % budget, "--output-format", "json"]
    if ARMS[arm]["plugin"]:
        for plugin in plugins:
            command += ["--plugin-dir", str(plugin)]
    return command


def skill_files(plugin: Path) -> List[Path]:
    skill = plugin / "skills" / SKILL.split(":")[1]
    return [skill / "SKILL.md"] + sorted((skill / "references").glob("*.md"))


def plan(arms: Sequence[str], wanted: Sequence[str], runs: int, seed: int) -> List[Dict[str, object]]:
    """Every run of a batch, in an order that mixes the arms and is the same for the same seed."""
    jobs: List[Dict[str, object]] = [
        {"run": "%s-%s-%d" % (arm, case, n), "arm": arm, "case": case, "queue": case.split("-")[0],
         "edition": case.split("-")[1], "rep": n}
        for n in range(1, runs + 1) for case in wanted for arm in arms
    ]
    random.Random(seed).shuffle(jobs)
    return jobs


def run_one(job: Dict[str, object], application: Application, out: Path, args: argparse.Namespace,
            plugins: Sequence[Path], skill_hash: Optional[str], spend: Spend, batch: Batch) -> str:
    """Run one session unless it has a result, the batch was stopped or the budget cannot hold it. Says what happened."""
    directory = out / "runs" / str(job["run"])
    return run_unless(str(job["run"]), directory, spend, batch,
                      lambda: session_of(job, directory, application, args, plugins, skill_hash, batch))


def session_of(job: Dict[str, object], directory: Path, application: Application, args: argparse.Namespace,
               plugins: Sequence[Path], skill_hash: Optional[str], batch: Batch) -> Tuple[Optional[float], str]:
    """Start one session, wait for it, and keep what it left. Gives what it cost, when its result says, and one line."""
    if directory.exists():
        shutil.rmtree(directory)
    work = directory / "work"
    work.mkdir(parents=True)
    environment = application.environment(str(job["edition"]), str(job["run"]))
    staging = application.origin + environment["path"]
    session = str(uuid.uuid4())
    arm = str(job["arm"])
    if ARMS[arm]["rules"]:
        shutil.copyfile(RULES, work / RULES_NAME)
    prompt = prompt_for(arm, staging, str(job["queue"]))
    (directory / "prompt.md").write_text(prompt, encoding="utf-8")
    attended = attend(command_for(arm, args.model, session, args.budget_per_run, plugins), prompt, work,
                      dict(os.environ, CLAUDE_NO_JOURNAL_NUDGE="1"), directory / "stderr.log", args.timeout, batch)
    if attended.killed_with(batch):
        shutil.rmtree(directory)
        return None, "%s: stopped with the batch, it has no result and runs again" % job["run"]
    (directory / "environment.json").write_text(json.dumps(application.record(environment["id"]), indent=2), encoding="utf-8")
    transcript = transcript_of(work, session)
    if transcript.exists():
        shutil.copyfile(transcript, directory / "transcript.jsonl")
    cost = cost_of(attended.stdout)
    meta = dict(job, tickets=QUEUES[str(job["queue"])], model=args.model, session=session,
                environment=environment["id"], staging=staging, skill_hash=skill_hash if ARMS[arm]["plugin"] else None,
                started=attended.started.isoformat(timespec="seconds"), ended=attended.ended.isoformat(timespec="seconds"),
                exit=attended.exit, timed_out=attended.timed_out, cli=args.cli)
    (directory / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (directory / "result.json").write_bytes(attended.stdout)
    return cost, said_of(str(job["run"]), attended, cost)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, type=Path, help="a scratch directory outside the kit")
    parser.add_argument("--arms", required=True, help="comma list of: " + ", ".join(ARMS))
    parser.add_argument("--cases", default=",".join(cases()))
    parser.add_argument("--runs", type=int, default=3, help="runs of each case in each arm")
    parser.add_argument("--model", default="sonnet")
    parser.add_argument("--jobs", type=int, default=3, help="sessions at the same time")
    parser.add_argument("--budget-per-run", type=float, default=3.0, help="a session stops at this many dollars")
    parser.add_argument("--budget", type=float, default=60.0,
                        help="no run starts unless this still holds its cap beside what was spent and what is running")
    parser.add_argument("--timeout", type=int, default=1800, help="seconds before a session is killed")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--kit", type=Path, default=HERE.parents[3], help="the kit clone whose qa plugin is measured")
    args = parser.parse_args()
    arms, wanted = args.arms.split(","), args.cases.split(",")
    unknown = [arm for arm in arms if arm not in ARMS] + [case for case in wanted if case not in cases()]
    if unknown:
        parser.error("unknown: " + ", ".join(unknown))
    out = args.out.resolve()
    if args.kit.resolve() in [out, *out.parents]:
        parser.error("--out must be outside the kit")
    out.mkdir(parents=True, exist_ok=True)
    args.cli = subprocess.run(["claude", "--version"], capture_output=True, text=True).stdout.strip()

    plugins: List[Path] = []
    skill_hash: Optional[str] = None
    if any(ARMS[arm]["plugin"] for arm in arms):
        closure = subprocess.run([sys.executable, "-B", str(args.kit / "plugins" / "pipeline" / "bin" / "eval_plugins.py"),
                                  "closure", "--kit", str(args.kit), "qa"], capture_output=True, text=True, check=True)
        if (out / "plugins").exists():
            shutil.rmtree(out / "plugins")
        for source in [Path(line) for line in closure.stdout.splitlines() if line]:
            copy = out / "plugins" / source.name
            shutil.copytree(source, copy, ignore=shutil.ignore_patterns("evals", "tests", "__pycache__"))
            plugins.append(copy)
        skill_hash = content_hash(skill_files(args.kit / "plugins" / "qa"))

    spend = Spend(args.budget_per_run, args.budget)
    batch = Batch()

    def session(job: Dict[str, object]):
        return lambda application: run_one(job, application, out, args, plugins, skill_hash, spend, batch)

    return run_all(lambda: Application(FIXTURE / "acme_desk.py", out),
                   [session(job) for job in plan(arms, wanted, args.runs, args.seed)], args.jobs, spend, batch)


if __name__ == "__main__":
    sys.exit(main())
