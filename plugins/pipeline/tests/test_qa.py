#!/usr/bin/env python3
"""Tests for bin/qa.py, run as the pipeline runs it: the script as a subprocess, on the files of a QA
pass written into a scratch directory.

What is pinned: a pass whose files hold up passes, and says each ticket's word; a first line that is
not `VERDICT:` and one word is refused, and the same line under Markdown emphasis or a heading is
read; a ticket with no verdict file and a verdict file of no ticket; a verdict that names no build,
another build, or a longer build that begins with the pass's; a verdict other than BLOCKED for a fix
that is not in the build; `in_build` held to the two builds when both are dotted numbers, compared
as numbers and not as text, and left alone for a build of another kind, with a note where nothing
says which build holds the fix; `in_build` held to the history of a checkout when the pass names a
revision and the fix's commits, and a commit that git does not know refused as unusable; a promise
with no line, with two lines, with nothing after its state, and a line for a promise the ticket does
not have; each word against the states of its own lines; the ways a line is written (a bracket for
the dot, a capital, a list marker, emphasis); each shape of a secret flagged without its value in
the output, and each look-alike left alone: a login alone, the word with no value, a time after the
word, an address with a short id, an address with a long id and no word of a connection, a long
slug beside such a word, a commit hash, a translation key; a secret in a finding; a thing the pass
made that is not removed, kept with no reason, or kept and named in no verdict; an entry of
findings.json without one of its fields; a pass.json that is missing, is not JSON, lists no ticket,
lists one twice, names one that cannot be a file, or leaves `in_build` out, each refused with exit 2
and nothing on standard output; `--json` giving the findings as data; and the wrapper beside the
script running it.

Run from the plugin directory: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

BIN = Path(__file__).resolve().parent.parent / "bin"
SCRIPT = BIN / "qa.py"
WRAPPER = BIN / "pipeline-qa"
REPORTED = re.compile(r"^(?P<file>[^:]+)(?::(?P<line>\d+))?: .* \[(?P<rule>\w+)\]$")

RETENTION = {"id": "DESK-176", "promises": ["A value from 7 to 3650 is stored.", "The nightly cleanup reads it."],
             "fix": "2.4.0", "in_build": True}
LONG_EMAIL = {"id": "DESK-240", "promises": ["The page shows the whole address."], "fix": "2.4.1", "in_build": False}


def verdict(word: str, *lines: str, build: str = "2.4.0") -> str:
    """A verdict file: its word, its build, then the lines given."""
    return "VERDICT: %s\nBuild: %s\n\n%s\n" % (word, build, "\n".join(lines))


RETENTION_PASSES = verdict("PASS", "1. holds: the field shows 30 after Save, and after the page is opened again.",
                           "2. not checked: the nightly cleanup. Nothing on staging shows a run of it.")
LONG_EMAIL_WAITS = verdict("BLOCKED", "The fix is in build 2.4.1 and staging runs 2.4.0.")


class QaCheckTest(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name).resolve()
        self.passes = 0

    def a_pass(self, tickets: Sequence[Dict[str, Any]], verdicts: Dict[str, str], made: Sequence[Dict[str, Any]] = (),
               build: str = "2.4.0", revision: Optional[str] = None, findings: Any = None) -> Path:
        """The directory of a pass with these tickets, verdict files and things made."""
        self.passes += 1
        directory = self.root / ("pass-%d" % self.passes)
        (directory / "verdicts").mkdir(parents=True)
        data: Dict[str, Any] = {"environment": "staging", "build": build, "tickets": list(tickets), "made": list(made)}
        if revision is not None:
            data["revision"] = revision
        (directory / "pass.json").write_text(json.dumps(data), encoding="utf-8")
        for ticket, text in verdicts.items():
            (directory / "verdicts" / (ticket + ".md")).write_text(text, encoding="utf-8")
        if findings is not None:
            (directory / "findings.json").write_text(json.dumps(findings), encoding="utf-8")
        return directory

    def one_ticket(self, text: str, ticket: Optional[Dict[str, Any]] = None, **more: Any) -> Path:
        """A pass of one ticket with this verdict file."""
        ticket = ticket or RETENTION
        return self.a_pass([ticket], {ticket["id"]: text}, **more)

    def check(self, directory: Path, *arguments: str) -> "subprocess.CompletedProcess[str]":
        return subprocess.run([sys.executable, "-B", str(SCRIPT), "check", str(directory), *arguments],
                              capture_output=True, text=True, check=False)

    def reported(self, directory: Path, *arguments: str) -> List[Tuple[str, Optional[int], str]]:
        """Each finding of a check as its file, its line and its rule; the run must exit 0 with none and 1 with some."""
        done = self.check(directory, *arguments)
        found = [REPORTED.match(line) for line in done.stdout.splitlines()]
        rows = [(m.group("file"), int(m.group("line")) if m.group("line") else None, m.group("rule")) for m in found if m]
        self.assertEqual(done.returncode, 1 if rows else 0, done.stdout + done.stderr)
        return rows

    def rules(self, directory: Path, *arguments: str) -> List[str]:
        return [rule for _, _, rule in self.reported(directory, *arguments)]

    def test_a_pass_whose_files_hold_up_passes_and_says_each_word(self) -> None:
        directory = self.a_pass(
            [RETENTION, LONG_EMAIL],
            {"DESK-176": RETENTION_PASSES + "\nI could not delete the request \"Late parcel\" in qa-DESK-176.\n",
             "DESK-240": LONG_EMAIL_WAITS},
            made=[{"what": "workspace qa-DESK-176", "state": "removed"},
                  {"what": "request \"Late parcel\" in qa-DESK-176", "state": "kept", "why": "the product deletes no request"}],
            findings=[{"page": "/requests", "title": "One request is counted in the plural", "steps": ["Open Requests"],
                       "expected": "1 request", "actual": "1 requests"}])

        done = self.check(directory)

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("DESK-176 PASS", done.stdout)
        self.assertIn("DESK-240 BLOCKED", done.stdout)

    def test_a_first_line_that_is_not_one_word_of_the_three_is_refused(self) -> None:
        for first in ("Checked on staging.", "VERDICT: PASS or FAIL", "VERDICT: pass", "VERDICT: PASS with one gap", "VERDICT: DONE"):
            with self.subTest(first=first):
                directory = self.one_ticket(RETENTION_PASSES.replace("VERDICT: PASS", first, 1))
                self.assertIn(("verdicts/DESK-176.md", 1, "word"), self.reported(directory))

    def test_the_word_is_read_under_emphasis_and_under_a_heading(self) -> None:
        for first in ("**VERDICT: PASS**", "# VERDICT: PASS", "\n\nVERDICT: PASS."):
            with self.subTest(first=first):
                directory = self.one_ticket(RETENTION_PASSES.replace("VERDICT: PASS", first, 1))
                self.assertEqual(self.reported(directory), [])

    def test_every_ticket_has_a_verdict_file_and_every_verdict_file_a_ticket(self) -> None:
        directory = self.a_pass([RETENTION, LONG_EMAIL], {"DESK-176": RETENTION_PASSES, "DESK-999": LONG_EMAIL_WAITS})

        self.assertEqual(self.reported(directory), [("verdicts/DESK-240.md", None, "missing"), ("verdicts/DESK-999.md", None, "missing")])

    def test_a_verdict_names_the_build_of_the_pass(self) -> None:
        for said in ("", "Build: 2.3.9", "Build: 2.4.01", "Build: 12.4.0"):
            with self.subTest(said=said):
                directory = self.one_ticket(RETENTION_PASSES.replace("Build: 2.4.0", said))
                self.assertEqual(self.reported(directory), [("verdicts/DESK-176.md", None, "build")])
        self.assertEqual(self.reported(self.one_ticket(RETENTION_PASSES.replace("Build: 2.4.0", "**Build:** 2.4.0 (edition x)"))), [])

    def test_a_fix_that_is_not_in_the_build_is_blocked_and_nothing_else(self) -> None:
        for word in ("PASS", "FAIL"):
            with self.subTest(word=word):
                directory = self.one_ticket(LONG_EMAIL_WAITS.replace("BLOCKED", word), LONG_EMAIL)
                self.assertEqual(self.reported(directory), [("verdicts/DESK-240.md", 1, "fix")])
        self.assertEqual(self.reported(self.one_ticket(LONG_EMAIL_WAITS, LONG_EMAIL)), [])

    def test_in_build_is_held_to_the_two_builds_when_both_are_dotted_numbers(self) -> None:
        rows = [("2.4.1", "2.4.0", True, True), ("2.4.0", "2.4.0", False, True), ("2.3.9", "2.4.0", False, True),
                ("2.4.0", "2.4.0", None, True), ("2.10.0", "2.9.0", True, True),
                ("2.4.0", "2.4.0", True, False), ("2.9.0", "2.10.0", True, False), ("2.10.0", "2.9.0", False, False)]
        for fix, build, in_build, refused in rows:
            with self.subTest(fix=fix, build=build, in_build=in_build):
                ticket = dict(RETENTION, fix=fix, in_build=in_build)
                text = verdict("BLOCKED", "The fix is not here.", build=build) if in_build is False else verdict(
                    "PASS", "1. holds: the field shows 30.", "2. not checked: the nightly cleanup, which nothing shows.", build=build)
                self.assertEqual(self.reported(self.one_ticket(text, ticket, build=build)), [("pass.json", None, "fix")] if refused else [])

    def test_a_build_that_is_no_dotted_number_is_not_compared_and_an_unknown_fix_is_noted(self) -> None:
        said = verdict("PASS", "1. holds: the field shows 30.", "2. not checked: the nightly cleanup, which nothing shows.", build="release-12")
        declared = self.check(self.one_ticket(said, dict(RETENTION, fix="release-14", in_build=True), build="release-12"))
        unknown = self.check(self.one_ticket(said, dict(RETENTION, fix=None, in_build=None), build="release-12"))

        self.assertEqual((declared.returncode, "note:" in declared.stdout), (0, False), declared.stdout)
        self.assertEqual(unknown.returncode, 0, unknown.stdout)
        self.assertIn("note: DESK-176: nothing says which build holds its fix", unknown.stdout)

    def test_in_build_is_held_to_the_history_of_the_checkout(self) -> None:
        repo, first, deployed, later = self.a_history()
        waits = verdict("BLOCKED", "The fix is not in this build.")
        for commit, in_build, text, refused in ((first, True, RETENTION_PASSES, False), (first, False, waits, True),
                                                (later, False, waits, False), (later, True, RETENTION_PASSES, True),
                                                (deployed, True, RETENTION_PASSES, False)):
            with self.subTest(commit=commit, in_build=in_build):
                ticket = dict(RETENTION, fix=None, commits=[commit], in_build=in_build)
                directory = self.one_ticket(text, ticket, revision=deployed)
                self.assertEqual(self.reported(directory, "--repo", str(repo)), [("pass.json", None, "fix")] if refused else [])

    def test_a_commit_that_git_does_not_know_and_a_directory_that_is_no_checkout_are_unusable(self) -> None:
        repo, first, deployed, _ = self.a_history()
        unknown = self.one_ticket(RETENTION_PASSES, dict(RETENTION, commits=["0123456789abcdef0123456789abcdef01234567"]), revision=deployed)
        known = self.one_ticket(RETENTION_PASSES, dict(RETENTION, commits=[first]), revision=deployed)

        for done in (self.check(unknown, "--repo", str(repo)), self.check(known, "--repo", str(self.root))):
            with self.subTest(said=done.stderr):
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertIn("pipeline-qa:", done.stderr)

    def a_history(self) -> Tuple[Path, str, str, str]:
        """A checkout with three commits in a line: the first, the one the environment runs, and one made after it."""
        repo = self.root / "repo"
        repo.mkdir()
        made: List[str] = []
        self.git(repo, "init", "-q")
        for name in ("first", "deployed", "later"):
            (repo / "file.txt").write_text(name, encoding="utf-8")
            self.git(repo, "add", "file.txt")
            self.git(repo, "-c", "user.name=QA", "-c", "user.email=qa@example.test", "commit", "-q", "-m", name)
            made.append(self.git(repo, "rev-parse", "HEAD"))
        return repo, made[0], made[1], made[2]

    def git(self, repo: Path, *arguments: str) -> str:
        return subprocess.run(["git", "-C", str(repo), *arguments], capture_output=True, text=True, check=True).stdout.strip()

    def test_each_promise_has_one_line_that_says_something(self) -> None:
        both = ("1. holds: the field shows 30.", "2. not checked: the nightly cleanup, which nothing shows.")
        rows = [((both[0],), None), ((both[0], both[1], "2. holds: the cleanup ran."), 6), ((both[0], "2. not checked"), 5),
                ((both[0], both[1], "3. holds: the list is sorted."), 6)]
        for lines, line in rows:
            with self.subTest(lines=lines):
                self.assertEqual(self.reported(self.one_ticket(verdict("PASS", *lines))), [("verdicts/DESK-176.md", line, "promises")])

    def test_a_word_follows_from_the_states_of_its_own_lines(self) -> None:
        rows = [("PASS", "holds", "fails", True), ("PASS", "not checked", "not checked", True), ("FAIL", "holds", "holds", True),
                ("BLOCKED", "fails", "not checked", True), ("BLOCKED", "holds", "holds", True),
                ("PASS", "holds", "not checked", False), ("PASS", "holds", "holds", False), ("FAIL", "holds", "fails", False),
                ("FAIL", "fails", "not checked", False), ("BLOCKED", "holds", "not checked", False),
                ("BLOCKED", "not checked", "not checked", False)]
        for word, first, second, refused in rows:
            with self.subTest(word=word, first=first, second=second):
                directory = self.one_ticket(verdict(word, "1. %s: what the page showed." % first, "2. %s: what the page showed." % second))
                self.assertEqual(self.reported(directory), [("verdicts/DESK-176.md", 1, "promises")] if refused else [])

    def test_a_promise_line_is_read_however_it_is_marked(self) -> None:
        for first in ("1) Holds — the field shows 30.", "- 1. **holds** the field shows 30.", "**1. holds:** the field shows 30.",
                      "  1. HOLDS. The field shows 30."):
            with self.subTest(first=first):
                directory = self.one_ticket(verdict("PASS", first, "2. Not checked: the nightly cleanup, which nothing shows."))
                self.assertEqual(self.reported(directory), [])

    def test_a_line_that_copies_a_secret_is_flagged_and_its_value_is_not_printed(self) -> None:
        rows = [
            ("The saved webhook URL is https://hooks.chatline.test/in/T04ACME/B07DESK/q7Wm3TzK9sLp2XvB6nRd.", "q7Wm3TzK9sLp2XvB6nRd"),
            ("Deploys go to https://deploy:winter9storm@staging.example.test/hook.", "winter9storm"),
            ("I opened https://staging.example.test/reset?token=k3v9q2w7 from the mail.", "k3v9q2w7"),
            ("Signed in as demo-admin@acme.test / harbor-lamp-4471.", "harbor-lamp-4471"),
            ("Signed in as the shared admin (password harbor-lamp-4471).", "harbor-lamp-4471"),
            ("The API key is 4f8a1c2e9b7d and the page shows it.", "4f8a1c2e9b7d"),
            ("The request carried Authorization: Basic ZGVtbzpkZW1v.", "ZGVtbzpkZW1v"),
            ("The response set Cookie: session=4f8a1c2e9b7d4f8a.", "4f8a1c2e9b7d4f8a"),
            ("The call was sent with Bearer 4f8a1c2e9b7d4f8a1c2e.", "4f8a1c2e9b7d4f8a1c2e"),
            ("The page stores eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJlLXZhbHVl in the browser.", "c2lnbmF0dXJlLXZhbHVl"),
            ("The export holds -----BEGIN RSA PRIVATE KEY----- and what follows it.", "BEGIN RSA"),
        ]
        for line, value in rows:
            with self.subTest(line=line):
                directory = self.one_ticket(RETENTION_PASSES + line + "\n")
                done = self.check(directory)
                self.assertEqual(self.reported(directory), [("verdicts/DESK-176.md", 6, "secret")])
                self.assertNotIn(value, done.stdout + done.stderr)

    def test_a_line_that_only_looks_like_one_is_left_alone(self) -> None:
        for line in ("Signed in as demo-admin@acme.test, the shared admin.",
                     "The password field is masked, and Save stores what was typed.",
                     "The reset token expired at 2026-12-08T10:15:00Z, as the page says.",
                     "Opened http://127.0.0.1:51139/e/18ec2d2f/requests/12 and read the customer line.",
                     "Screenshot: https://files.example.test/qa/550e8400-e29b-41d4-a716-446655440000.png",
                     "The guide is https://docs.example.test/guides/how-to-configure-webhooks-v2-2024.",
                     "Staging runs commit 21918d6d6a0f4c1b9e7d3a2c5f6b8e9d0a1c2b3d.",
                     "The page shows the raw key `settings.retention.error.range`."):
            with self.subTest(line=line):
                self.assertEqual(self.reported(self.one_ticket(RETENTION_PASSES + line + "\n")), [])

    def test_a_secret_in_a_finding_is_flagged(self) -> None:
        finding = {"page": "/connections", "title": "The test button says nothing", "steps": "Press Send test",
                   "expected": "A message on the page",
                   "actual": "Nothing. The hook is https://hooks.chatline.test/in/T04ACME/B07DESK/q7Wm3TzK9sLp2XvB6nRd"}
        directory = self.one_ticket(RETENTION_PASSES, findings=[finding])

        self.assertEqual(self.rules(directory), ["secret"])

    def test_what_the_pass_made_is_removed_or_kept_with_a_reason_that_a_verdict_names(self) -> None:
        thing = "request \"Late parcel\" in qa-DESK-176"
        named = RETENTION_PASSES + "\nI could not delete the %s.\n" % thing
        rows = [({"what": thing, "state": "made"}, RETENTION_PASSES, True), ({"what": thing, "state": "kept"}, named, True),
                ({"what": thing, "state": "kept", "why": "the product deletes no request"}, RETENTION_PASSES, True),
                ({"what": thing, "state": "kept", "why": "the product deletes no request"}, named, False),
                ({"what": thing, "state": "removed"}, RETENTION_PASSES, False)]
        for made, text, refused in rows:
            with self.subTest(made=made):
                self.assertEqual(self.reported(self.one_ticket(text, made=[made])), [("pass.json", None, "left")] if refused else [])

    def test_a_finding_has_its_page_title_steps_expected_and_actual(self) -> None:
        whole = {"page": "/requests", "title": "One request is counted in the plural", "steps": ["Open Requests"],
                 "expected": "1 request", "actual": "1 requests"}
        for findings in ([dict(whole, steps=[])], [dict(whole, actual=" ")], [{"title": "The list is slow"}], {"findings": [whole]}):
            with self.subTest(findings=findings):
                self.assertEqual(self.rules(self.one_ticket(RETENTION_PASSES, findings=findings)), ["finding"])

    def test_a_pass_json_that_is_not_the_object_the_check_needs_is_unusable(self) -> None:
        def with_pass(data: Any) -> Path:
            directory = self.one_ticket(RETENTION_PASSES)
            (directory / "pass.json").write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
            return directory

        base = {"environment": "staging", "build": "2.4.0", "tickets": [RETENTION]}
        nameless = {key: value for key, value in RETENTION.items() if key != "in_build"}
        rows = [self.root / "nowhere", with_pass("{not json"), with_pass(dict(base, tickets=[])),
                with_pass(dict(base, tickets=[RETENTION, RETENTION])), with_pass(dict(base, tickets=[dict(RETENTION, id="../DESK-176")])),
                with_pass(dict(base, tickets=[nameless])), with_pass(dict(base, build=""))]
        for directory in rows:
            done = self.check(directory)
            with self.subTest(said=done.stderr):
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertIn("pipeline-qa:", done.stderr)

    def test_json_gives_the_findings_as_data(self) -> None:
        directory = self.a_pass([RETENTION, LONG_EMAIL], {"DESK-176": RETENTION_PASSES.replace("1. holds", "1. fails")})

        done = self.check(directory, "--json")
        data = json.loads(done.stdout)

        self.assertEqual(done.returncode, 1)
        self.assertEqual([(finding["file"], finding["line"], finding["rule"]) for finding in data["findings"]],
                         [("verdicts/DESK-176.md", 1, "promises"), ("verdicts/DESK-240.md", None, "missing")])
        self.assertEqual(data["verdicts"], {"DESK-176": "PASS", "DESK-240": None})
        self.assertTrue(all(finding["says"] for finding in data["findings"]))

    def test_the_wrapper_runs_the_script(self) -> None:
        done = subprocess.run([str(WRAPPER), "check", str(self.one_ticket(RETENTION_PASSES))], capture_output=True, text=True, check=False)

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("DESK-176 PASS", done.stdout)


if __name__ == "__main__":
    unittest.main()
