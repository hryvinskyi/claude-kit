#!/usr/bin/env python3
"""Runs the exploratory-pass eval on fixture-01 and keeps what each run left, for verify-01.py to score.

Usage: run-01.py --out DIR --arms plain[,NAME...] [--arm-dir DIR] [--editions x,y] [--runs 2] [--model sonnet]
                 [--jobs 3] [--budget-per-run 3] [--budget 30] [--timeout 1800]

A case is one edition of the shop. An arm is how the session is started. "plain" is built in: a
headless browser, no shell, no plugin, the task alone. Every other arm is a file NAME.json in
--arm-dir, which says what that session is given beside the task:

  says     one line about the arm, for the log
  plugins  plugin directories to load; each is copied into the batch, and the copy is what is loaded
  skill    the skill that the session's listing must hold
  line     a line put before the task
  browser  false to leave the headless browser out (default true)
  shell    the commands the session may run, each as the words a command must start with
  path     directories put first on the session's PATH
  env      variables added to the session's environment
  links    names made in the session's directory, each a link to a path
  after    commands run when the session has ended, in the session's environment and directory
  strays   paths that a session must not add to; what is new under them after the batch is listed

In shell, env, links and after, {plugins} is the batch's copy of the arm's plugins, {work} is the
session's directory and {scratch} is a short temporary directory that lasts as long as the run.

Every session gets the same task and the same bare environment: the home directory, a PATH of the
system's own directories with node, and nothing else of the person who runs the batch. The runner
starts the shop once and gives every run an environment of its own. A run directory that already
holds a result is left alone, so a stopped batch is finished by the same command. A batch that is
interrupted or told to end kills its running sessions, keeps no result of them, starts no other, and
exits with 130. A session stops at --budget-per-run dollars, and no run starts unless --budget still
holds that cap beside what was spent and what the running sessions hold. A run is never scored here.

DIR/runs/<arm>-<edition>-<n>/ holds: meta.json, prompt.md, result.json (the session's result),
stderr.log, after.log, environment.json (the shop's record of the run), transcript.jsonl, and work/
(the session's directory, with the findings it wrote).
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from stand.sessions import (Application, Batch, Spend, attend, content_hash, cost_of, run_all, run_unless, said_of,
                            transcript_of)

SHOP = HERE / "fixture-01" / "acme_shop.py"
PROMPT = HERE / "prompt-01.md"
EDITIONS = ("x", "y")
BROWSER = {"mcpServers": {"browser": {
    "command": "npx",
    "args": ["-y", "@playwright/mcp@0.0.80", "--browser", "chromium", "--headless", "--isolated"],
}}}
NO_SERVER: Dict[str, Dict[str, object]] = {"mcpServers": {}}
FILE_TOOLS = ["Read", "Write", "Edit", "Skill"]
NEVER = ["Agent", "WebFetch", "WebSearch", "NotebookEdit"]
KEPT_FROM_THE_RUNNER = ("HOME", "USER", "LOGNAME", "TMPDIR", "LANG", "CLAUDE_CONFIG_DIR")
SYSTEM_PATH = ["/usr/bin", "/bin", "/usr/sbin", "/sbin"]
ON_THE_PATH = ("node", "npx")
AFTER_SECONDS = 60


@dataclass
class Arm:
    """How a session is started, beside the task."""

    name: str
    says: str = "the task alone"
    plugins: List[Path] = field(default_factory=list)
    skill: Optional[str] = None
    line: str = ""
    browser: bool = True
    shell: List[str] = field(default_factory=list)
    path: List[str] = field(default_factory=list)
    env: Dict[str, str] = field(default_factory=dict)
    links: Dict[str, str] = field(default_factory=dict)
    after: List[List[str]] = field(default_factory=list)
    strays: List[str] = field(default_factory=list)


def texts(value: object, what: str) -> List[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError("%s must be a list of texts" % what)
    return list(value)


def text_map(value: object, what: str) -> Dict[str, str]:
    if not isinstance(value, dict) or not all(isinstance(item, str) for item in value.values()):
        raise ValueError("%s must map names to texts" % what)
    return {str(name): item for name, item in value.items()}


def arm_from(name: str, data: object) -> Arm:
    """An arm as its file describes it. A key the runner does not know is refused, so that a misspelt one is not ignored."""
    if not isinstance(data, dict):
        raise ValueError("an arm file holds one object")
    known = {"says", "plugins", "skill", "line", "browser", "shell", "path", "env", "links", "after", "strays"}
    unknown = sorted(set(data) - known)
    if unknown:
        raise ValueError("unknown: " + ", ".join(unknown))
    arm = Arm(name)
    for key in ("says", "line"):
        if key in data:
            if not isinstance(data[key], str):
                raise ValueError("%s must be a text" % key)
            setattr(arm, key, data[key])
    if data.get("skill") is not None:
        arm.skill = str(data["skill"])
    if "browser" in data:
        if not isinstance(data["browser"], bool):
            raise ValueError("browser must be true or false")
        arm.browser = data["browser"]
    arm.plugins = [Path(os.path.expanduser(item)) for item in texts(data.get("plugins", []), "plugins")]
    for key in ("shell", "path", "strays"):
        setattr(arm, key, texts(data.get(key, []), key))
    for key in ("env", "links"):
        setattr(arm, key, text_map(data.get(key, {}), key))
    after = data.get("after", [])
    if not isinstance(after, list):
        raise ValueError("after must be a list of commands")
    arm.after = [texts(command, "a command of after") for command in after]
    missing = [str(plugin) for plugin in arm.plugins if not plugin.is_dir()]
    if missing:
        raise ValueError("no such plugin directory: " + ", ".join(missing))
    return arm


def arms_of(names: Sequence[str], directory: Optional[Path]) -> List[Arm]:
    """The arms of a batch: "plain" as it is built in, every other from its file."""
    arms: List[Arm] = []
    for name in names:
        if name == "plain":
            arms.append(Arm("plain"))
            continue
        file = (directory or Path()) / (name + ".json")
        if directory is None or not file.is_file():
            raise ValueError("no file for the arm %s: give --arm-dir with %s.json in it" % (name, name))
        try:
            arms.append(arm_from(name, json.loads(file.read_text(encoding="utf-8"))))
        except ValueError as error:
            raise ValueError("%s: %s" % (file, error))
    return arms


def placed(text: str, places: Mapping[str, Path]) -> str:
    """A text of an arm file with each of its placeholders filled in."""
    for name, path in places.items():
        text = text.replace("{%s}" % name, str(path))
    return text


def prompt_for(arm: Arm, shop: str) -> str:
    """The task of a run. Every arm gets the same text; an arm with a line of its own gets that line before it."""
    task = PROMPT.read_text(encoding="utf-8").replace("{{SHOP}}", shop)
    return (arm.line + "\n\n" if arm.line else "") + task


def command_for(claude: str, arm: Arm, model: str, session: str, budget: float, plugins: Sequence[Path],
                places: Mapping[str, Path]) -> List[str]:
    """The session of a run: no settings of the person who runs it, and only the tools its arm names."""
    allowed = FILE_TOOLS + (["mcp__browser__*"] if arm.browser else [])
    allowed += ["Bash(%s:*)" % placed(start, places) for start in arm.shell]
    command = [claude, "-p", "--setting-sources", "project,local", "--session-id", session,
               "--strict-mcp-config", "--mcp-config", json.dumps(BROWSER if arm.browser else NO_SERVER),
               "--allowedTools", *allowed, "--disallowedTools", *NEVER, *([] if arm.shell else ["Bash"]),
               "--model", model, "--max-budget-usd", "%g" % budget, "--output-format", "json"]
    for plugin in plugins:
        command += ["--plugin-dir", str(plugin)]
    return command


def environment_for(arm: Arm, tools: Path, home_of_shell: Path, places: Mapping[str, Path]) -> Dict[str, str]:
    """What a session's process inherits: the same bare environment for every arm, and what its arm adds."""
    environment = {name: os.environ[name] for name in KEPT_FROM_THE_RUNNER if name in os.environ}
    environment.update(SHELL=os.environ.get("SHELL", "/bin/sh"), TERM="dumb", ZDOTDIR=str(home_of_shell),
                       CLAUDE_NO_JOURNAL_NUDGE="1",
                       PATH=os.pathsep.join([placed(item, places) for item in arm.path] + [str(tools)] + SYSTEM_PATH))
    environment.update({name: placed(value, places) for name, value in arm.env.items()})
    return environment


def files_under(directories: Sequence[Path]) -> List[Path]:
    return sorted(file for directory in directories for file in directory.rglob("*") if file.is_file())


def plan(arms: Sequence[str], editions: Sequence[str], runs: int, seed: int) -> List[Dict[str, object]]:
    """Every run of a batch. Each round holds every arm on every edition once, in an order of its own, so a batch
    that stops early has run its arms the same number of times, give or take one round."""
    chooser = random.Random(seed)
    jobs: List[Dict[str, object]] = []
    for n in range(1, runs + 1):
        a_round: List[Dict[str, object]] = [{"run": "%s-%s-%d" % (arm, edition, n), "arm": arm, "edition": edition, "rep": n}
                                           for edition in editions for arm in arms]
        chooser.shuffle(a_round)
        jobs += a_round
    return jobs


def new_under(paths: Sequence[str]) -> Dict[str, List[str]]:
    """What lies directly under each of the paths now."""
    found: Dict[str, List[str]] = {}
    for path in paths:
        directory = Path(os.path.expanduser(path))
        found[path] = sorted(entry.name for entry in directory.iterdir()) if directory.is_dir() else []
    return found


@dataclass
class Stand:
    """What every run of a batch shares."""

    out: Path
    claude: str
    tools: Path
    home_of_shell: Path
    model: str
    budget_per_run: float
    timeout: float
    cli: str
    plugins: Dict[str, List[Path]]
    hashes: Dict[str, Optional[str]]


def session_of(job: Dict[str, object], arm: Arm, directory: Path, application: Application, stand: Stand,
               batch: Batch) -> Tuple[Optional[float], str]:
    """Start one session, wait for it, and keep what it left. Gives what it cost, when its result says, and one line."""
    if directory.exists():
        shutil.rmtree(directory)
    work = directory / "work"
    work.mkdir(parents=True)
    scratch = Path(tempfile.mkdtemp(prefix="ep-"))
    places = {"plugins": stand.out / "plugins" / arm.name, "work": work, "scratch": scratch}
    try:
        for name, target in arm.links.items():
            (work / name).symlink_to(placed(os.path.expanduser(target), places))
        made = application.environment(str(job["edition"]), str(job["run"]))
        shop = application.origin + made["path"]
        session = str(uuid.uuid4())
        prompt = prompt_for(arm, shop)
        (directory / "prompt.md").write_text(prompt, encoding="utf-8")
        environment = environment_for(arm, stand.tools, stand.home_of_shell, places)
        command = command_for(stand.claude, arm, stand.model, session, stand.budget_per_run, stand.plugins[arm.name], places)
        attended = attend(command, prompt, work, environment, directory / "stderr.log", stand.timeout, batch)
        with open(directory / "after.log", "wb") as log:
            for after in arm.after:
                try:
                    subprocess.run([placed(word, places) for word in after], cwd=str(work), env=environment, stdout=log,
                                   stderr=subprocess.STDOUT, timeout=AFTER_SECONDS)
                except (OSError, subprocess.TimeoutExpired) as error:
                    log.write(("%s: %s\n" % (after[0], error)).encode("utf-8"))
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    if attended.killed_with(batch):
        shutil.rmtree(directory)
        return None, "%s: stopped with the batch, it has no result and runs again" % job["run"]
    (directory / "environment.json").write_text(json.dumps(application.record(made["id"]), indent=2), encoding="utf-8")
    transcript = transcript_of(work, session)
    if transcript.exists():
        shutil.copyfile(transcript, directory / "transcript.jsonl")
    cost = cost_of(attended.stdout)
    meta = dict(job, model=stand.model, session=session, environment=made["id"], shop=shop, says=arm.says,
                skill=arm.skill, arm_hash=stand.hashes[arm.name], browser=arm.browser, shell=arm.shell,
                started=attended.started.isoformat(timespec="seconds"), ended=attended.ended.isoformat(timespec="seconds"),
                exit=attended.exit, timed_out=attended.timed_out, cli=stand.cli)
    (directory / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (directory / "result.json").write_bytes(attended.stdout)
    return cost, said_of(str(job["run"]), attended, cost)


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--out", required=True, type=Path, help="a scratch directory outside the kit")
    parser.add_argument("--arms", required=True, help="comma list: plain, and the names of files in --arm-dir")
    parser.add_argument("--arm-dir", type=Path, help="where NAME.json describes each arm other than plain")
    parser.add_argument("--editions", default=",".join(EDITIONS))
    parser.add_argument("--runs", type=int, default=2, help="runs of each edition in each arm")
    parser.add_argument("--model", default="sonnet")
    parser.add_argument("--jobs", type=int, default=3, help="sessions at the same time")
    parser.add_argument("--budget-per-run", type=float, default=3.0, help="a session stops at this many dollars")
    parser.add_argument("--budget", type=float, default=30.0,
                        help="no run starts unless this still holds its cap beside what was spent and what is running")
    parser.add_argument("--timeout", type=int, default=1800, help="seconds before a session is killed")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    editions = args.editions.split(",")
    unknown = [edition for edition in editions if edition not in EDITIONS]
    if unknown:
        parser.error("unknown: " + ", ".join(unknown))
    try:
        arms = arms_of(args.arms.split(","), args.arm_dir)
    except ValueError as error:
        parser.error(str(error))
    out = args.out.resolve()
    if HERE.parents[3] in [out, *out.parents]:
        parser.error("--out must be outside the kit")
    claude = shutil.which("claude")
    absent = [name for name in ON_THE_PATH if shutil.which(name) is None] + ([] if claude else ["claude"])
    if absent or claude is None:
        parser.error("not on the PATH: " + ", ".join(absent))
    out.mkdir(parents=True, exist_ok=True)

    tools, home_of_shell = out / "bin", out / "shell"
    for directory in (tools, home_of_shell, out / "plugins"):
        if directory.exists():
            shutil.rmtree(directory)
        directory.mkdir()
    for name in ON_THE_PATH:
        (tools / name).symlink_to(str(shutil.which(name)))
    plugins: Dict[str, List[Path]] = {}
    hashes: Dict[str, Optional[str]] = {}
    for arm in arms:
        plugins[arm.name] = []
        for source in arm.plugins:
            copy = out / "plugins" / arm.name / source.name
            shutil.copytree(source, copy, ignore=shutil.ignore_patterns("__pycache__", "node_modules"))
            plugins[arm.name].append(copy)
        hashes[arm.name] = content_hash(files_under(plugins[arm.name])) if plugins[arm.name] else None

    stand = Stand(out, claude, tools, home_of_shell, args.model, args.budget_per_run, args.timeout,
                  subprocess.run([claude, "--version"], capture_output=True, text=True).stdout.strip(), plugins, hashes)
    by_name = {arm.name: arm for arm in arms}
    watched = sorted({path for arm in arms for path in arm.strays})
    before = new_under(watched)
    spend = Spend(args.budget_per_run, args.budget)
    batch = Batch()

    def session(job: Dict[str, object]):
        directory = out / "runs" / str(job["run"])
        arm = by_name[str(job["arm"])]
        return lambda application: run_unless(str(job["run"]), directory, spend, batch,
                                              lambda: session_of(job, arm, directory, application, stand, batch))

    code = run_all(lambda: Application(SHOP, out), [session(job) for job in plan(list(by_name), editions, args.runs, args.seed)],
                   args.jobs, spend, batch)
    after = new_under(watched)
    strays = {path: [name for name in after[path] if name not in before[path]] for path in watched}
    (out / "strays.json").write_text(json.dumps(strays, indent=2), encoding="utf-8")
    for path, names in strays.items():
        if names:
            print("new under %s: %s" % (path, ", ".join(names)))
    return code


if __name__ == "__main__":
    sys.exit(main())
