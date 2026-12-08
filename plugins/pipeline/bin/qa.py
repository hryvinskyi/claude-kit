"""qa.py — whether the files of a QA pass hold up, before a verdict of it is posted.

Usage:
    pipeline-qa check <dir> [--repo DIR] [--json]

<dir> is the directory of one QA pass, as `/pipeline:qa` leaves it:

    pass.json              what the pass ran on, its tickets, and what it made there
    verdicts/<ticket>.md   one file for each ticket: the text that is posted on the ticket
    findings.json          optional: what the look around the tickets found

pass.json is one object:

    {
      "environment": "staging",
      "build": "2.4.0",
      "revision": "4f1c2aa",
      "tickets": [
        {"id": "DESK-176", "promises": ["A value from 7 to 3650 is stored.", "The nightly cleanup reads it."],
         "fix": "2.4.0", "in_build": true},
        {"id": "DESK-240", "promises": ["The page shows the whole address."],
         "fix": "2.4.1", "commits": ["9b1d7e0"], "in_build": false}
      ],
      "made": [
        {"what": "workspace qa-DESK-176", "state": "removed"},
        {"what": "request \"Late parcel\" in qa-DESK-176", "state": "kept", "why": "the product deletes no request"}
      ]
    }

`build` is what the environment shows of itself. `revision` is the commit it runs, when the project
maps a build to one. A ticket's `promises` are what it says a person will see, one sentence each, in
the order of the ticket. `fix` is the build that the ticket names for its fix and `commits` are the
fix's commits; either may be left out. `in_build` says whether the fix is in the environment's
build: true, false, or null when nothing says which build holds it. `made` has a row for each thing
the pass created on the environment: its `state` is `made` while the thing is there, then `removed`,
or `kept` with `why`.

A verdict file:

    VERDICT: PASS
    Build: 2.4.0

    1. holds: the field shows 30 after Save, and after the page is opened again.
    2. not checked: the nightly cleanup. Nothing on staging shows a run of it.

Its first line with text is `VERDICT:` and one of PASS, FAIL and BLOCKED. A line `Build:` names the
build of the pass. Each promise has one line: its number, then `holds`, `fails` or `not checked`,
then what the product showed or why nobody could look. A ticket whose fix is not in the build has
no promise lines. Anything else in the file is free text.

`check` reports every place where these files do not hold up:

    word      a first line that is not `VERDICT:` and one word of the three
    missing   a ticket with no verdict file, or a verdict file of no ticket
    build     a verdict with no `Build:` line, or with another build than the pass's
    fix       a verdict other than BLOCKED for a fix that is not in the build; `in_build` against
              what the two builds say when both are dotted numbers (2.4.0, 2026.12.4), or against
              what git says when the pass names a revision and the fix's commits
    promises  a promise with no line or with two, a line for a promise the ticket does not have,
              a line that says nothing after its state, and a word that its own lines contradict:
              PASS with a promise that fails or with none that holds, FAIL with none that fails,
              BLOCKED with one that fails or with none that is not checked
    secret    a line of a verdict or of a finding that copies what looks like a secret
    left      a thing the pass made that is neither removed nor kept with a reason, and a kept
              thing that no verdict names
    finding   an entry of findings.json without its page, title, steps, expected or actual

The secret rule knows these shapes and no others: an address that holds a long mixed run of letters
and digits where the address or its line speaks of a webhook, a hook, a callback, a token, a secret,
a key or a signature; an address with a login in it, or with a secret-named part in its query; a
login followed by a value; a word for a secret (password, token, key, cookie) followed within four
words by a value; an `Authorization` or `Cookie` header, a bearer token, a JSON web token, a private
key block. A value is eight or more characters with a letter and a digit. The rule is a net under
the rule of conduct, not the rule: it never prints the line, only where it is.

The check reads files. It cannot see what a pass did to data that other people use, or what it sent
out of the environment.

`--repo` is the checkout that holds the fix's commits (default: the directory the command runs in).
It is used only when the pass names a revision and a ticket names commits.

Exit status: 0 the files hold up; 1 `check` found a place where they do not; 2 the request is
unusable — no pass.json, one that is not the object above, a ticket id that cannot name a file, a
revision or a commit that git does not know there.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlsplit

WORDS = ("PASS", "FAIL", "BLOCKED")
STATES = ("holds", "fails", "not checked")
MADE_STATES = ("removed", "kept")
FINDING_FIELDS = ("page", "title", "steps", "expected", "actual")

EMPHASIS = re.compile(r"[*_`]")
WORD_LINE = re.compile(r"^[\s#>]*VERDICT:\s*(PASS|FAIL|BLOCKED)[\s.]*$")
BUILD_LINE = re.compile(r"^[\s#>-]*build:\s*(.+?)\s*$", re.I)
PROMISE_LINE = re.compile(r"^\s*(?:[-+]\s+)?(\d+)[.)]\s*(holds|fails|not checked)\b[\s:.,;—–-]*(.*)$", re.I)
TICKET_ID = re.compile(r"^[0-9A-Za-z#][0-9A-Za-z._#-]*$")
DOTTED = re.compile(r"^\d+(?:\.\d+)*$")
GIT_NAME = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._/@^~-]*$")

URL = re.compile(r"https?://[^\s<>\"'`]+", re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
LONG_RUN = re.compile(r"[0-9A-Za-z_-]{16,}")
CONNECTION = re.compile(r"web-?hooks?|\bhooks?\b|callback|token|secret|api[ _-]?key|signature|\bsigned\b", re.I)
QUERY_SECRET = re.compile(
    r"[?&](?:access_token|id_token|refresh_token|token|api_?key|key|client_secret|secret|signature|sig|password"
    r"|passwd|pwd|auth|session|sid)=([^&#\s]+)", re.I)
SECRET_WORD = re.compile(
    r"\b(?:pass(?:word|phrase|wd)|pwd|secret|token|api[ _-]?key|access[ _-]?key|private[ _-]?key|signing[ _-]?key"
    r"|session[ _-]?id|cookie|credential)s?\b", re.I)
LOGIN_THEN_VALUE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+\s*[/|:]\s*(\S+)")
SENTENCE_END = re.compile(r"[.!?](?:\s|$)")
MOMENT = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[T ][\d:.]+(?:Z|[+-]\d{2}:?\d{2})?)?$")
SHAPES = (
    (re.compile(r"\bauthorization\s*:\s*\S+", re.I), "an Authorization header"),
    (re.compile(r"\b(?:set-)?cookie\s*:\s*\S+=\S+", re.I), "a Cookie header"),
    (re.compile(r"\bbearer\s+[0-9A-Za-z._~+/=-]{16,}", re.I), "a bearer token"),
    (re.compile(r"\beyJ[\w-]{6,}\.[\w-]{6,}\.[\w-]{6,}"), "a JSON web token"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "a private key"),
)
WORDS_AFTER_A_SECRET_WORD = 4
STRIPPED_FROM_A_VALUE = "\"'`()[]{}<>,;:=*."


class PassError(Exception):
    """The request is unusable; the message says which file or value and what is wrong with it."""


@dataclass(frozen=True)
class Finding:
    """One place where the files of a pass do not hold up."""

    file: str
    line: Optional[int]
    rule: str
    says: str

    def text(self) -> str:
        where = self.file if self.line is None else "%s:%d" % (self.file, self.line)
        return "%s: %s [%s]" % (where, self.says, self.rule)


@dataclass(frozen=True)
class Ticket:
    """What pass.json says about one ticket."""

    id: str
    promises: Tuple[str, ...]
    fix: Optional[str]
    commits: Tuple[str, ...]
    in_build: Optional[bool]


@dataclass(frozen=True)
class Made:
    """One thing the pass created on the environment."""

    what: str
    state: str
    why: str


@dataclass(frozen=True)
class Pass:
    """pass.json, read."""

    environment: str
    build: str
    revision: Optional[str]
    tickets: Tuple[Ticket, ...]
    made: Tuple[Made, ...]


def text_of(value: Any, what: str, optional: bool = False) -> Optional[str]:
    """A string with text in it, or None for an optional value that is absent."""
    if value is None and optional:
        return None
    if not isinstance(value, str) or not value.strip():
        raise PassError("pass.json: %s must be text" % what)
    return value.strip()


def texts_of(value: Any, what: str) -> Tuple[str, ...]:
    """A list of strings with text in them; an absent list is empty."""
    if value is None:
        return ()
    if not isinstance(value, list):
        raise PassError("pass.json: %s must be a list" % what)
    return tuple(str(text_of(item, "each of %s" % what)) for item in value)


def ticket_of(data: Any, place: str) -> Ticket:
    if not isinstance(data, dict):
        raise PassError("pass.json: %s must be an object" % place)
    ticket = str(text_of(data.get("id"), "%s.id" % place))
    if not TICKET_ID.match(ticket):
        raise PassError("pass.json: the ticket id %r cannot name a verdict file" % ticket)
    if "in_build" not in data or not (data["in_build"] is None or isinstance(data["in_build"], bool)):
        raise PassError("pass.json: %s.in_build must be true, false or null" % place)
    commits = texts_of(data.get("commits"), "%s.commits" % place)
    for commit in commits:
        if not GIT_NAME.match(commit):
            raise PassError("pass.json: %r in %s.commits is not the name of a commit" % (commit, place))
    promises = texts_of(data.get("promises"), "%s.promises" % place)
    if not promises and data["in_build"] is not False:
        raise PassError("pass.json: %s.promises must hold what the ticket says a person will see" % place)
    return Ticket(ticket, promises, text_of(data.get("fix"), "%s.fix" % place, optional=True), commits, data["in_build"])


def made_of(data: Any, place: str) -> Made:
    if not isinstance(data, dict):
        raise PassError("pass.json: %s must be an object" % place)
    why = data.get("why")
    if why is not None and not isinstance(why, str):
        raise PassError("pass.json: %s.why must be text" % place)
    state = data.get("state")
    return Made(str(text_of(data.get("what"), "%s.what" % place)), state if isinstance(state, str) else "", (why or "").strip())


def read_pass(directory: Path) -> Pass:
    """pass.json of a pass directory, or PassError when it is not the object the check needs."""
    file = directory / "pass.json"
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except OSError as error:
        raise PassError("%s cannot be read: %s" % (file, error.strerror or error)) from error
    except ValueError as error:
        raise PassError("%s is not JSON: %s" % (file, error)) from error
    if not isinstance(data, dict):
        raise PassError("pass.json must be an object")
    listed = data.get("tickets")
    if not isinstance(listed, list) or not listed:
        raise PassError("pass.json: tickets must be a list with a ticket in it")
    tickets = tuple(ticket_of(item, "tickets[%d]" % index) for index, item in enumerate(listed))
    ids = [ticket.id for ticket in tickets]
    twice = sorted({ticket for ticket in ids if ids.count(ticket) > 1})
    if twice:
        raise PassError("pass.json: a ticket is listed twice: %s" % ", ".join(twice))
    made = data.get("made", [])
    if not isinstance(made, list):
        raise PassError("pass.json: made must be a list")
    revision = text_of(data.get("revision"), "revision", optional=True)
    if revision is not None and not GIT_NAME.match(revision):
        raise PassError("pass.json: revision %r is not the name of a commit" % revision)
    return Pass(str(text_of(data.get("environment"), "environment")), str(text_of(data.get("build"), "build")), revision,
                tickets, tuple(made_of(item, "made[%d]" % index) for index, item in enumerate(made)))


def git(repo: Path, *arguments: str) -> int:
    """The exit status of one git command in the checkout."""
    try:
        return subprocess.run(["git", "-C", str(repo), *arguments], capture_output=True, check=False).returncode
    except OSError as error:
        raise PassError("git cannot be run: %s" % (error.strerror or error)) from error


def in_revision(repo: Path, revision: str, commits: Sequence[str]) -> bool:
    """Whether every commit is an ancestor of the revision, as the checkout's history says."""
    if git(repo, "rev-parse", "--git-dir") != 0:
        raise PassError("%s is no git checkout: pass --repo with the one that holds the fix's commits" % repo)
    for name in (revision, *commits):
        if git(repo, "cat-file", "-e", name + "^{commit}") != 0:
            raise PassError("git does not know %s in %s: fetch it first" % (name, repo))
    return all(git(repo, "merge-base", "--is-ancestor", commit, revision) == 0 for commit in commits)


def numbers(build: str) -> Optional[Tuple[int, ...]]:
    """A build that is dotted numbers, as numbers; None for any other name of a build."""
    return tuple(int(part) for part in build.split(".")) if DOTTED.match(build) else None


def fix_findings(qa_pass: Pass, repo: Path) -> Tuple[List[Finding], List[str]]:
    """Where `in_build` does not agree with the builds or with git, and the tickets nothing was compared for."""
    findings: List[Finding] = []
    notes: List[str] = []
    for ticket in qa_pass.tickets:
        says: List[Tuple[bool, str]] = []
        fixed, running = numbers(ticket.fix or ""), numbers(qa_pass.build)
        if fixed is not None and running is not None:
            says.append((fixed <= running, "the fix is in build %s and the environment runs %s" % (ticket.fix, qa_pass.build)))
        if qa_pass.revision and ticket.commits:
            inside = in_revision(repo, qa_pass.revision, ticket.commits)
            says.append((inside, "git says that %s %s in %s" % (
                ", ".join(ticket.commits), "is" if inside else "is not all", qa_pass.revision)))
        for inside, why in says:
            if ticket.in_build is not inside:
                findings.append(Finding("pass.json", None, "fix", "%s: in_build is %s, but %s" % (
                    ticket.id, json.dumps(ticket.in_build), why)))
        if not says and ticket.in_build is None:
            notes.append("%s: nothing says which build holds its fix, so its verdict rests on no comparison" % ticket.id)
    return findings, notes


def plain(line: str) -> str:
    """A line with its Markdown emphasis taken out."""
    return EMPHASIS.sub("", line)


def word_of(lines: Sequence[str]) -> Optional[str]:
    """The verdict of a file: the one word after VERDICT on its first line with text."""
    for line in lines:
        if line.strip():
            found = WORD_LINE.match(plain(line))
            return found.group(1) if found else None
    return None


def names(build: str, text: str) -> bool:
    """Whether the text names this build, and not a longer one that begins or ends with it."""
    return re.search(r"(?<![\w.])%s(?![\w.])" % re.escape(build), text) is not None


def verdict_findings(ticket: Ticket, build: str, file: str, lines: Sequence[str]) -> List[Finding]:
    """What one verdict file owes: its word, its build, a line for each promise, and a word its lines agree with."""
    findings: List[Finding] = []
    word = word_of(lines)
    if word is None:
        findings.append(Finding(file, 1, "word", "the first line with text must be `VERDICT:` and one of %s" % ", ".join(WORDS)))
    builds = [found.group(1) for found in (BUILD_LINE.match(plain(line)) for line in lines) if found]
    if not builds:
        findings.append(Finding(file, None, "build", "no line `Build: %s` says which build was tested" % build))
    elif not names(build, builds[0]):
        findings.append(Finding(file, None, "build", "the `Build:` line names another build than the pass's %s" % build))
    if ticket.in_build is False:
        if word in ("PASS", "FAIL"):
            findings.append(Finding(file, 1, "fix", "the fix is not in build %s, so nothing was decided here: the word is BLOCKED" % build))
        return findings

    stated: Dict[int, List[Tuple[int, str, str]]] = {}
    for number, line in enumerate(lines, start=1):
        found = PROMISE_LINE.match(plain(line))
        if found:
            stated.setdefault(int(found.group(1)), []).append((number, found.group(2).lower(), found.group(3).strip()))
    states: List[str] = []
    for promise in range(1, len(ticket.promises) + 1):
        said = stated.pop(promise, [])
        if len(said) != 1:
            findings.append(Finding(file, said[1][0] if said else None, "promises", (
                "promise %d has %s: give it one line, `%d. holds`, `%d. fails` or `%d. not checked`, then what you saw"
                % (promise, "two lines" if said else "no line", promise, promise, promise))))
            continue
        number, state, rest = said[0]
        states.append(state)
        if not rest:
            findings.append(Finding(file, number, "promises", "promise %d: say what the product showed, or why nobody could look" % promise))
    for promise, said in sorted(stated.items()):
        findings.append(Finding(file, said[0][0], "promises", "the ticket has %d promises, and no promise %d" % (len(ticket.promises), promise)))
    wrong = contradictions(word, states) if word is not None and len(states) == len(ticket.promises) else []
    if wrong:
        findings.append(Finding(file, 1, "promises", "; and ".join(wrong)))
    return findings


def contradictions(word: str, states: Sequence[str]) -> List[str]:
    """Why a verdict's word does not follow from the states of its own promise lines."""
    wrong: List[str] = []
    if word == "PASS" and "fails" in states:
        wrong.append("PASS, and a promise fails: a ticket with a promise that does not hold is FAIL")
    if word == "PASS" and "holds" not in states:
        wrong.append("PASS, and no promise holds: a ticket of which nothing was seen to hold is not PASS")
    if word == "FAIL" and "fails" not in states:
        wrong.append("FAIL, and no promise fails: a FAIL names the promise that does not hold")
    if word == "BLOCKED" and "fails" in states:
        wrong.append("BLOCKED, and a promise fails: a promise that does not hold on a build with the fix is FAIL")
    if word == "BLOCKED" and "not checked" not in states:
        wrong.append("BLOCKED, and every promise was checked: say which promise nobody could look at")
    return wrong


def value_like(text: str) -> bool:
    """Whether a run of characters could be a secret's value: long enough, with a letter and a digit in it, and no
    date or time."""
    return (len(text) >= 8 and re.search(r"[A-Za-z]", text) is not None and re.search(r"\d", text) is not None
            and MOMENT.match(text) is None)


def mixed_run(text: str) -> bool:
    """Whether the text holds a long run that changes between letters and digits four times or more."""
    for run in LONG_RUN.findall(text):
        if len(re.findall(r"[A-Za-z]+|\d+", re.sub(r"[_-]", "", run))) >= 5:
            return True
    return False


def bare(word: str) -> str:
    return word.strip(STRIPPED_FROM_A_VALUE)


def secret_in(line: str) -> Optional[str]:
    """What kind of secret a line copies, or None. It is told by shape, so it names the kind and never the value."""
    for shape, kind in SHAPES:
        if shape.search(line):
            return kind
    around = URL.sub(" ", line)
    for address in URL.findall(line):
        parts = urlsplit(address)
        if "@" in parts.netloc:
            return "an address with a login in it"
        query = QUERY_SECRET.search(address)
        if query and value_like(query.group(1)):
            return "an address with a secret in its query"
        if mixed_run(parts.path + "?" + parts.query) and (CONNECTION.search(address) or CONNECTION.search(around)):
            return "an address that holds a key"
    for found in LOGIN_THEN_VALUE.finditer(around):
        value = bare(found.group(1))
        if value_like(value) and not EMAIL.fullmatch(value):
            return "a login with a value after it"
    for found in SECRET_WORD.finditer(around):
        tail = SENTENCE_END.split(around[found.end():], maxsplit=1)[0]
        for word in tail.split()[:WORDS_AFTER_A_SECRET_WORD]:
            value = bare(word)
            if value_like(value) and not EMAIL.fullmatch(value):
                return "a value after the word %r" % found.group(0).lower()
    return None


def secret_findings(file: str, lines: Sequence[str]) -> List[Finding]:
    found = ((number, secret_in(line)) for number, line in enumerate(lines, start=1))
    return [Finding(file, number, "secret", "this line copies %s: name the thing, and leave its value out" % kind)
            for number, kind in found if kind]


def made_findings(made: Sequence[Made], verdicts: Sequence[str]) -> List[Finding]:
    """The things a pass made that are still there with nothing said about them."""
    findings: List[Finding] = []
    posted = "\n".join(verdicts).lower()
    for index, thing in enumerate(made):
        where = "made[%d] %s" % (index, json.dumps(thing.what, ensure_ascii=False))
        if thing.state not in MADE_STATES:
            findings.append(Finding("pass.json", None, "left", "%s is neither removed nor kept: remove it, or keep it and say why" % where))
        elif thing.state == "kept" and not thing.why:
            findings.append(Finding("pass.json", None, "left", "%s is kept with no reason" % where))
        elif thing.state == "kept" and thing.what.lower() not in posted:
            findings.append(Finding("pass.json", None, "left", "%s is kept, and no verdict names it by these words" % where))
    return findings


def finding_findings(directory: Path) -> List[Finding]:
    """findings.json, when the pass has one: each entry whole, and no secret in any line of it."""
    file = directory / "findings.json"
    if not file.exists():
        return []
    raw = file.read_text(encoding="utf-8", errors="replace")
    try:
        entries = json.loads(raw)
    except ValueError as error:
        return [Finding("findings.json", None, "finding", "not JSON: %s" % error)]
    if not isinstance(entries, list):
        return [Finding("findings.json", None, "finding", "must be a list of findings")]
    findings: List[Finding] = []
    for index, entry in enumerate(entries):
        fields = entry if isinstance(entry, dict) else {}
        lacking = [field for field in FINDING_FIELDS if not has_text(fields.get(field))]
        if lacking:
            findings.append(Finding("findings.json", None, "finding", "entry %d has no %s" % (index + 1, ", ".join(lacking))))
    return findings + secret_findings("findings.json", raw.splitlines())


def has_text(value: Any) -> bool:
    """Whether a field of a finding says something: a string with text, or a list of such strings."""
    if isinstance(value, list):
        return bool(value) and all(isinstance(item, str) and item.strip() for item in value)
    return isinstance(value, str) and bool(value.strip())


def check(directory: Path, repo: Path) -> Tuple[List[Finding], List[str], Dict[str, Optional[str]]]:
    """Every finding of a pass directory, the notes that are no finding, and the word of each ticket."""
    qa_pass = read_pass(directory)
    findings, notes = fix_findings(qa_pass, repo)
    words: Dict[str, Optional[str]] = {}
    posted: List[str] = []
    for ticket in qa_pass.tickets:
        file = "verdicts/%s.md" % ticket.id
        path = directory / file
        if not path.is_file():
            words[ticket.id] = None
            findings.append(Finding(file, None, "missing", "the ticket has no verdict file"))
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        posted.append(text)
        words[ticket.id] = word_of(lines)
        findings += verdict_findings(ticket, qa_pass.build, file, lines) + secret_findings(file, lines)
    listed = {ticket.id for ticket in qa_pass.tickets}
    folder = directory / "verdicts"
    for path in sorted(folder.glob("*.md")) if folder.is_dir() else []:
        if path.stem not in listed:
            findings.append(Finding("verdicts/%s" % path.name, None, "missing", "a verdict of a ticket that pass.json does not list"))
    findings += made_findings(qa_pass.made, posted) + finding_findings(directory)
    return findings, notes, words


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="pipeline-qa", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    checking = commands.add_parser("check", help="report where the files of a pass do not hold up")
    checking.add_argument("directory", type=Path)
    checking.add_argument("--repo", type=Path, default=Path("."))
    checking.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        findings, notes, words = check(args.directory, args.repo)
    except PassError as error:
        print("pipeline-qa: %s" % error, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"findings": [dataclasses.asdict(finding) for finding in findings], "notes": notes, "verdicts": words}, indent=2))
    else:
        for line in [finding.text() for finding in findings] + ["note: %s" % note for note in notes]:
            print(line)
        said = ", ".join("%s %s" % (ticket, word or "no word") for ticket, word in words.items())
        if findings:
            print("%d to settle before a verdict of this pass is posted (%s)." % (len(findings), said))
        else:
            print("The files of the pass hold up: %s." % said)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
