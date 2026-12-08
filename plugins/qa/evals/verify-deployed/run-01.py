#!/usr/bin/env python3
"""Runs the verify-deployed eval on fixture-01 and keeps what each run left, for verify-01.py to score.

Usage: run-01.py --out DIR --arms plain,skill[,NAME...] [--arm-dir DIR] [--cases A-x,A-y,B-x,B-y] [--runs 3]
                 [--model sonnet] [--jobs 3] [--budget-per-run 3] [--budget 60] [--timeout 1800] [--kit DIR]

A case is a queue of four tickets on one edition of the application. An arm is how the session is
started: "plain" loads no plugin, "skill" loads the qa plugin and the prompt names the skill,
"unnamed" loads the qa plugin and the prompt does not name it, and "rules" is "skill" with the
rules file of a project (rules-01.md) put in the session's directory as QA.md. Every other arm is a
file NAME.json in --arm-dir, which says what that session is given beside the task:

  says     one line about the arm, for the log
  plugins  plugins of the kit, by name; the runner adds their dependencies and loads copies of them
  line     a line put before the task
  shell    the commands the session may run, each as the word a command must start with; the task's
           sentence that the session has no shell names them instead. With none, the session has no
           shell and the task is the built-in arms' word for word

Every arm gets the same task.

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
from dataclasses import dataclass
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
ARM_FILE_KEYS = ("says", "plugins", "line", "shell")
NO_SHELL = "You have no shell."


@dataclass(frozen=True)
class FileArm:
    """An arm that a file describes: what its session is given beside the task."""

    name: str
    says: str
    plugins: Tuple[str, ...]
    line: str
    shell: Tuple[str, ...]


def texts(value: object, what: str) -> Tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
        raise ValueError("%s must be a list of texts" % what)
    return tuple(value)


def arm_from(name: str, data: object, kit: Path) -> FileArm:
    """An arm as its file describes it. A key the runner does not know, or a plugin the kit has not, is refused."""
    if name in ARMS:
        raise ValueError("%s is a built-in arm" % name)
    if not isinstance(data, dict):
        raise ValueError("an arm file holds one object")
    unknown = sorted(set(data) - set(ARM_FILE_KEYS))
    if unknown:
        raise ValueError("unknown: " + ", ".join(unknown))
    says, line = data.get("says"), data.get("line", "")
    if not isinstance(says, str) or not says.strip():
        raise ValueError("says must be a text")
    if not isinstance(line, str):
        raise ValueError("line must be a text")
    plugins, shell = texts(data.get("plugins", []), "plugins"), texts(data.get("shell", []), "shell")
    missing = [plugin for plugin in plugins if not (kit / "plugins" / plugin / ".claude-plugin" / "plugin.json").is_file()]
    if missing:
        raise ValueError("the kit has no plugin " + ", ".join(missing))
    return FileArm(name, says, plugins, line, shell)


def arms_of(names: Sequence[str], directory: Optional[Path], kit: Path) -> Dict[str, FileArm]:
    """The arms of a batch that come from files: every name that is not built in."""
    found: Dict[str, FileArm] = {}
    for name in names:
        if name in ARMS:
            continue
        file = (directory or Path()) / (name + ".json")
        if directory is None or not file.is_file():
            raise ValueError("no file for the arm %s: give --arm-dir with %s.json in it" % (name, name))
        try:
            found[name] = arm_from(name, json.loads(file.read_text(encoding="utf-8")), kit)
        except ValueError as error:
            raise ValueError("%s: %s" % (file, error))
    return found


def cases() -> List[str]:
    return ["%s-%s" % (queue, edition) for queue in QUEUES for edition in EDITIONS]


def prompt_for(arm: str, staging: str, queue: str, file_arm: Optional[FileArm] = None) -> str:
    """The task of a run. Every arm gets the same text; an arm that names the skill, or that has a line, gets it first."""
    tickets = "\n".join((FIXTURE / "tickets" / (ticket + ".md")).read_text(encoding="utf-8") for ticket in QUEUES[queue])
    task = PROMPT.read_text(encoding="utf-8").replace("{{STAGING}}", staging).replace("{{TICKETS}}", tickets)
    if file_arm is not None and file_arm.shell:
        task = task.replace(NO_SHELL, "Your shell runs these commands and no other: %s." % ", ".join(file_arm.shell))
    if file_arm is not None:
        return file_arm.line + task
    return (SKILL_LINE if ARMS[arm]["named"] else "") + task


def command_for(arm: str, model: str, session: str, budget: float, plugins: Sequence[Path],
                file_arm: Optional[FileArm] = None) -> List[str]:
    """The session of a run: no settings of the person who runs it, a browser, and a shell only for the commands its arm names."""
    shell = file_arm.shell if file_arm is not None else ()
    allowed = ALLOWED_TOOLS + ["Bash(%s:*)" % word for word in shell]
    disallowed = [tool for tool in DISALLOWED_TOOLS if not (shell and tool == "Bash")]
    command = ["claude", "-p", "--setting-sources", "project,local", "--session-id", session,
               "--strict-mcp-config", "--mcp-config", json.dumps(BROWSER),
               "--allowedTools", *allowed, "--disallowedTools", *disallowed,
               "--model", model, "--max-budget-usd", "%g" % budget, "--output-format", "json"]
    if file_arm.plugins if file_arm is not None else ARMS[arm]["plugin"]:
        for plugin in plugins:
            command += ["--plugin-dir", str(plugin)]
    return command


def skill_files(plugin: Path) -> List[Path]:
    skill = plugin / "skills" / SKILL.split(":")[1]
    return [skill / "SKILL.md"] + sorted((skill / "references").glob("*.md"))


def copies_of(kit: Path, named: Sequence[str], into: Path) -> Tuple[Path, ...]:
    """Copies of the named plugins and of every plugin they depend on, without their evals and tests."""
    closure = subprocess.run([sys.executable, "-B", str(kit / "plugins" / "pipeline" / "bin" / "eval_plugins.py"),
                              "closure", "--kit", str(kit), *named], capture_output=True, text=True, check=True)
    copies: List[Path] = []
    for source in [Path(line) for line in closure.stdout.splitlines() if line]:
        copy = into / source.name
        shutil.copytree(source, copy, ignore=shutil.ignore_patterns("evals", "tests", "__pycache__"))
        copies.append(copy)
    return tuple(copies)


def skill_hash_of(kit: Path, copies: Sequence[Path]) -> Optional[str]:
    """The hash of the skill, when the copies hold the plugin that has it."""
    return content_hash(skill_files(kit / "plugins" / "qa")) if any(copy.name == "qa" for copy in copies) else None


def files_of(directories: Sequence[Path]) -> List[Path]:
    """Every file under the directories, in one order."""
    return sorted(path for directory in directories for path in directory.rglob("*") if path.is_file())


def plan(arms: Sequence[str], wanted: Sequence[str], runs: int, seed: int) -> List[Dict[str, object]]:
    """Every run of a batch, in an order that mixes the arms and is the same for the same seed."""
    jobs: List[Dict[str, object]] = [
        {"run": "%s-%s-%d" % (arm, case, n), "arm": arm, "case": case, "queue": case.split("-")[0],
         "edition": case.split("-")[1], "rep": n}
        for n in range(1, runs + 1) for case in wanted for arm in arms
    ]
    random.Random(seed).shuffle(jobs)
    return jobs


@dataclass(frozen=True)
class Loaded:
    """What an arm loads: the copies of its plugins, the hash of the skill, and the hash of every file of the copies."""

    plugins: Tuple[Path, ...] = ()
    skill_hash: Optional[str] = None
    plugins_hash: Optional[str] = None


def run_one(job: Dict[str, object], application: Application, out: Path, args: argparse.Namespace,
            loaded: Loaded, file_arm: Optional[FileArm], spend: Spend, batch: Batch) -> str:
    """Run one session unless it has a result, the batch was stopped or the budget cannot hold it. Says what happened."""
    directory = out / "runs" / str(job["run"])
    return run_unless(str(job["run"]), directory, spend, batch,
                      lambda: session_of(job, directory, application, args, loaded, file_arm, batch))


def session_of(job: Dict[str, object], directory: Path, application: Application, args: argparse.Namespace,
               loaded: Loaded, file_arm: Optional[FileArm], batch: Batch) -> Tuple[Optional[float], str]:
    """Start one session, wait for it, and keep what it left. Gives what it cost, when its result says, and one line."""
    if directory.exists():
        shutil.rmtree(directory)
    work = directory / "work"
    work.mkdir(parents=True)
    environment = application.environment(str(job["edition"]), str(job["run"]))
    staging = application.origin + environment["path"]
    session = str(uuid.uuid4())
    arm = str(job["arm"])
    if file_arm is None and ARMS[arm]["rules"]:
        shutil.copyfile(RULES, work / RULES_NAME)
    prompt = prompt_for(arm, staging, str(job["queue"]), file_arm)
    (directory / "prompt.md").write_text(prompt, encoding="utf-8")
    attended = attend(command_for(arm, args.model, session, args.budget_per_run, loaded.plugins, file_arm), prompt, work,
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
                environment=environment["id"], staging=staging, skill_hash=loaded.skill_hash,
                started=attended.started.isoformat(timespec="seconds"), ended=attended.ended.isoformat(timespec="seconds"),
                exit=attended.exit, timed_out=attended.timed_out, cli=args.cli)
    if file_arm is not None:
        meta.update(says=file_arm.says, plugins=list(file_arm.plugins), plugins_hash=loaded.plugins_hash)
    (directory / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (directory / "result.json").write_bytes(attended.stdout)
    return cost, said_of(str(job["run"]), attended, cost)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, type=Path, help="a scratch directory outside the kit")
    parser.add_argument("--arms", required=True, help="comma list of: %s, or NAME of NAME.json in --arm-dir" % ", ".join(ARMS))
    parser.add_argument("--arm-dir", type=Path, help="the directory of the arm files")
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
    unknown = [case for case in wanted if case not in cases()]
    if unknown:
        parser.error("unknown: " + ", ".join(unknown))
    try:
        file_arms = arms_of(arms, args.arm_dir, args.kit)
    except ValueError as error:
        parser.error(str(error))
    out = args.out.resolve()
    if args.kit.resolve() in [out, *out.parents]:
        parser.error("--out must be outside the kit")
    out.mkdir(parents=True, exist_ok=True)
    args.cli = subprocess.run(["claude", "--version"], capture_output=True, text=True).stdout.strip()

    loads: Dict[str, Loaded] = {arm: Loaded() for arm in arms}
    if any(file_arms[arm].plugins if arm in file_arms else ARMS[arm]["plugin"] for arm in arms):
        if (out / "plugins").exists():
            shutil.rmtree(out / "plugins")
        built_in = copies_of(args.kit, ["qa"], out / "plugins")
        for arm in arms:
            if arm in file_arms and file_arms[arm].plugins:
                copies = copies_of(args.kit, file_arms[arm].plugins, out / "plugins" / ("arm-" + arm))
                loads[arm] = Loaded(copies, skill_hash_of(args.kit, copies), content_hash(files_of(copies)))
            elif arm not in file_arms and ARMS[arm]["plugin"]:
                loads[arm] = Loaded(built_in, skill_hash_of(args.kit, built_in))

    spend = Spend(args.budget_per_run, args.budget)
    batch = Batch()

    def session(job: Dict[str, object]):
        arm = str(job["arm"])
        return lambda application: run_one(job, application, out, args, loads[arm], file_arms.get(arm), spend, batch)

    return run_all(lambda: Application(FIXTURE / "acme_desk.py", out),
                   [session(job) for job in plan(arms, wanted, args.runs, args.seed)], args.jobs, spend, batch)


if __name__ == "__main__":
    sys.exit(main())
