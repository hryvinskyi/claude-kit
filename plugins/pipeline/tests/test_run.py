"""Integration tests with isolated session metadata, receipts and a temporary checkout."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

RUN = Path(__file__).resolve().parents[1] / "bin/pipeline-run"


class PipelineRunTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo = self.root / "repo"
        self.scratch = self.root / "run"
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.env = dict(os.environ, CODEX_THREAD_ID="root", CODEX_HOME=str(self.root))

    def invoke(self, action, *args, status=0):
        proc = subprocess.run([str(RUN), action, str(self.scratch), *args], cwd=self.repo, env=self.env,
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, status, proc.stderr)
        return proc.stdout

    def test_receipt_requires_same_tree_command_runtime_and_preserved_output(self):
        path = self.repo / "untracked"
        path.write_text("before")
        count = self.root / "count"
        cmd = [sys.executable, "-c", "open(%r, 'a').write('x'); print('passed')" % str(count)]
        def check(runtime="python3"):
            return self.invoke("gate", "unit", "--runtime", runtime, "--", *cmd)
        check()
        check()
        self.assertEqual(count.read_text(), "x")
        path.write_text("after")
        check()
        check("python4")
        (self.scratch / "unit.log").write_text("replaced")
        check("python4")
        self.assertEqual(count.read_text(), "xxxx")
        self.invoke("gate", "unit", "--runtime", "python4", "--", sys.executable, "-c", "exit(7)", status=7)
        check("python4")
        self.assertEqual(count.read_text(), "xxxxx")

    def test_report_counts_unique_responses_from_this_run_and_its_children_only(self):
        self.invoke("mark", "plan")
        sessions = self.root / "sessions/2026/12/12"
        sessions.mkdir(parents=True)
        usage = {"input_tokens": 100, "cached_input_tokens": 75, "output_tokens": 3}
        for thread, parent in [("root", None), ("child", "root"), ("grand", "child"), ("other", None)]:
            row = dict(type="token_usage_record", timestamp="2026-12-12T10:00:00Z",
                       payload=dict(thread_id=thread, response_id=thread, model="gpt-6.3-astra", usage=usage))
            meta = dict(type="session_meta", payload=dict(id=thread, parent_thread_id=parent))
            early = dict(row, timestamp="2026-12-12T09:00:00Z", payload=dict(row["payload"], response_id="old"))
            (sessions / ("rollout-" + thread + ".jsonl")).write_text(
                "".join(json.dumps(x) + "\n" for x in (meta, early, row, row)))
        (self.scratch / "phases.jsonl").write_text(
            '{"thread":"root","phase":"plan","at":1797069600}\n')
        host = self.scratch / ".review-codex"
        host.mkdir()
        (host / "usage.jsonl").write_text(json.dumps(dict(started_ms=1797069601000, usage=[usage],
                                                         model="gpt-6.3-astra", phase="Wave")) + "\n")
        report = json.loads(self.invoke("report"))
        self.assertEqual(report["tokens"], 412)
        self.assertEqual(report["phases"]["plan"]["responses"], 3)
        self.assertAlmostEqual(report["usd_estimate"], 0.0014, places=6)
        self.assertEqual(report["missing_usage"], 0)

    def test_completed_run_excludes_later_charges_and_reports_unknown_prices(self):
        self.invoke("mark", "diagnose")
        (self.scratch / "phases.jsonl").write_text('{"thread":"root","phase":"diagnose","at":1000}\n')
        host = self.scratch / ".review-delta-1-codex"
        host.mkdir()
        known = dict(input_tokens=300000, cached_input_tokens=200000, output_tokens=10000)
        rows = [dict(started_ms=stamp * 1000, model=model, usage=usage, phase="Verify") for stamp, model, usage in (
            (1200, "gpt-6.3-astra", [known]), (1300, None, [known]), (1400, None, []),
            (1800, "gpt-6.3-astra", [known]))]
        (host / "usage.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
        (self.scratch / "finished").write_text("1500")
        report = json.loads(self.invoke("report", "--finish"))
        self.assertAlmostEqual(report["usd_estimate"], 2.36)
        self.assertEqual(report["unpriced_tokens"], 310000)
        self.assertEqual(report["missing_usage"], 1)
        self.assertEqual(report["missing_threads"], ["root"])
        self.assertEqual(report["phases"]["cli/review-delta-1/Verify"]["cli_calls"], 3)
        self.invoke("mark", "late", status=2)

    def test_force_run_is_the_default_and_mutation_invalidates_the_result(self):
        counter = self.root / "count"
        cmd = [sys.executable, "-c", "open(%r, 'a').write('x')" % str(counter)]
        self.invoke("gate", "integration", "--", *cmd)
        self.invoke("gate", "integration", "--", *cmd)
        self.assertEqual(counter.read_text(), "xx")
        self.invoke("gate", "unit", "--runtime", "pinned", "--", sys.executable, "-c",
                    "open('new-file', 'w').write('changed')", status=1)
        self.assertFalse((self.scratch / "unit.receipt.json").exists())

    def test_sol_and_terra_prices_include_cache_hits_and_long_context(self):
        self.invoke("mark", "review")
        host = self.scratch / ".review-codex"
        host.mkdir()
        rows = [dict(started_ms=1797069601000, model=model, phase="Wave",
                     usage=[dict(input_tokens=size, cached_input_tokens=100000, output_tokens=10000)])
                for model, size in (("gpt-6.2-sol", 200000), ("gpt-6.1-terra", 300000))]
        (self.scratch / "phases.jsonl").write_text('{"thread":"root","phase":"review","at":1000}\n')
        (host / "usage.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
        report = json.loads(self.invoke("report"))
        self.assertAlmostEqual(report["usd_estimate"], .31 + .485)
        self.assertEqual(report["unpriced_tokens"], 0)
