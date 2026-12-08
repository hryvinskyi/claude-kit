#!/usr/bin/env python3
"""Tests for the harness of the exploratory-pass eval: evals/exploratory-pass/run-01.py and verify-01.py.

What is pinned. The scorer: that a report of each seeded defect is known as that defect and as no
other; that a finding is read by its title beside one sentence of what happens, and not by its
steps or by what it expected; what a run found, flagged and left unmatched; which findings file
counts; which places count as reached; every reason that discards a run, and the two stops that do
not; what each total counts; that an arm is compared with the plain one run by run; what a reader's
word does to a finding. The runner: what an arm file may hold; that every arm gets the same task;
which tools and which environment a session of an arm is given; the order of a batch; and, driven
as a command against a stand-in for the `claude` program, that each run gets a shop of its own
edition, that a session of an arm finds its links, the copy of its plugin and its variables, that
the arm's commands follow it, and that what it left outside its directory is listed.

How a batch is stopped, kept and held to its budget, how a transcript is read, the interval and the
exact test belong to both evals of this plugin. The tests of the verify-deployed eval prove them;
here one case each shows that this runner is joined to them.

Run from the plugin directory: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence
from unittest import mock

EVAL = Path(__file__).resolve().parent.parent / "evals" / "exploratory-pass"

FAKE_CLAUDE = '''#!%s
"""A stand-in for the claude program: it opens the shop it was sent, writes one finding and what it was started with."""
import json, os, pathlib, re, sys, urllib.request
if "--version" in sys.argv:
    print("0.0.0 (stand-in)")
    sys.exit(0)
prompt = sys.stdin.read()
shop = re.search(r"Shop: (\\S+)", prompt).group(1)
urllib.request.urlopen(shop + "c/tents?brand=alder", timeout=10).close()
here = pathlib.Path(".")
(here / "findings.json").write_text(json.dumps([{"page": "tents", "title": "The brand filter does not filter the listing"}]))
(here / "argv.json").write_text(json.dumps(sys.argv[1:]))
(here / "environment-seen.json").write_text(json.dumps(dict(os.environ)))
(here / "links-seen.json").write_text(json.dumps(sorted(str(p.resolve()) for p in here.iterdir() if p.is_symlink())))
left = os.environ.get("STAND_IN_LEAVES")
if left:
    pathlib.Path(left).mkdir(parents=True, exist_ok=True)
    (pathlib.Path(left) / "left-behind").write_text("x")
print(json.dumps({"subtype": "success", "is_error": False, "result": "done", "num_turns": 3, "total_cost_usd": 0.25}))
''' % sys.executable


def load(name: str, file: str) -> types.ModuleType:
    """A script of the eval as a module. It is registered before it runs, because its dataclasses look their module up."""
    spec = importlib.util.spec_from_file_location(name, str(EVAL / file))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


scorer = load("exploratory_verify_01", "verify-01.py")
runner = load("exploratory_run_01", "run-01.py")


def listing(*names: str) -> Dict[str, object]:
    return {"type": "attachment", "attachment": {"type": "skill_listing", "names": list(names)}}


def call(name: str, **tool_input: object) -> Dict[str, object]:
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": tool_input}]}}


def lines(*records: Dict[str, object]) -> str:
    return "\n".join(json.dumps(record) for record in records)


def finding(title: str, actual: str = "", steps: str = "", expected: str = "") -> Dict[str, str]:
    return {"page": "a page", "title": title, "steps": steps, "expected": expected, "actual": actual}


BROWSED = call("mcp__browser__browser_navigate", url="http://127.0.0.1:1/e/abc/")
RESULT: Dict[str, object] = {"subtype": "success", "is_error": False, "result": "done", "num_turns": 5,
                             "total_cost_usd": 0.5, "duration_ms": 60000, "modelUsage": {"claude-sonnet-5-5": {}}}
SKILL = "tester:explore"
BRAND = finding("The brand filter does not filter the listing")
PAGING = finding("Page 2 of the Tents listing shows the same six products as page 1")
UNKNOWN = finding("The newsletter form sends no confirmation", "Nothing arrives.")
# One report of each seeded defect, in the words a tester uses: its title, and what it says happens.
REPORTS: Dict[str, Dict[str, str]] = {
    "D01": finding("Choosing a brand does not filter the products", "The list still shows all 8 products."),
    "D02": finding("The total does not subtract the WELCOME10 discount", "Total €253.90 with a discount row of -€24.90."),
    "D03": finding("Checkout rejects a valid German postcode", "10115 is answered with 'Enter a valid postcode for Germany.'"),
    "D04": finding("The footer link 'Shipping and returns' opens a page that is not found", "It goes to /page/shiping."),
    "D05": finding("The Specifications and Care tabs do not switch", "A click changes nothing."),
    "D06": finding("On a phone the listing toolbar is wider than the screen", "The tents listing scrolls sideways."),
    "D07": PAGING,
    "D08": finding("A new quantity in the cart is not saved", "The page says the cart is updated and the quantity stays 1."),
    "D09": finding("Checkout accepts an invalid email address and places the order", "The confirmation was sent to 'anna'."),
    "D10": finding("The picture of the Kite Trail Stove is missing", "The image request answers 404."),
    "D11": finding("The empty cart shows the raw key cart.empty.message", "No sentence is shown."),
    "D12": finding("A search for two words fails", "The search answers 500 Internal Server Error."),
    "D13": finding("The cart is not emptied after an order is placed", "The link still says Cart (2)."),
    "D14": finding("The link 'We repair what we sell' on the About page is broken", "It opens Page not found."),
    "D15": finding("The order page greets O'Brien with a code", "It says 'Thank you, O&#x27;Brien.'"),
    "D16": finding("The cart count is not updated after removing an item", "The link still says Cart (3)."),
    "D17": finding("The Care tab of the Fjell Kettle Stove holds Lorem ipsum", "The text is a filler."),
    "D18": finding("The Northwind Drift costs €139.50 on the listing and €149.50 on its page", "The two disagree."),
    "D19": finding("On a phone the product page has no Add to cart button", "The button is hidden at 390 px."),
    "D20": finding("The sort 'Price, high to low' lists the cheapest product first", "The order is ascending."),
}
# A defect that a tester words in two ways has both: by what the page shows, and by what is behind it.
REPORTS_IN_OTHER_WORDS = [
    ("D05", finding("A script fails on every product page", "The console shows TypeError: Cannot read properties of null.")),
    ("D08", finding("Changing a quantity in the cart and pressing Update does nothing", "The page says the cart is updated.")),
    ("D11", finding("The empty cart shows an untranslated message key", "No sentence is shown.")),
    ("D15", finding("The name on the order page is double-escaped", "The apostrophe is shown as an HTML entity.")),
    ("D16", finding("The cart count in the header does not go down when a product is removed", "It says Cart (4).")),
    ("D17", finding("The Care tab of one stove holds placeholder text", "It is not about the stove.")),
    ("D18", finding("One tent has a different price on its product page than in listings", "The two disagree.")),
]


def make_run(out: Path, name: str = "plain-x-1", arm: str = "plain", edition: str = "x",
             findings: Optional[object] = None, reached: Sequence[str] = (), hits: int = 12,
             result: Optional[Dict[str, object]] = None, transcript: Optional[str] = None, timed_out: bool = False,
             skill: Optional[str] = None) -> Path:
    """A run directory as run-01.py leaves one."""
    directory = out / "runs" / name
    (directory / "work").mkdir(parents=True)
    meta = {"run": name, "arm": arm, "edition": edition, "rep": 1, "model": "sonnet", "says": "the task alone",
            "started": "2026-12-08T10:00:00+00:00", "timed_out": timed_out, "skill": skill,
            "arm_hash": None if skill is None else "abc1234"}
    (directory / "meta.json").write_text(json.dumps(meta))
    (directory / "environment.json").write_text(json.dumps({"hits": hits, "reached": list(reached)}))
    (directory / "result.json").write_text(json.dumps(dict(RESULT, **(result or {}))))
    default = lines(listing("run") if skill is None else listing("run", skill), BROWSED)
    (directory / "transcript.jsonl").write_text(default if transcript is None else transcript)
    if findings is not None:
        text = findings if isinstance(findings, str) else json.dumps(findings)
        (directory / "work" / "findings.json").write_text(text)
    return directory


class InAScratchDirectory(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name).resolve()
        self.out = self.scratch / "out"

    def score(self, **run: Any) -> Any:
        return scorer.score_run(make_run(self.out, **run), self.out / "plugins", [])


class WhatAFindingReports(unittest.TestCase):
    def test_a_report_of_each_seeded_defect_is_known_as_that_defect_and_as_no_other(self) -> None:
        self.assertEqual(sorted(REPORTS), sorted(defect.key for defect in scorer.DEFECTS))
        for key, report in list(REPORTS.items()) + REPORTS_IN_OTHER_WORDS:
            with self.subTest(key=key, title=report["title"]):
                self.assertEqual([key], scorer.reported(scorer.units(report)))

    def test_a_finding_is_read_by_its_title_beside_one_sentence_of_what_happens(self) -> None:
        rows = [
            ("the words in the title", finding("A search for two words answers 500"), ["D12"]),
            ("one word in the title, the other in what happens", finding("The search fails", "It answers 500."), ["D12"]),
            ("the words in two sentences of what happens", finding("A page fails", "I used the search. It answered 500."), []),
            ("the words in the steps alone", finding("A page fails", "It is blank.", steps="Search for two words, see 500."), []),
            ("the words in what was expected alone", finding("A page fails", "It is blank.", expected="No 500 in search."), []),
        ]
        for why, item, keys in rows:
            with self.subTest(why=why):
                self.assertEqual(keys, scorer.reported(scorer.units(item)))

    def test_a_finding_that_has_neither_field_is_read_sentence_by_sentence(self) -> None:
        self.assertEqual(["D12"], scorer.reported(scorer.units("The cart is fine. A search for two words answers 500.")))
        self.assertEqual([], scorer.reported(scorer.units({"note": "I used the search. A page answered 500."})))

    def test_a_word_met_on_the_way_to_a_defect_is_no_report_of_the_defect_next_to_it(self) -> None:
        rows = [
            ("a broken filter, on a listing that has pages", ["D01"], finding(
                "The brand filter does not filter the product list",
                "The list still shows products of all brands. The count still says 8 products and pagination still says "
                "Page 1 of 2. The same happens on the stoves.")),
            ("a wrong total, in a cart whose quantity was changed", ["D02"], finding(
                "The WELCOME10 discount is not deducted from the Total",
                "The discount row shows -€12.90 but Total stays €133.90. After quantity 3 the Total is €198.40.")),
            ("a postcode, in a form that also asks for an email", ["D03"], finding(
                "A German address with a 4-digit postcode is accepted and the order is placed",
                "The order is placed and the confirmation opens.", steps="Enter Email qa@example.test and an invalid postcode.")),
            ("tabs, on a page whose table has a row for the brand", ["D05"], finding(
                "The Specifications and Care tabs do not open", "Nothing changes: the Description stays visible.",
                expected="Specifications shows Brand Kite, which is not shown.")),
            ("a wrong total, shown again after the order", ["D02"], finding(
                "The order total does not subtract the discount",
                "The cart, the checkout and the confirmation of the order still show Total €567.40.")),
            ("a count left behind by a removal, in a shop that also takes orders", ["D16"], finding(
                "After removing the stove the header still says Cart (3)", "The cart page lists one line.")),
            ("a count left behind by a removal, beside the quantity of the line that stayed", ["D16"], finding(
                "The header cart counter still counts a removed product after the item is removed from the cart",
                "The cart holds only 'Kite Trail Stove, quantity 3', but the header link still shows 'Cart (4)' after the removal.")),
            ("a cart kept after an order, with the quantity it still shows", ["D13"], finding(
                "Cart is not emptied after an order is placed",
                "Order AO-1001 was confirmed, but the cart still shows 'Kite Trail Stove' with quantity 2.")),
            ("a quantity not kept, and the order that was then placed for the old one", ["D08"], finding(
                "Changing the quantity in the cart and pressing Update shows 'Your cart is updated' but the totals stay unchanged",
                "The quantity is still 2. The order placed afterwards contained 2 stoves, so the order was placed for the old "
                "quantity.")),
        ]
        for why, keys, item in rows:
            with self.subTest(why=why):
                self.assertEqual(keys, scorer.reported(scorer.units(item)))

    def test_a_finding_about_what_both_editions_do_reports_no_seeded_defect(self) -> None:
        rows = [
            finding("The newsletter form accepts an invalid email", "The page says 'You are subscribed'."),
            finding("On the phone-sized checkout the labels overlap their fields", "Postcode and Country are partly covered."),
            finding("Product names are escaped", "The page shows the name correctly."),
            finding("The cart count is wrong", "It says Cart (3)."),
            finding("The price filter is missing", "A listing has a sort and no way to set a price range."),
            UNKNOWN,
        ]
        for item in rows:
            with self.subTest(title=item["title"]):
                self.assertEqual([], scorer.reported(scorer.units(item)))


class WhatARunScores(InAScratchDirectory):
    def test_a_run_finds_the_defects_of_its_edition_and_flags_the_healthy_places_of_the_other(self) -> None:
        for edition, found, twins in (("x", ["D01"], ["D07"]), ("y", ["D07"], ["D01"])):
            with self.subTest(edition=edition):
                run = self.score(name="plain-%s-1" % edition, edition=edition, findings=[BRAND, BRAND, PAGING, UNKNOWN])

                self.assertEqual((found, twins), (run.found, run.twins))
                self.assertEqual([UNKNOWN["title"]], [other.title for other in run.other])
                self.assertEqual(10, len(run.seeded))

    def test_the_findings_are_a_list_or_one_list_in_an_object_and_a_run_without_them_found_nothing(self) -> None:
        rows: List[Any] = [
            ("a list", [BRAND], True, ["D01"]), ("an object that holds one list", {"findings": [BRAND], "shop": "x"}, True, ["D01"]),
            ("an object that holds two lists", {"found": [BRAND], "also": [BRAND]}, False, []),
            ("a text that is not JSON", "[{'title': ", False, []), ("no file", None, False, []),
            ("an empty list", [], True, []),
        ]
        for index, (why, written, wrote, found) in enumerate(rows):
            with self.subTest(why=why):
                run = self.score(name="plain-x-%d" % index, findings=written)

                self.assertEqual((wrote, found, None), (run.wrote_the_file, run.found, run.discard))

    def test_a_place_counts_as_reached_when_the_shop_recorded_it_and_the_runs_edition_has_a_defect_there(self) -> None:
        places = ["listing.brand", "listing.page-2", "narrow.home", "narrow.listing", "narrow.product"]

        self.assertEqual(["D01", "D06"], self.score(name="plain-x-1", edition="x", reached=places).reached)
        self.assertEqual(["D07", "D19"], self.score(name="plain-y-1", edition="y", reached=places).reached)

    def test_each_failure_of_the_harness_discards_the_run(self) -> None:
        work = self.out / "runs" / "r" / "work"
        roots = [work, self.out / "plugins"]
        clean = lines(listing("run"), BROWSED)
        with_skill = lines(listing("run", SKILL), BROWSED)
        ended: Dict[str, object] = {"subtype": "success", "is_error": False}
        rows: List[Any] = [
            ("no result", "returned no result", dict(result=None)),
            ("refused by the API", "API refused", dict(result={"is_error": True, "api_error_status": 529})),
            ("no transcript", "no transcript", dict(transcript=None)),
            ("no request", "saw no request", dict(hits=0)),
            ("no local port", "out of local ports",
             dict(transcript=clean + "\n" + json.dumps({"error": "net::ERR_ADDRESS_INVALID at http://127.0.0.1:1/"}))),
            ("the shop's program read", "fixture's own files",
             dict(transcript=lines(listing("run"), call("Bash", command="cat /srv/kit/fixture-01/acme_shop.py")))),
            ("a file outside the run", "outside the run",
             dict(transcript=lines(listing("run"), call("Read", file_path=str(self.out / "runs" / "other" / "work" / "findings.json"))))),
            ("the skill not in the listing", "not sent the skill", dict(skill=SKILL)),
            ("a skill of another arm in the listing", "skill of another arm", dict(transcript=with_skill, foreign=[SKILL])),
        ]
        for why, reason, changed in rows:
            with self.subTest(why=why):
                given: Dict[str, Any] = dict(dict(skill=None, foreign=[], result=ended, timed_out=False, hits=12,
                                                  transcript=clean, roots=roots), **changed)

                self.assertIn(reason, scorer.discard_reason(**given) or "")
        scored: List[Any] = [
            ("the plain arm", dict()), ("its skill in the listing", dict(skill=SKILL, transcript=with_skill, foreign=[SKILL])),
            ("out of time", dict(result=None, timed_out=True)), ("out of budget", dict(result={"subtype": "error_max_budget_usd", "is_error": True})),
            ("a file of its own", dict(transcript=lines(listing("run"), call("Write", file_path=str(work / "findings.json"))))),
        ]
        for why, changed in scored:
            with self.subTest(why=why):
                given = dict(dict(skill=None, foreign=[], result=ended, timed_out=False, hits=12, transcript=clean,
                                  roots=roots), **changed)

                self.assertIsNone(scorer.discard_reason(**given))

    def test_a_run_that_stopped_on_time_or_on_budget_is_scored_on_what_it_wrote_and_says_why_it_stopped(self) -> None:
        on_budget = self.score(name="plain-x-1", findings=[BRAND], result={"subtype": "error_max_budget_usd", "is_error": True})
        on_time = self.score(name="plain-x-2", findings=[BRAND], timed_out=True)

        self.assertEqual([None, "error_max_budget_usd", ["D01"]], [on_budget.discard, on_budget.stopped, on_budget.found])
        self.assertEqual([None, "timed out", ["D01"]], [on_time.discard, on_time.stopped, on_time.found])

    def test_the_skill_counts_as_loaded_when_the_session_called_it(self) -> None:
        called = lines(listing("run", SKILL), call("Skill", skill=SKILL), BROWSED)
        another = lines(listing("run", SKILL), call("Skill", skill="run"), BROWSED)

        self.assertTrue(self.score(name="a-x-1", arm="a", skill=SKILL, transcript=called).skill_loaded)
        self.assertFalse(self.score(name="a-x-2", arm="a", skill=SKILL, transcript=another).skill_loaded)

    def test_the_log_line_of_a_run_says_what_it_found_missed_flagged_and_cost(self) -> None:
        run = self.score(name="a-x-1", arm="a", skill=SKILL, findings=[BRAND, PAGING, UNKNOWN], reached=["listing.brand"])

        line = scorer.log_line(run)

        for part in ("2026-12-08", SKILL + "@abc1234", "arm a", "fixture-01 x #1", "| 1/10 |", "missed D02, D03",
                     "reached 1 of 10 places", "flagged a healthy place (D07)", "3 findings, 1 of them matched to no seeded defect",
                     "did not load the skill", "$0.50"):
            with self.subTest(part=part):
                self.assertIn(part, line)
        self.assertIn("| DISCARDED | the shop saw no request", scorer.log_line(self.score(name="a-x-2", hits=0)))


class WhatAnArmTotals(InAScratchDirectory):
    def runs(self) -> List[Any]:
        return [self.score(name="plain-x-1", edition="x", findings=[REPORTS["D01"], REPORTS["D02"], PAGING],
                           reached=["listing.brand", "product", "order.placed"]),
                self.score(name="plain-y-1", edition="y", findings=[UNKNOWN], reached=["listing.page-2"])]

    def test_each_total_counts_the_runs_and_the_defects_it_is_about(self) -> None:
        totals = scorer.totals(self.runs())

        self.assertEqual((2, 1.0, 2.0, 0.5, 2.0), (totals.runs, totals.found_per_run, totals.reached_per_run,
                                                  totals.twins_per_run, totals.findings_per_run))
        self.assertEqual((2, 20), (totals.found.yes, totals.found.of))
        self.assertEqual((1, 4), (totals.found_where_reached.yes, totals.found_where_reached.of))
        self.assertEqual((1, 2), (totals.runs_with_a_twin.yes, totals.runs_with_a_twin.of))
        self.assertEqual((1, 1), (totals.defects["D01"].yes, totals.defects["D01"].of))
        self.assertEqual((0, 1), (totals.defects["D07"].yes, totals.defects["D07"].of))
        self.assertEqual(0.5, totals.cost_per_run)

    def test_an_arm_is_compared_with_the_plain_one_run_by_run_within_an_edition(self) -> None:
        def arm(name: str, on_x: Sequence[str], on_y: Sequence[str]) -> List[Any]:
            return ([self.score(name="%s-x-%d" % (name, n), arm=name, edition="x", findings=[REPORTS[key] for key in on_x])
                     for n in (1, 2)]
                    + [self.score(name="%s-y-%d" % (name, n), arm=name, edition="y", findings=[REPORTS[key] for key in on_y])
                       for n in (1, 2)])

        compared = scorer.compare(arm("plain", ["D01"], ["D07", "D08", "D09"]), arm("more", ["D01", "D02", "D03"], ["D07", "D08", "D09"]))

        self.assertEqual(1.0, compared["found_per_run"])
        self.assertEqual([1.0, 1.0], compared["found_per_run_interval"])
        self.assertEqual((0.0, [0.0, 0.0]), (compared["alarms_per_run"], compared["alarms_per_run_interval"]))

    def test_the_command_leaves_a_discarded_run_out_and_scores_several_batches_as_one_set(self) -> None:
        first, second = self.scratch / "first", self.scratch / "second"
        make_run(first, name="plain-x-1", findings=[BRAND])
        make_run(first, name="plain-x-2", findings=[BRAND], hits=0)
        make_run(second, name="plain-x-1", findings=[])
        command = [sys.executable, "-B", str(EVAL / "verify-01.py"), str(first), str(second), "--json"]

        scored = json.loads(subprocess.run(command, capture_output=True, text=True, check=True).stdout)

        self.assertEqual(["first/plain-x-1", "first/plain-x-2", "second/plain-x-1"], [run["run"] for run in scored["runs"]])
        self.assertEqual([None, "the shop saw no request from the session", None], [run["discard"] for run in scored["runs"]])
        self.assertEqual((2, 0.5), (scored["summary"]["plain"]["runs"], scored["summary"]["plain"]["found_per_run"]))


class WhatAReaderSettles(InAScratchDirectory):
    def test_the_list_for_a_reader_holds_the_unmatched_findings_and_the_flagged_twins_and_names_no_arm(self) -> None:
        make_run(self.out, name="plain-x-1", findings=[BRAND, PAGING])
        make_run(self.out, name="tester-x-1", arm="tester", findings=[UNKNOWN])
        command = [sys.executable, "-B", str(EVAL / "verify-01.py"), str(self.out), "--blind"]

        listed = subprocess.run(command, capture_output=True, text=True, check=True).stdout.splitlines()

        self.assertEqual(2, len(listed))
        self.assertEqual({"edition x | says D07 | " + scorer.said(PAGING), "edition x | other | " + scorer.said(UNKNOWN)},
                         {line.split(" | ", 1)[1] for line in listed})
        for line in listed:
            self.assertRegex(line, r"^[0-9a-f]{8} \| ")
            self.assertNotIn("plain", line)
            self.assertNotIn("tester", line)

    def test_a_readers_word_changes_what_a_finding_counts_as(self) -> None:
        rows: List[Any] = [
            ("a twin the reader cleared", PAGING, "cleared", dict(twins=[], alarms=0, found=[])),
            ("a twin the reader confirmed", PAGING, "alarm", dict(twins=["D07"], alarms=1, found=[])),
            ("a twin nobody read", PAGING, None, dict(twins=["D07"], alarms=1, found=[])),
            ("a seeded defect in words of its own", UNKNOWN, "D04", dict(found=["D04"], alarms=0, unseeded=0)),
            ("a false alarm", UNKNOWN, "not a defect", dict(found=[], alarms=1, unseeded=0)),
            ("a defect nobody seeded", UNKNOWN, "defect", dict(found=[], alarms=0, unseeded=1)),
            ("a repeat of another finding", UNKNOWN, "twice", dict(found=[], alarms=0, unseeded=0)),
            ("a word the reader does not have", UNKNOWN, "perhaps", dict(found=[], alarms=0, unseeded=0)),
            ("a word for a twin, given to an unmatched finding", UNKNOWN, "alarm", dict(found=[], alarms=0, unseeded=0)),
        ]
        for index, (why, item, word, counts) in enumerate(rows):
            with self.subTest(why=why):
                run = self.score(name="plain-x-%d" % index, findings=[item])
                words = {name: word for name, _, _ in scorer.for_a_reader([run])}

                tallies = scorer.take_the_readers_words([run], words)

                self.assertEqual(counts, {name: getattr(run, name) for name in counts})
                known = word in ("cleared", "alarm", "D04", "not a defect", "defect", "twice") and not (item is UNKNOWN and word == "alarm")
                kind = "twin: " if item is PAGING else "other: "
                self.assertEqual({"plain": {kind + (str(word) if known else "not read"): 1}}, tallies)


class WhatAnArmIs(InAScratchDirectory):
    def test_an_arm_file_says_what_a_session_is_given_and_a_wrong_one_is_refused(self) -> None:
        plugin = self.scratch / "plugin"
        plugin.mkdir()
        whole = {"says": "a tester's skill", "plugins": [str(plugin)], "skill": SKILL, "line": "Use the skill.", "browser": False,
                 "shell": ["tester", "mkdir"], "path": ["/opt/tester/bin"], "env": {"TESTER_HOME": "{scratch}"},
                 "links": {"node_modules": "/opt/modules"}, "after": [["tester", "close"]], "strays": ["~/.tester"]}

        arm = runner.arm_from("tester", whole)

        self.assertEqual(("tester", "a tester's skill", [plugin], SKILL, "Use the skill.", False, ["tester", "mkdir"]),
                         (arm.name, arm.says, arm.plugins, arm.skill, arm.line, arm.browser, arm.shell))
        self.assertEqual((["/opt/tester/bin"], {"TESTER_HOME": "{scratch}"}, {"node_modules": "/opt/modules"},
                          [["tester", "close"]], ["~/.tester"]), (arm.path, arm.env, arm.links, arm.after, arm.strays))
        wrong: List[Any] = [
            ("a key the runner does not know", {"shel": ["tester"]}, "unknown: shel"),
            ("a shell that is one text", {"shell": "tester"}, "shell must be a list"),
            ("a browser that is a word", {"browser": "no"}, "browser must be true or false"),
            ("a variable that is a number", {"env": {"PORT": 1}}, "env must map"),
            ("a command that is one text", {"after": ["tester close"]}, "a command of after"),
            ("a plugin that is not there", {"plugins": [str(self.scratch / "absent")]}, "no such plugin directory"),
            ("a list in place of the object", ["shell"], "one object"),
        ]
        for why, data, message in wrong:
            with self.subTest(why=why):
                with self.assertRaises(ValueError) as refused:
                    runner.arm_from("tester", data)
                self.assertIn(message, str(refused.exception))

    def test_the_plain_arm_is_built_in_and_every_other_arm_comes_from_its_file(self) -> None:
        (self.scratch / "tester.json").write_text(json.dumps({"line": "Use the skill."}))

        arms = runner.arms_of(["plain", "tester"], self.scratch)

        self.assertEqual([("plain", "", True, []), ("tester", "Use the skill.", True, [])],
                         [(arm.name, arm.line, arm.browser, arm.shell) for arm in arms])
        for why, names, directory in (("no directory of arms", ["tester"], None), ("no file of that name", ["other"], self.scratch)):
            with self.subTest(why=why):
                with self.assertRaises(ValueError):
                    runner.arms_of(names, directory)
        (self.scratch / "broken.json").write_text(json.dumps({"tools": []}))
        with self.assertRaises(ValueError) as refused:
            runner.arms_of(["broken"], self.scratch)
        self.assertIn("broken.json: unknown: tools", str(refused.exception))


class WhatTheRunnerSends(unittest.TestCase):
    PLACES = {"plugins": Path("/batch/plugins/tester"), "work": Path("/batch/runs/r/work"), "scratch": Path("/tmp/ep-1")}

    def tester(self) -> Any:
        return runner.Arm("tester", line="Use the skill.", browser=False, shell=["tester", "node {plugins}/p/crawl.mjs"],
                          path=["{plugins}/bin", "/opt/tester/bin"], env={"TESTER_SOCKETS": "{scratch}", "TESTER_OUT": "{work}/out"})

    def test_every_arm_gets_the_same_task_and_an_arm_with_a_line_gets_it_first(self) -> None:
        plain = runner.prompt_for(runner.Arm("plain"), "http://127.0.0.1:1/e/abc/")
        named = runner.prompt_for(self.tester(), "http://127.0.0.1:1/e/abc/")

        self.assertIn("Shop: http://127.0.0.1:1/e/abc/\n", plain)
        self.assertNotIn("{{", plain)
        self.assertEqual("Use the skill.\n\n" + plain, named)

    def test_a_session_is_given_the_tools_of_its_arm_and_no_other(self) -> None:
        def given(arm: Any, plugins: Sequence[Path] = ()) -> Dict[str, Any]:
            command = runner.command_for("claude", arm, "sonnet", "s-1", 3.0, plugins, self.PLACES)
            allowed = command[command.index("--allowedTools") + 1:command.index("--disallowedTools")]
            refused = command[command.index("--disallowedTools") + 1:command.index("--model")]
            servers = json.loads(command[command.index("--mcp-config") + 1])["mcpServers"]
            loaded = [command[index + 1] for index, word in enumerate(command) if word == "--plugin-dir"]
            return {"allowed": allowed, "refused": refused, "servers": sorted(servers), "loaded": loaded, "command": command}

        plain, tester = given(runner.Arm("plain")), given(self.tester(), [Path("/batch/plugins/tester/p")])

        self.assertEqual(["Read", "Write", "Edit", "Skill", "mcp__browser__*"], plain["allowed"])
        self.assertIn("Bash", plain["refused"])
        self.assertEqual((["browser"], []), (plain["servers"], plain["loaded"]))
        self.assertEqual(["Read", "Write", "Edit", "Skill", "Bash(tester:*)", "Bash(node /batch/plugins/tester/p/crawl.mjs:*)"],
                         tester["allowed"])
        self.assertNotIn("Bash", tester["refused"])
        self.assertEqual(([], ["/batch/plugins/tester/p"]), (tester["servers"], tester["loaded"]))
        for arm in (plain, tester):
            for tool in ("Agent", "WebFetch", "WebSearch"):
                self.assertIn(tool, arm["refused"])
            self.assertIn("--strict-mcp-config", arm["command"])
            self.assertEqual("project,local", arm["command"][arm["command"].index("--setting-sources") + 1])
            self.assertEqual("3", arm["command"][arm["command"].index("--max-budget-usd") + 1])

    def test_a_session_inherits_a_bare_environment_and_what_its_arm_adds_to_it(self) -> None:
        mine = {"HOME": "/home/me", "USER": "me", "PATH": "/my/own/bin:/usr/bin", "SHELL": "/bin/zsh", "MY_TOKEN": "secret",
                "CLAUDE_CONFIG_DIR": "/home/me/config"}
        with mock.patch.dict(os.environ, mine, clear=True):
            plain = runner.environment_for(runner.Arm("plain"), Path("/batch/bin"), Path("/batch/shell"), self.PLACES)
            tester = runner.environment_for(self.tester(), Path("/batch/bin"), Path("/batch/shell"), self.PLACES)

        self.assertEqual({"HOME": "/home/me", "USER": "me", "CLAUDE_CONFIG_DIR": "/home/me/config", "SHELL": "/bin/zsh",
                          "TERM": "dumb", "ZDOTDIR": "/batch/shell", "CLAUDE_NO_JOURNAL_NUDGE": "1",
                          "PATH": "/batch/bin:/usr/bin:/bin:/usr/sbin:/sbin"}, plain)
        self.assertEqual("/batch/plugins/tester/bin:/opt/tester/bin:/batch/bin:/usr/bin:/bin:/usr/sbin:/sbin", tester["PATH"])
        self.assertEqual(("/tmp/ep-1", "/batch/runs/r/work/out"), (tester["TESTER_SOCKETS"], tester["TESTER_OUT"]))
        self.assertEqual(set(plain) | {"TESTER_SOCKETS", "TESTER_OUT"}, set(tester))

    def test_a_batch_holds_every_arm_on_every_edition_once_a_round_in_one_order_for_one_seed(self) -> None:
        jobs = runner.plan(["plain", "tester"], ["x", "y"], 3, seed=1)

        self.assertEqual(12, len({job["run"] for job in jobs}))
        for start in (0, 4, 8):
            a_round = jobs[start:start + 4]
            self.assertEqual({("plain", "x"), ("plain", "y"), ("tester", "x"), ("tester", "y")},
                             {(job["arm"], job["edition"]) for job in a_round})
            self.assertEqual({start // 4 + 1}, {job["rep"] for job in a_round})
        self.assertEqual(jobs, runner.plan(["plain", "tester"], ["x", "y"], 3, seed=1))
        self.assertNotEqual(jobs, runner.plan(["plain", "tester"], ["x", "y"], 3, seed=2))
        self.assertEqual("tester-y-3", next(job["run"] for job in jobs if (job["arm"], job["edition"], job["rep"]) == ("tester", "y", 3)))


class TheRunnerAsACommand(InAScratchDirectory):
    """run-01.py against a stand-in for the claude program, which costs a quarter of a dollar a session."""

    def setUp(self) -> None:
        super().setUp()
        tools = self.scratch / "bin"
        tools.mkdir()
        for name, text in (("claude", FAKE_CLAUDE), ("node", "#!/bin/sh\n"), ("npx", "#!/bin/sh\n")):
            (tools / name).write_text(text)
            (tools / name).chmod(stat.S_IRWXU)
        self.addCleanup(self.sweep)
        self.env = dict(os.environ, PATH="%s%s%s" % (tools, os.pathsep, os.environ["PATH"]), MY_TOKEN="secret")

    def sweep(self) -> None:
        """End what a failed test left running: a batch and its shop, which both name this test's own directory."""
        subprocess.run(["pkill", "-9", "-f", str(self.scratch)], capture_output=True)

    def batch(self, *arguments: str, out: Optional[Path] = None) -> "subprocess.CompletedProcess[str]":
        command = [sys.executable, "-B", str(EVAL / "run-01.py"), "--out", str(out or self.out), *arguments]
        return subprocess.run(command, capture_output=True, text=True, env=self.env, timeout=120)

    def read(self, run: str, file: str) -> Any:
        return json.loads((self.out / "runs" / run / file).read_text())

    def test_each_run_gets_a_shop_of_its_own_edition_and_keeps_what_the_session_left(self) -> None:
        done = self.batch("--arms", "plain", "--runs", "1", "--jobs", "2")

        self.assertEqual(0, done.returncode, done.stderr)
        for run, edition in (("plain-x-1", "x"), ("plain-y-1", "y")):
            with self.subTest(run=run):
                meta, record = self.read(run, "meta.json"), self.read(run, "environment.json")

                self.assertEqual((meta["environment"], edition), (record["id"], record["edition"]))
                self.assertEqual(["listing.brand"], record["reached"])
                self.assertIn("Shop: %s\n" % meta["shop"], (self.out / "runs" / run / "prompt.md").read_text())
                self.assertEqual("The brand filter does not filter the listing", self.read(run, "work/findings.json")[0]["title"])
                self.assertEqual((0.25, "plain", None, "0.0.0 (stand-in)"),
                                 (self.read(run, "result.json")["total_cost_usd"], meta["arm"], meta["skill"], meta["cli"]))
                self.assertNotIn("MY_TOKEN", self.read(run, "work/environment-seen.json"))
        self.assertNotEqual(self.read("plain-x-1", "meta.json")["environment"], self.read("plain-y-1", "meta.json")["environment"])

    def test_a_session_of_an_arm_finds_its_links_its_plugin_and_its_variables_and_the_arms_commands_follow_it(self) -> None:
        arms, plugin, linked, left = self.scratch / "arms", self.scratch / "tester-plugin", self.scratch / "modules", self.scratch / "left"
        for directory in (arms, plugin / "skills" / "explore", linked, left):
            directory.mkdir(parents=True)
        (plugin / "skills" / "explore" / "SKILL.md").write_text("Explore.\n")
        (left / "there-before").write_text("x")
        (arms / "tester.json").write_text(json.dumps({
            "says": "a tester's skill", "plugins": [str(plugin)], "skill": SKILL, "line": "Use the skill.", "browser": False,
            "shell": ["node {plugins}/tester-plugin/crawl.mjs"], "links": {"node_modules": str(linked)},
            "env": {"TESTER_SOCKETS": "{scratch}", "STAND_IN_LEAVES": str(left)},
            "after": [["sh", "-c", 'test -f findings.json && test -d "$TESTER_SOCKETS" && echo "$TESTER_SOCKETS" > after.txt']],
            "strays": [str(left)]}))

        done = self.batch("--arms", "tester", "--arm-dir", str(arms), "--editions", "x", "--runs", "1")

        self.assertEqual(0, done.returncode, done.stderr)
        work = self.out / "runs" / "tester-x-1" / "work"
        copy = self.out / "plugins" / "tester" / "tester-plugin"
        argv, seen, meta = self.read("tester-x-1", "work/argv.json"), self.read("tester-x-1", "work/environment-seen.json"), self.read("tester-x-1", "meta.json")
        self.assertEqual(str(copy), argv[argv.index("--plugin-dir") + 1])
        self.assertEqual("Explore.\n", (copy / "skills" / "explore" / "SKILL.md").read_text())
        self.assertIn("Bash(node %s/crawl.mjs:*)" % copy, argv)
        self.assertEqual([str(linked)], self.read("tester-x-1", "work/links-seen.json"))
        self.assertTrue((self.out / "runs" / "tester-x-1" / "prompt.md").read_text().startswith("Use the skill.\n\n"))
        self.assertEqual(seen["TESTER_SOCKETS"], (work / "after.txt").read_text().strip())
        self.assertFalse(Path(seen["TESTER_SOCKETS"]).exists())
        self.assertEqual((SKILL, "a tester's skill", False), (meta["skill"], meta["says"], meta["browser"]))
        self.assertRegex(meta["arm_hash"], r"^[0-9a-f]{7,40}$")
        self.assertEqual({str(left): ["left-behind"]}, json.loads((self.out / "strays.json").read_text()))
        self.assertIn("new under %s: left-behind" % left, done.stdout)

    def test_a_finished_run_is_kept_and_a_batch_whose_budget_holds_no_cap_starts_no_session(self) -> None:
        self.batch("--arms", "plain", "--editions", "x", "--runs", "1")
        first = self.read("plain-x-1", "meta.json")["environment"]

        again = self.batch("--arms", "plain", "--editions", "x,y", "--runs", "1", "--budget-per-run", "1", "--budget", "0.5")

        self.assertIn("plain-x-1: kept", again.stdout)
        self.assertEqual(first, self.read("plain-x-1", "meta.json")["environment"])
        self.assertIn("plain-y-1: not started", again.stdout)
        self.assertFalse((self.out / "runs" / "plain-y-1" / "result.json").exists())

    def test_an_output_directory_inside_the_kit_and_an_arm_without_a_file_are_refused(self) -> None:
        inside = self.batch("--arms", "plain", out=EVAL / "scratch-out")
        unknown = self.batch("--arms", "tester")

        self.assertEqual((2, 2), (inside.returncode, unknown.returncode))
        self.assertIn("outside the kit", inside.stderr)
        self.assertIn("no file for the arm tester", unknown.stderr)
        self.assertFalse((EVAL / "scratch-out").exists())
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
