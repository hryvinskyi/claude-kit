"""Codex hook bridge tests with real guard decisions and a local scratch checkout."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HOOK = Path(__file__).resolve().parents[2] / "plugins/guards/hooks/codex.py"


class HooksTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.transcript = self.root / "session.jsonl"
        self.transcript.touch()

    def hook(self, patch, event="PreToolUse", **env):
        data = dict(hook_event_name=event, cwd=str(self.root), session_id="test",
                    tool_name="apply_patch", transcript_path=str(self.transcript),
                    tool_input=dict(command="*** Begin Patch\n" + patch + "\n*** End Patch"))
        result = subprocess.run([sys.executable, "-B", str(HOOK)], input=json.dumps(data),
                                cwd=self.root, env=dict(os.environ, HOME=str(self.root), **env),
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout or "{}").get("hookSpecificOutput", {})

    def test_multiple_changes_and_managed_regions(self):
        (self.root / "book.md").write_text("intro\n<!-- generated:start -->\nfacts\n<!-- generated:end -->\n")
        ok = "*** Update File: book.md\n@@\n-intro\n+hello"
        self.assertFalse(self.hook(ok))
        change = "*** Update File: book.md\n@@\n-facts\n+different"
        self.assertIn("generated", self.hook(change)["permissionDecisionReason"])
        self.assertIn("debt", self.hook(ok + "\n*** Add File: src.py\n+# TODO later")["permissionDecisionReason"])

    def test_codex_tool_output_supplies_the_architecture_evidence(self):
        (self.root / "composer.json").write_text("{}")
        patch = "*** Add File: src/Foo.php\n+<?php"
        self.assertIn("references/solid.md", self.hook(patch)["permissionDecisionReason"])
        skill = self.root / ".agents/skills/clean-architecture-php"
        (skill / "references").mkdir(parents=True)
        for i, file in enumerate([skill / "SKILL.md", skill / "references/solid.md"]):
            file.write_text("test example %s" % i)
            with self.transcript.open("a") as out:
                row = dict(type="custom_tool_call_output", output=[dict(type="input_text", text=file.read_text())])
                print(json.dumps(dict(type="response_item", payload=row)), file=out)
        self.assertFalse(self.hook(patch))

    def test_live_review_blocks_writes_but_stale_owner_does_not(self):
        path = self.root / ".git/pipeline-review.lock"
        path.write_text(json.dumps({"pid": os.getpid()}))
        self.assertEqual("deny", self.hook("*** Add File: a\n+abc")["permissionDecision"])
        path.write_text(json.dumps({"pid": 9999999}))
        self.assertFalse(self.hook("*** Add File: a\n+abc"))

    def test_php_post_hook_reports_the_target_file(self):
        script = self.root / "lint"
        script.write_text("#!/bin/sh\nexit 1\n")
        script.chmod(0o755)
        (self.root / "bad.php").write_text("<?php !")
        output = self.hook("*** Add File: bad.php\n+<?php !", "PostToolUse", CLAUDE_PHP_BIN=str(script))
        self.assertIn("bad.php", output["additionalContext"])
