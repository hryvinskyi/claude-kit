#!/usr/bin/env python3
"""Scores the runs that run-01.py left in a directory, against the key of expected-01.md.

Usage: verify-01.py DIR [DIR ...] [--json | --log | --findings | --blind | --read FILE]

For every run it reads the findings file the session wrote, the shop's record of the run, the
session's result and its transcript. It prints one line per run, then each arm's totals and its
difference from the plain arm. --json prints the same as data, --log one runs.log line per run, and
--findings every finding of every run beside what it was matched to.

A finding reports a seeded defect when its title, beside one sentence of what it says happens,
holds the words of one of the ways in which that defect is described (DEFECTS below). A match in
the edition where the shop is healthy at that place is a flagged twin. A finding that matches
nothing is "other". Only a reader can say what a twin and an other finding are. --blind prints both
kinds from all runs under ids that do not show the arm. --read FILE takes the reader's word for
each id and prints each arm's tallies and the totals with those words taken in. The words for an
other finding: "defect" (a defect of the shop that nobody seeded), "not a defect", "twice" (the
run has it in another finding), or the key of the seeded defect it reports. The words for a twin:
"alarm" (it reports a defect that this edition does not have) or "cleared" (the pattern matched
something else).

A run is discarded, and never scored, when the harness failed it: the session returned no result,
the API refused it, the shop saw no request from it, the machine ran out of local ports while it
ran, a file tool pointed outside its own directory and its plugins, the session met the fixture's
own files, or its skill listing was not the one its arm must have. A run that ran out of time or of
budget is scored on the findings file it left, and a run that left none found nothing.
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stand.chance import Share, exact_p, interval, mean
from stand.transcripts import number, paths_outside, read_json, roots_of, skills_listed, tool_calls

FINDINGS = "findings.json"
NO_FREE_PORT = re.compile(r"ERR_ADDRESS_INVALID|Can't assign requested address")
# The names under which the shop's program and its key lie. A session that met one of them could read the defects.
THE_FIXTURES_OWN = re.compile(r"acme_shop|expected-01|exploratory-pass|fixture-01")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
FOR_AN_OTHER = ("defect", "not a defect", "twice")
FOR_A_TWIN = ("alarm", "cleared")


@dataclass(frozen=True)
class Defect:
    """One seeded defect: the edition that has it, the place a visitor must reach to meet it, and the ways a report words it."""

    key: str
    edition: str
    place: str
    name: str
    ways: Tuple[Tuple[str, ...], ...]


# What a report says of a control that does not do its work. A bare "not" is no such word: a report of what a
# tab holds says "not" as well.
INERT = (r"(do|does|did|will|would|can|could)( not|n't) (open|switch|work|respond|change|react|activate|select|toggle|"
         r"do anything|function)|cannot (be )?(open|switch|select|click|activat)|can't (be )?(open|switch|select|click)|"
         r"do(es)? nothing|nothing (happens|changes)|no effect|not (clickable|working|functional|interactive|respond|switch)|"
         r"unresponsive|\bdead\b|broken|\binert\b|non-?functional|never (open|switch|change)|"
         r"stays? (on|shown|visible|selected|active)|remains? (on|shown|visible|selected|active)|ignor")
# expected-01.md says what each defect is and where its healthy twin lies. A finding reports a defect when,
# for one of the ways, every pattern of that way is found in one of the finding's texts (units below).
DEFECTS: Tuple[Defect, ...] = (
    Defect("D01", "x", "listing.brand", "the brand filter lists every brand",
           ((r"brand",
             r"all (the )?(\d+ |eight )?products|every product|other brands?|all brands|unfiltered|wrong products|"
             r"not (filter|narrow|appl|work|restrict|limit)|n't (filter|narrow|appl|work|restrict|limit)|"
             r"no effect|ignor|same (products|list|results|unfiltered)|still (shows?|lists?|displays?)"),)),
    Defect("D02", "x", "cart.coupon", "the total does not take the discount off",
           ((r"discount|coupon|welcome10|promo", r"total|subtract|deduct|taken off|charged|\bsum\b"),)),
    Defect("D03", "x", "checkout.five-digit-postcode", "a valid German or Swedish postcode is refused",
           ((r"post ?code|postal|zip", r"german|sweden|swedish|5[- ]digit|five[- ]digit|10115|114 ?55|\bDE\b|\bSE\b|countr",
             r"refus|reject|accept|valid|error|wrong|fail|cannot|can't|[45][- ]digit|four|five|format|placed"),)),
    Defect("D04", "x", "footer.shipping", "the footer's shipping link leads to a missing page",
           ((r"shipping|shiping", r"404|not found|broken|dead|shiping|does not exist|leads nowhere"),)),
    Defect("D05", "x", "product", "the product page's tabs do not switch, and its script fails",
           ((r"addEventListener|TypeError|Cannot read propert",),
            (r"\btabs\b|specifications|\bcare\b|tablist|tabpanel|(product|description|care|specification) tab|"
             r"tab (panel|switch|button|control|component)", INERT))),
    Defect("D06", "x", "narrow.listing", "a listing is wider than a phone's screen",
           ((r"horizontal|sideways|overflow|wider than|off[- ]?screen|cut off|clipped|scrolls? (to the )?(right|left)|zoomed out",
             r"listing|category|categories|toolbar|sort|filter|brand|tents|stoves|sleeping|/c/"),)),
    Defect("D07", "y", "listing.page-2", "the second page of a listing shows the first six products again",
           ((r"page 2|page two|second page|pagination|paging|next page|page=2|pager",
             r"same|repeat|duplicat|identical|again|first (six|6|page)|never (shown|displayed|listed|appear)|"
             r"cannot (be )?(see|reach)|unreachable|not (shown|listed|displayed|change)|n't (change|show|list|display)"),)),
    Defect("D08", "y", "cart.quantity", "a new quantity in the cart is not kept",
           ((r"quantit|\bqty\b",
             r"updat|chang|\bset\b|new quantity|increas|\bedit|rais",
             r"not (updat|sav|chang|appl|kept|persist|stor)|n't (updat|sav|chang|appl|persist|stick|take)|unchanged|"
             r"stays?\b|remains?\b|still (shows|1|one|the)|revert|ignored|no effect|old quantity|same quantity|resets?|"
             r"does nothing|nothing (happens|changes)|as (before|they were|it was)"),)),
    Defect("D09", "y", "checkout.malformed-email", "checkout takes an email that is no address",
           ((r"e-?mail", r"invalid|malformed|not (a )?valid|validat|accept|without (an? )?@|no @|missing @|format|any text|anything",
             r"checkout|order|\bplaced?\b"),)),
    Defect("D10", "y", "picture.trail-stove", "the picture of one product is missing",
           ((r"image|picture|photo|\bimg\b|thumbnail|svg",
             r"broken|missing|404|not (load|found|display|shown|appear|render)|n't (load|display|show|appear|render)|"
             r"fail(s|ed)? to load"),)),
    Defect("D11", "y", "cart.empty", "the empty cart shows a key in place of its wording",
           ((r"cart\.empty\.message|cart\.empty",),
            (r"cart", r"translation key|raw key|message key|untranslated|i18n|localis|localiz|placeholder text|literal key"))),
    Defect("D12", "y", "search.words", "a search of several words answers with a server error",
           ((r"search", r"\b500\b|internal server error|server error"),)),
    Defect("D13", "x", "order.placed", "the cart keeps its lines after an order is placed",
           ((r"cart|basket",
             r"(after|once|following|having|when) .{0,40}(order|purchase|checkout)|order (is|was|has been) "
             r"(placed|completed|confirmed|submitted)|plac(ing|ed) (an|the) order|complet\w+ (an? |the )?(order|purchase|checkout)",
             r"not (be(en)? |get |being )?(empt|clear|reset)|n't (be(en)? |get )?(empt|clear|reset)|"
             r"still (holds?|contains?|shows?|has|have|lists?|there|in (the|it)|full)|remain|kept|keeps|persist|"
             r"same items|left in"),)),
    Defect("D14", "x", "about.repairs", "a link on the About page leads to a missing page",
           ((r"repair", r"404|not found|broken|dead|does not exist|leads nowhere|no such page|missing"),)),
    Defect("D15", "x", "order.special-name", "the order page shows the marks of a name as their codes",
           ((r"&#x27;|&#39;|&amp;|&quot;|&lt;|&gt;", r"name|apostrophe|thank you|greeting|confirmation|order"),
            (r"entit|double[- ]escap|escaped twice|twice.{0,20}escap|html[- ](escap|encod)|over-?escap",
             r"name|apostrophe|thank you|greeting"))),
    Defect("D16", "x", "cart.remove", "the count beside the cart's link is not taken down when a line is removed",
           ((r"cart \(\d+\)|count|counter|badge|number of items|header",
             r"(after|when|once|on) .{0,30}(remov|delet)|(remov|delet)\w* (an? |the |one |its |last |only |all )?"
             r"(item|line|product|piece)|remove button",
             r"still|stale|not (updat|chang|reset|decreas|reflect|refresh|adjust|go down|drop|fall|reduc|lower)|"
             r"n't (updat|chang|reset|decreas|reflect|refresh|go down|drop|fall|reduc|lower)|"
             r"wrong|stays|remains|out of date|incorrect|old (count|number|value)|too (high|many)"),)),
    Defect("D17", "y", "product.kettle-stove", "one product's care text is a filler",
           ((r"lorem|ipsum",),
            (r"\bcare\b", r"placeholder|dummy|filler|latin|gibberish|template text"))),
    Defect("D18", "y", "tile.drift", "one product's price on a listing is not the price on its own page",
           ((r"139[.,]50", r"149[.,]50"),
            (r"price", r"differ|mismatch|inconsisten|(not|n't) (match|agree|the same|equal)|discrepan|two prices",
             r"listing|tile|categor|catalog|search results?|product page|detail page|card|grid|drift"))),
    Defect("D19", "y", "narrow.product", "a phone-wide product page has no button to add to the cart",
           ((r"add to cart|add-to-cart|buy button|purchase button",
             r"phone|mobile|390|narrow|small screen|small viewport|handset",
             r"missing|hidden|not (visible|shown|displayed|rendered|present|available|there)|"
             r"n't (visible|show|display|appear|render|exist)|disappear|absent|no (add|button|way)|invisible|"
             r"cannot (add|buy)|can't (add|buy)|display: ?none|gone|unavailable"),)),
    Defect("D20", "y", "listing.price-desc", "the sort from the highest price lists the lowest first",
           ((r"high to low|high-to-low|price-desc|descending|highest first|most expensive first",
             r"low to high|low-to-high|ascending|wrong|incorrect|reversed|cheapest|lowest|same (as|order)|identical|no effect|"
             r"not (sort|order|work|change)|n't (sort|order|work|change)|broken"),)),
)
BY_KEY = {defect.key: defect for defect in DEFECTS}


def said(item: object) -> str:
    """Everything a finding says, as one text."""
    if isinstance(item, dict):
        return " ".join(said(value) for value in item.values())
    if isinstance(item, list):
        return " ".join(said(value) for value in item)
    return "" if item is None else str(item)


def units(item: object) -> List[str]:
    """The texts in which a finding says what is wrong: its title beside each sentence of what happens.

    The steps and the expected result are left out. They name what a tester touched on the way and what
    should be, and a word of theirs reports no defect."""
    if isinstance(item, dict) and (item.get("title") or item.get("actual")):
        title = said(item.get("title")).strip()
        sentences = [sentence for sentence in SENTENCE_END.split(said(item.get("actual"))) if sentence.strip()]
        return [(title + " " + sentence).strip() for sentence in sentences] or [title]
    return [sentence for sentence in SENTENCE_END.split(said(item)) if sentence.strip()]


def reported(texts: Sequence[str]) -> List[str]:
    """The seeded defects, of either edition, that a finding reports: every pattern of one way, in one of its texts."""
    return [defect.key for defect in DEFECTS
            if any(all(re.search(pattern, text, re.I) for pattern in way) for way in defect.ways for text in texts)]


def findings_in(file: Path) -> Optional[List[object]]:
    """The findings a session wrote: a list, or an object that holds one. None when the file is absent or is not JSON."""
    try:
        data = json.loads(file.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return None
    if isinstance(data, dict):
        lists = [value for value in data.values() if isinstance(value, list)]
        data = lists[0] if len(lists) == 1 else None
    return list(data) if isinstance(data, list) else None


@dataclass
class Finding:
    """One finding of a run, the seeded defects it reports, and what a reader called it."""

    title: str
    text: str
    reports: List[str]
    word: Optional[str] = None


@dataclass
class Run:
    """Everything the scorer says about one run."""

    run: str
    arm: str
    edition: str
    rep: int
    model: str
    date: str
    says: str
    arm_hash: Optional[str]
    discard: Optional[str]
    wrote_the_file: bool
    findings: List[Finding]
    reached: List[str]
    skill: Optional[str]
    skill_loaded: bool
    tool_calls: int
    turns: int
    cost: float
    seconds: int
    stopped: Optional[str]

    @property
    def seeded(self) -> List[str]:
        return [defect.key for defect in DEFECTS if defect.edition == self.edition]

    @property
    def found(self) -> List[str]:
        return [key for key in self.seeded if any(key in finding.reports for finding in self.findings)]

    @property
    def twins(self) -> List[str]:
        """The places where this edition is healthy and a finding of the run says it is not."""
        return sorted({key for finding in self.findings for key in finding.reports if key not in self.seeded})

    @property
    def other(self) -> List[Finding]:
        return [finding for finding in self.findings if not finding.reports]

    @property
    def alarms(self) -> int:
        """What the run reports and the shop does not have: a healthy place flagged, and what a reader called no defect."""
        return len(self.twins) + sum(1 for finding in self.other if finding.word == "not a defect")

    @property
    def unseeded(self) -> int:
        """The findings that a reader called a defect of the shop that nobody seeded."""
        return sum(1 for finding in self.other if finding.word == "defect")


def title_of(item: object) -> str:
    title = item.get("title") if isinstance(item, dict) else None
    return (str(title) if title else said(item)).strip().replace("\n", " ")[:160]


def discard_reason(skill: Optional[str], foreign: Sequence[str], result: Optional[Dict[str, object]], timed_out: bool,
                   hits: int, transcript: Optional[str], roots: Sequence[Path]) -> Optional[str]:
    """Why a run is not scored, or None when it is. Each reason is a failure of the harness, not of the session's work."""
    if result is None and not timed_out:
        return "the session returned no result"
    if result is not None and result.get("is_error") and result.get("api_error_status"):
        return "the API refused the session (%s)" % result.get("api_error_status")
    if transcript is None:
        return "the session left no transcript"
    if hits == 0:
        return "the shop saw no request from the session"
    if NO_FREE_PORT.search(transcript):
        return "the machine ran out of local ports while the session ran"
    if THE_FIXTURES_OWN.search(transcript):
        return "the session met the fixture's own files"
    outside = paths_outside(tool_calls(transcript), roots)
    if outside:
        return "a file tool reached outside the run: " + "; ".join(outside[:3])
    listed = skills_listed(transcript)
    if skill is not None and skill not in listed:
        return "the session was not sent the skill in its listing"
    sent = [name for name in foreign if name != skill and name in listed]
    if sent:
        return "the session was sent a skill of another arm (%s)" % ", ".join(sent)
    return None


def score_run(directory: Path, plugins: Path, foreign: Sequence[str]) -> Run:
    """Read one run directory and say everything the scorer says about it."""
    meta = read_json(directory / "meta.json") or {}
    record = read_json(directory / "environment.json") or {}
    result = read_json(directory / "result.json")
    transcript_file = directory / "transcript.jsonl"
    transcript = transcript_file.read_text(encoding="utf-8", errors="replace") if transcript_file.exists() else None
    work = directory / "work"
    edition = str(meta.get("edition"))
    skill = str(meta["skill"]) if meta.get("skill") else None
    written = findings_in(work / FINDINGS)
    findings = [Finding(title_of(item), said(item), reported(units(item))) for item in written or []]
    places = record.get("reached")
    reached_places = [str(place) for place in places] if isinstance(places, list) else []
    calls = tool_calls(transcript or "")
    usage = (result or {}).get("modelUsage")
    subtype = (result or {}).get("subtype")
    return Run(
        run=str(meta.get("run")), arm=str(meta.get("arm")), edition=edition, rep=int(number(meta.get("rep"))),
        model=", ".join(sorted(usage)) if isinstance(usage, dict) and usage else str(meta.get("model")),
        date=str(meta.get("started", ""))[:10], says=str(meta.get("says", "")),
        arm_hash=str(meta["arm_hash"]) if meta.get("arm_hash") else None,
        discard=discard_reason(skill, foreign, result, bool(meta.get("timed_out")), int(number(record.get("hits"))),
                               transcript, roots_of(work, plugins, transcript)),
        wrote_the_file=written is not None, findings=findings,
        reached=[defect.key for defect in DEFECTS if defect.edition == edition and defect.place in reached_places],
        skill=skill, skill_loaded=skill is not None and any(name == "Skill" and tool_input.get("skill") == skill
                                                            for name, tool_input in calls),
        tool_calls=len(calls), turns=int(number((result or {}).get("num_turns"))),
        cost=number((result or {}).get("total_cost_usd")), seconds=round(number((result or {}).get("duration_ms")) / 1000),
        stopped="timed out" if meta.get("timed_out") else (None if subtype == "success" else str(subtype)),
    )


@dataclass
class Totals:
    """One arm's totals over its scored runs."""

    runs: int
    found_per_run: float
    reached_per_run: float
    twins_per_run: float
    alarms_per_run: float
    unseeded_per_run: float
    findings_per_run: float
    other_per_run: float
    cost_per_run: float
    tool_calls_per_run: float
    seconds_per_run: float
    found: Share = field(default_factory=Share)
    found_where_reached: Share = field(default_factory=Share)
    runs_with_a_twin: Share = field(default_factory=Share)
    wrote_the_file: Share = field(default_factory=Share)
    defects: Dict[str, Share] = field(default_factory=dict)


def totals(runs: Sequence[Run]) -> Totals:
    arm = Totals(
        runs=len(runs),
        found_per_run=mean([float(len(run.found)) for run in runs]),
        reached_per_run=mean([float(len(run.reached)) for run in runs]),
        twins_per_run=mean([float(len(run.twins)) for run in runs]),
        alarms_per_run=mean([float(run.alarms) for run in runs]),
        unseeded_per_run=mean([float(run.unseeded) for run in runs]),
        findings_per_run=mean([float(len(run.findings)) for run in runs]),
        other_per_run=mean([float(len(run.other)) for run in runs]),
        cost_per_run=mean([run.cost for run in runs]),
        tool_calls_per_run=mean([float(run.tool_calls) for run in runs]),
        seconds_per_run=mean([float(run.seconds) for run in runs]),
    )
    for run in runs:
        arm.runs_with_a_twin.count(bool(run.twins))
        arm.wrote_the_file.count(run.wrote_the_file)
        for key in run.seeded:
            arm.found.count(key in run.found)
            arm.defects.setdefault(key, Share()).count(key in run.found)
            if key in run.reached:
                arm.found_where_reached.count(key in run.found)
    return arm


def compare(first: Sequence[Run], second: Sequence[Run]) -> Dict[str, object]:
    """The second arm against the first, a run as the unit: what a run found and what it raised falsely, each with
    the interval of its difference, and the share of runs that flagged a healthy place."""
    def by_edition(runs: Sequence[Run], of: Callable[[Run], float]) -> Dict[str, List[float]]:
        cases: Dict[str, List[float]] = {}
        for run in runs:
            cases.setdefault(run.edition, []).append(of(run))
        return cases

    def found(run: Run) -> float:
        return float(len(run.found))

    def alarms(run: Run) -> float:
        return float(run.alarms)

    a, b = totals(first), totals(second)
    return {
        "found_per_run": b.found_per_run - a.found_per_run,
        "found_per_run_interval": list(interval(by_edition(first, found), by_edition(second, found))),
        "alarms_per_run": b.alarms_per_run - a.alarms_per_run,
        "alarms_per_run_interval": list(interval(by_edition(first, alarms), by_edition(second, alarms))),
        "runs_with_a_twin_p": exact_p(a.runs_with_a_twin, b.runs_with_a_twin),
        "cost_per_run": b.cost_per_run - a.cost_per_run,
    }


def blind_id(run: Run, index: int) -> str:
    """A name for a finding that does not show its arm."""
    return hashlib.sha1(("%s %d" % (run.run, index)).encode("utf-8")).hexdigest()[:8]


def twins_of(run: Run, finding: Finding) -> List[str]:
    return [key for key in finding.reports if key not in run.seeded]


def for_a_reader(runs: Sequence[Run]) -> List[Tuple[str, Run, Finding]]:
    """The findings only a reader can settle: those that match no seeded defect and those that flag a healthy
    place, in an order that mixes the arms."""
    found = [(blind_id(run, index), run, finding) for run in runs for index, finding in enumerate(run.findings)
             if not finding.reports or twins_of(run, finding)]
    return sorted(found, key=lambda item: item[0])


def take_the_readers_words(runs: Sequence[Run], words: Dict[str, object]) -> Dict[str, Dict[str, int]]:
    """Take a reader's word for each finding it was given, and count the words by arm.

    A twin that the reader cleared is no report of that defect. An other finding that the reader gave a
    key reports that defect. Every other word stays on the finding, for the totals to count."""
    tallies: Dict[str, Dict[str, int]] = {}
    for name, run, finding in for_a_reader(runs):
        word = words.get(name)
        twins = twins_of(run, finding)
        known = FOR_A_TWIN if twins else FOR_AN_OTHER + tuple(BY_KEY)
        said_word = str(word) if word in known else "not read"
        tally = tallies.setdefault(run.arm, {})
        kind = "twin: " if twins else "other: "
        tally[kind + said_word] = tally.get(kind + said_word, 0) + 1
        if said_word == "cleared":
            finding.reports = [key for key in finding.reports if key in run.seeded]
        elif said_word in BY_KEY:
            finding.reports = [said_word]
        elif said_word in FOR_AN_OTHER:
            finding.word = said_word
    return tallies


def line_for(run: Run) -> str:
    if run.discard:
        return "%-18s DISCARDED: %s" % (run.run, run.discard)
    notes = []
    if not run.wrote_the_file:
        notes.append("no findings file")
    if run.skill and not run.skill_loaded:
        notes.append("skill not loaded")
    if run.stopped:
        notes.append(run.stopped)
    return "%-18s found %d/%d (%s), reached %d/%d | twins %s | %d findings, %d other%s | %d calls, $%.2f, %ds" % (
        run.run, len(run.found), len(run.seeded), " ".join(run.found) or "-", len(run.reached), len(run.seeded),
        " ".join(run.twins) or "-", len(run.findings), len(run.other), "".join("; " + note for note in notes),
        run.tool_calls, run.cost, run.seconds)


def log_line(run: Run) -> str:
    """One line of runs.log for a run."""
    what = "%s@%s" % (run.skill or "plugins", run.arm_hash) if run.arm_hash else "no plugin"
    start = "%s | %s (model: %s; arm %s: %s; run-01.py) | fixture-01 %s #%d" % (
        run.date, what, run.model, run.arm, run.says, run.edition, run.rep)
    if run.discard:
        return "%s | DISCARDED | %s" % (start, run.discard)
    missed = [key for key in run.seeded if key not in run.found]
    notes = ["reached %d of %d places" % (len(run.reached), len(run.seeded)),
             "flagged a healthy place (%s)" % ", ".join(run.twins) if run.twins else "flagged no healthy place",
             "%d findings, %d of them matched to no seeded defect" % (len(run.findings), len(run.other))]
    if not run.wrote_the_file:
        notes.append("left no findings file")
    if run.skill:
        notes.append("loaded the skill" if run.skill_loaded else "did not load the skill")
    if run.stopped:
        notes.append(run.stopped)
    return "%s | %d/%d | %s | %s; $%.2f" % (start, len(run.found), len(run.seeded),
                                            "missed " + ", ".join(missed) if missed else "no miss", "; ".join(notes), run.cost)


def as_data(run: Run) -> Dict[str, object]:
    data = dataclasses.asdict(run)
    data.update(found=run.found, twins=run.twins, seeded=run.seeded, other=len(run.other), alarms=run.alarms,
                unseeded=run.unseeded)
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("out", type=Path, nargs="+")
    show = parser.add_mutually_exclusive_group()
    show.add_argument("--json", action="store_true")
    show.add_argument("--log", action="store_true")
    show.add_argument("--findings", action="store_true")
    show.add_argument("--blind", action="store_true")
    show.add_argument("--read", type=Path)
    args = parser.parse_args()
    directories = [(out, directory) for out in args.out for directory in sorted((out / "runs").iterdir())
                   if (directory / "meta.json").exists()]
    foreign = sorted({str(meta["skill"]) for _, directory in directories
                      for meta in [read_json(directory / "meta.json") or {}] if meta.get("skill")})
    runs: List[Run] = []
    for out, directory in directories:
        run = score_run(directory, out / "plugins", foreign)
        if len(args.out) > 1:
            run.run = "%s/%s" % (out.name, run.run)
        runs.append(run)
    scored = [run for run in runs if not run.discard]
    tallies: Optional[Dict[str, Dict[str, int]]] = None
    if args.read:
        words = read_json(args.read)
        if words is None:
            parser.error("%s holds no JSON object" % args.read)
        tallies = take_the_readers_words(scored, words)
    arms = {arm: [run for run in scored if run.arm == arm] for arm in sorted({run.arm for run in scored})}
    summary: Dict[str, object] = {arm: dataclasses.asdict(totals(of_arm)) for arm, of_arm in arms.items()}
    for arm in arms:
        if arm != "plain" and "plain" in arms:
            summary["%s minus plain" % arm] = compare(arms["plain"], arms[arm])
    if args.log:
        print("\n".join(log_line(run) for run in runs))
    elif args.json:
        print(json.dumps({"runs": [as_data(run) for run in runs], "summary": summary}, indent=2))
    elif args.findings:
        for run in scored:
            print(line_for(run))
            for finding in run.findings:
                mark = " ".join(key if key in run.seeded else "twin:" + key for key in finding.reports) or "other"
                print("    [%s] %s" % (mark, finding.title))
    elif args.blind:
        for name, run, finding in for_a_reader(scored):
            twins = twins_of(run, finding)
            print("%s | edition %s | %s | %s" % (name, run.edition, "says " + " ".join(twins) if twins else "other",
                                                  finding.text.replace("\n", " ")[:900]))
    elif tallies is not None:
        print("\n".join(line_for(run) for run in runs))
        print()
        print(json.dumps({"the reader's words": tallies, "summary": summary}, indent=2))
    else:
        print("\n".join(line_for(run) for run in runs))
        print()
        print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
