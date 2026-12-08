"""How a batch of headless sessions is run: the application they visit, the money they may spend, and their stop."""
from __future__ import annotations

import concurrent.futures
import datetime
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Mapping, Optional, Sequence, Set, Tuple

STOPPED = 130


def content_hash(files: Sequence[Path]) -> str:
    """What `cat FILES | git hash-object --stdin | cut -c1-7` prints."""
    data = b"".join(path.read_bytes() for path in files)
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()[:7]


def transcript_of(directory: Path, session: str) -> Path:
    """The file a `claude -p --session-id` session started in DIRECTORY writes."""
    config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    return config / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(directory.resolve())) / (session + ".jsonl")


def under(pid: int) -> List[int]:
    """Every process started under one, at any depth, as the process table has it now."""
    found: List[int] = []
    waiting = [pid]
    while waiting:
        listed = subprocess.run(["pgrep", "-P", str(waiting.pop())], capture_output=True, text=True).stdout.split()
        for child in (int(text) for text in listed):
            if child not in found:
                found.append(child)
                waiting.append(child)
    return found


def end(process: "subprocess.Popen[bytes]") -> None:
    """Kill a session: its process group and every process under it.

    Neither list is enough alone. A browser is started in a process group of its own and stays under the
    session. A background job of a shell that has ended stays in the session's group and is under nothing.
    """
    started = under(process.pid)
    for kill, target in [(os.killpg, process.pid)] + [(os.kill, pid) for pid in started]:
        try:
            kill(target, signal.SIGKILL)
        except ProcessLookupError:
            pass


class Batch:
    """The sessions of a batch that are running, so that a stop of the batch reaches each of them."""

    def __init__(self) -> None:
        self.stopped = threading.Event()
        self._running: Set["subprocess.Popen[bytes]"] = set()
        # Re-entrant: a second signal can ask for the stop while the first one is being served on the same thread.
        self._lock = threading.RLock()

    def started(self, process: "subprocess.Popen[bytes]") -> None:
        with self._lock:
            self._running.add(process)
        if self.stopped.is_set():
            end(process)

    def ended(self, process: "subprocess.Popen[bytes]") -> None:
        with self._lock:
            self._running.discard(process)

    def stop(self) -> None:
        self.stopped.set()
        with self._lock:
            running = list(self._running)
        for process in running:
            end(process)


class Spend:
    """What a batch has spent and what its running sessions may still spend.

    A run holds the cap of a run from its start to its end, so the batch never goes past its budget. A
    session that left no result is counted at that cap, because nothing says what it cost.
    """

    def __init__(self, cap: float, budget: float) -> None:
        self.cap, self.budget = cap, budget
        self._costs: List[float] = []
        self._held = 0
        self._unknown = 0
        self._lock = threading.Lock()

    def hold(self) -> bool:
        """Take the cap of one run out of what is left. False when the batch cannot afford it."""
        with self._lock:
            if sum(self._costs) + (self._held + 1) * self.cap > self.budget:
                return False
            self._held += 1
            return True

    def settle(self, cost: Optional[float]) -> None:
        """Give the held cap back and count what the session cost."""
        with self._lock:
            self._held -= 1
            self._costs.append(self.cap if cost is None else cost)
            self._unknown += cost is None

    def said(self) -> str:
        with self._lock:
            line = "spent $%.2f in %d sessions" % (sum(self._costs), len(self._costs))
            if self._unknown:
                line += ", %d of them counted at $%.2f because they left no result" % (self._unknown, self.cap)
            return line


def cost_of(stdout: bytes) -> Optional[float]:
    """What a session's result says the session cost. None when it left no result that says."""
    try:
        return float(json.loads(stdout.decode("utf-8"))["total_cost_usd"])
    except (ValueError, AttributeError, KeyError, TypeError):
        return None


class Application:
    """A fixture's application as one process, and its admin address."""

    def __init__(self, program: Path, out: Path) -> None:
        ready = out / "application.json"
        if ready.exists():
            ready.unlink()
        # A process group of its own: the terminal's interrupt reaches the runner alone, and the runner ends this last.
        self.process = subprocess.Popen([sys.executable, "-B", str(program), "--ready-file", str(ready)],
                                        stderr=subprocess.DEVNULL, start_new_session=True)
        deadline = time.monotonic() + 15
        while not ready.exists() or not ready.read_text(encoding="utf-8"):
            if time.monotonic() > deadline or self.process.poll() is not None:
                raise SystemExit("the application did not start")
            time.sleep(0.05)
        started = json.loads(ready.read_text(encoding="utf-8"))
        ready.unlink()
        self.origin = "http://127.0.0.1:%d" % started["port"]
        self.admin = "%s/__admin/%s/" % (self.origin, started["token"])

    def environment(self, edition: str, label: str) -> Dict[str, str]:
        data = urllib.parse.urlencode({"edition": edition, "label": label}).encode()
        with urllib.request.urlopen(self.admin + "environments", data=data, timeout=10) as response:
            made: Dict[str, str] = json.loads(response.read().decode())
        return made

    def record(self, environment: str) -> Dict[str, object]:
        with urllib.request.urlopen(self.admin + "dump", timeout=10) as response:
            everything: List[Dict[str, object]] = json.loads(response.read().decode())["environments"]
        return next(env for env in everything if env["id"] == environment)

    def stop(self) -> None:
        self.process.terminate()
        self.process.wait(timeout=10)


@dataclass
class Attended:
    """What one session process left: what it printed, how it ended, and when."""

    stdout: bytes
    exit: Optional[int]
    timed_out: bool
    started: datetime.datetime
    ended: datetime.datetime

    def killed_with(self, batch: Batch) -> bool:
        """The session was killed by a stop of its batch, and not by its own time limit."""
        return batch.stopped.is_set() and not self.timed_out and self.exit == -signal.SIGKILL

    @property
    def seconds(self) -> float:
        return (self.ended - self.started).total_seconds()


def attend(command: Sequence[str], prompt: str, directory: Path, environment: Mapping[str, str], stderr: Path,
           timeout: float, batch: Batch) -> Attended:
    """Start one session in DIRECTORY, give it its prompt, and wait for it no longer than TIMEOUT seconds."""
    started = datetime.datetime.now(datetime.timezone.utc)
    timed_out = False
    with open(stderr, "wb") as errors:
        # A process group of its own: the kill of a session takes that group and nothing of the runner's.
        process = subprocess.Popen(list(command), cwd=str(directory), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=errors, env=dict(environment), start_new_session=True)
        batch.started(process)
        try:
            stdout, _ = process.communicate(prompt.encode("utf-8"), timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            end(process)
            stdout, _ = process.communicate()
        finally:
            batch.ended(process)
    return Attended(stdout, process.returncode, timed_out, started, datetime.datetime.now(datetime.timezone.utc))


def said_of(run: str, attended: Attended, cost: Optional[float]) -> str:
    """The line a runner prints for a session that ran."""
    return "%s: exit %s, %d s, %s%s" % (run, attended.exit, attended.seconds,
                                        "no result says what it cost" if cost is None else "$%.2f" % cost,
                                        ", timed out" if attended.timed_out else "")


def run_unless(run: str, directory: Path, spend: Spend, batch: Batch,
               session: Callable[[], Tuple[Optional[float], str]]) -> str:
    """Run one session unless it has a result, the batch was stopped or the budget cannot hold it. Says what happened."""
    if (directory / "result.json").exists():
        return "%s: kept, it has a result" % run
    if batch.stopped.is_set():
        return "%s: not started, the batch was stopped" % run
    if not spend.hold():
        return "%s: not started, the batch's budget is spent" % run
    cost: Optional[float] = None
    try:
        cost, said = session()
    finally:
        spend.settle(cost)
    return said


def run_all(start: Callable[[], Application], runs: Sequence[Callable[[Application], str]], jobs: int, spend: Spend,
            batch: Batch) -> int:
    """Run a batch: its application, its sessions JOBS at a time, and its stop. Gives the exit code of the runner."""
    # Before the application starts: a stop asked for while it starts still ends it below.
    for asked in (signal.SIGINT, signal.SIGTERM):
        signal.signal(asked, lambda *_: batch.stop())
    application = start()
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
            futures = [pool.submit(run, application) for run in runs]
            for future in concurrent.futures.as_completed(futures):
                print(future.result(), flush=True)
    finally:
        application.stop()
    print(spend.said())
    return STOPPED if batch.stopped.is_set() else 0
