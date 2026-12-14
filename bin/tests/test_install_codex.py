"""Install in an empty profile, then check the boundaries around personal files."""
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


UI_WORKFLOWS = {
    "feature": (r"^## Phase \d+ — Implement\b", "Verify"),
    "bug-fix": (r"^- \*\*Fix the cause\b", "Prove"),
}


class CodexInstall(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.skills = self.root / ".agents/skills"
        self.agents = self.root / "profile/agents"
        self.role = self.root / ".claude/agents/editor.md"
        self.role.parent.mkdir(parents=True)
        self.role.write_text("---\ndescription: An editor\n---\nRead my draft.\n")

    def run_installer(self, *args, status=0):
        script = Path(__file__).resolve().parents[1] / "install-codex.py"
        run = subprocess.run([sys.executable, str(script), "--project", str(self.root), *args],
                             env=dict(os.environ, HOME=str(self.root), CODEX_HOME=str(self.root / "profile")),
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, status, run.stdout + run.stderr)

    def test_commands_roles_links_and_check(self):
        self.run_installer("--check", status=1)
        self.assertFalse(self.skills.exists())
        self.run_installer()
        self.run_installer("--check")
        self.assertTrue((self.skills / "test-value/SKILL.md").is_file())
        self.assertTrue((self.skills / "vault-journal/SKILL.md").is_file())
        review = (self.skills / "pipeline-review/SKILL.md").read_text()
        self.assertIn("name: pipeline-review", review)
        self.assertIn("pipeline-review-codex <scratchpad>/wave.json", review)
        self.assertIn("pipeline-review-codex <scratchpad>/delta-1.json", review)
        self.assertIn("--resume", review)
        self.assertNotIn("Workflow({", review)
        self.assertIn("review_report.py", review)
        self.assertNotIn("${CLAUDE_PLUGIN_ROOT}", review)
        self.assertIn("$pipeline-bug-fix", (self.skills / "pipeline-feature/SKILL.md").read_text())
        self.assertIn("developer_instructions", (self.agents / "feature-implementer.toml").read_text())
        self.assertTrue((self.agents / "wiki-updater.toml").is_file())
        self.assertIn("Read my draft", (self.agents / "project-editor.toml").read_text())

    def assert_ui_step_order(self, workflow, command, skill, review):
        implementation, verification = UI_WORKFLOWS[command]
        steps = (
            ("Plan", rf"\brun \*\*Plan\*\* in `{re.escape(str(skill))}`"),
            ("implementation", implementation),
            ("verification phase", rf"^## Phase \d+ — {verification}\b"),
            ("Verify", rf"\brun \*\*Verify\*\* in `{re.escape(str(skill))}`"),
            ("code review", rf"\brun `{re.escape(review)}`"),
        )
        previous = -1
        for label, pattern in steps:
            step = re.search(pattern, workflow, re.IGNORECASE | re.MULTILINE)
            self.assertIsNotNone(step, f"Missing {label} step")
            self.assertGreater(step.start(), previous, f"{label} is out of order")
            previous = step.start()

    def test_codex_routes_ui_plan_and_verify_to_the_installed_skill(self):
        self.run_installer()
        skill = self.skills / "ui-design/SKILL.md"
        self.assertTrue(skill.is_file())
        for command in UI_WORKFLOWS:
            with self.subTest(command=command):
                rendered = (self.skills / f"pipeline-{command}/SKILL.md").read_text()
                self.assert_ui_step_order(rendered, command, skill.resolve(), "$pipeline-review")

    def test_claude_marketplace_registers_the_ui_workflows_and_skill(self):
        claude = shutil.which("claude")
        if claude is None:
            self.skipTest("Claude CLI is not installed")
        home = self.root / "claude-home"
        home.mkdir()
        env = dict(PATH=os.environ.get("PATH", os.defpath), HOME=str(home), CLAUDE_CONFIG_DIR=str(home / ".claude"),
                   CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1")

        def plugin(*args):
            run = subprocess.run([str(Path(claude).absolute()), "--bare", "plugin", *args],
                                 cwd=home, env=env, stdin=subprocess.DEVNULL,
                                 capture_output=True, text=True, timeout=30)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            return run.stdout

        marketplace = Path(__file__).resolve().parents[2]
        plugin_id = "pipeline@claude-kit"
        plugin("marketplace", "add", str(marketplace))
        plugin("install", plugin_id)
        details = plugin("details", plugin_id)
        inventory = re.search(r"^\s*Skills \(\d+\) +(.+)$", details, re.MULTILINE)
        self.assertIsNotNone(inventory, details)
        self.assertGreaterEqual(set(inventory.group(1).split(", ")), {"ui-design", *UI_WORKFLOWS})

        installed = next(item for item in json.loads(plugin("list", "--json")) if item["id"] == plugin_id)
        self.assertTrue(installed["enabled"], f"{plugin_id} is disabled")
        root = Path(installed.get("readFromFolder") or installed["installPath"])
        for command in UI_WORKFLOWS:
            with self.subTest(command=command):
                workflow = (root / f"commands/{command}.md").read_text()
                self.assert_ui_step_order(workflow, command, "${CLAUDE_PLUGIN_ROOT}/skills/ui-design/SKILL.md",
                                          "/pipeline:review")

    def test_updates_its_own_outputs_and_keeps_user_edits(self):
        self.run_installer()
        role = self.agents / "project-editor.toml"
        self.role.write_text(self.role.read_text().replace("draft", "chapter"))
        self.run_installer("--check", status=1)
        self.run_installer()
        self.assertIn("chapter", role.read_text())
        role.write_text(role.read_text().replace("chapter", "book"))
        command = self.skills / "pipeline-review/SKILL.md"
        command.write_text("personal")
        self.run_installer()
        self.assertEqual(command.read_text(), "personal")
        self.assertIn("book", role.read_text())

    def test_only_the_unchanged_legacy_review_import_is_upgraded(self):
        plugin = Path(__file__).resolve().parents[2] / "plugins/pipeline"
        header, body = (plugin / "commands/review.md").read_text().split("\n---\n", 1)
        fields = dict(line.split(": ", 1) for line in header.splitlines()[1:])
        description = json.loads(fields["description"]).replace("'", "''")
        hint = json.loads(fields["argument-hint"])
        body = re.sub(r"/(pipeline|vault):([a-z-]+)\b", r"$\1-\2", body.replace("${CLAUDE_PLUGIN_ROOT}", str(plugin)))
        old = (f"---\nname: pipeline-review\ndescription: '{description}'\n---\n\n"
               f"Use the arguments from the current request wherever the workflow refers to `$ARGUMENTS`. {hint}\n\n{body}")
        review = self.skills / "pipeline-review/SKILL.md"
        review.parent.mkdir(parents=True)
        review.write_text(old.replace("description: ", "description: My "))
        self.run_installer()
        self.assertIn("description: My ", review.read_text())
        review.write_text(old)
        self.run_installer("--check", status=1)
        self.run_installer()
        self.assertNotIn("Workflow({", review.read_text())
        self.run_installer("--check")

    def test_codex_pipeline_contract_and_opt_in_hooks_preserve_other_handlers(self):
        target = self.root / "profile/hooks.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        other = {"matcher": "Bash", "hooks": [{"type": "command", "command": "custom-check"}]}
        target.write_text(json.dumps({"hooks": {"PreToolUse": [other]}}))
        self.run_installer("--hooks", "--check", status=1)
        self.run_installer("--hooks")
        self.run_installer("--hooks", "--check")
        hooks = json.loads(target.read_text())["hooks"]
        self.assertEqual(hooks["PreToolUse"][0], other)
        for event in ("PreToolUse", "PostToolUse"):
            added = [h for h in hooks[event] if h["matcher"] == "^apply_patch$"]
            self.assertEqual(len(added), 1)
            self.assertIn("codex.py", added[0]["hooks"][0]["command"])
        for name in ("pipeline-feature", "pipeline-review", "pipeline-bug-fix"):
            text = (self.skills / name / "SKILL.md").read_text()
            self.assertIn('fork_turns="none"', text)
            self.assertIn("pipeline-run mark", text)
            self.assertIn("--pipeline " + name[len("pipeline-"):], text)
            self.assertIn("pipeline-run gate", text)
            self.assertNotIn('model: "opus"', text)
        self.assertIn("--light", (self.skills / "pipeline-review/SKILL.md").read_text())

    def test_codex_routes_have_explicit_defaults_and_task_overrides(self):
        self.run_installer()
        for role, model, effort in (
            ("feature-implementer", "gpt-6.2-sol", "high"),
            ("feature-implementer-routine", "gpt-6.2-sol", "medium"),
            ("feature-implementer-strong", "gpt-6.2-sol", "xhigh"),
            ("feature-implementer-escalation", "gpt-6.3-astra", "high"),
            ("devils-advocate-m", "gpt-6.2-sol", "high"),
            ("code-reviewer-ac", "gpt-6.3-astra", "high"),
            ("code-reviewer-s", "gpt-6.2-sol", "high"),
            ("finding-verifier-strong", "gpt-6.2-sol", "xhigh"),
            ("feature-contract-writer", "gpt-6.3-astra", "high"),
            ("devils-advocate", "gpt-6.3-astra", "high"),
            ("code-reviewer", "gpt-6.2-sol", "xhigh"),
            ("finding-verifier", "gpt-6.2-sol", "medium"),
            ("test-judge", "gpt-6.2-sol", "high"),
            ("wiki-updater", "gpt-6.1-terra", "medium"),
        ):
            text = (self.agents / (role + ".toml")).read_text()
            self.assertIn(f'model = "{model}"', text)
            self.assertIn(f'model_reasoning_effort = "{effort}"', text)
            self.assertNotRegex(text, r"(?i)\b(opus|sonnet)\b")
        feature = (self.skills / "pipeline-feature/SKILL.md").read_text()
        self.assertIn("feature-implementer-strong (gpt-6.2-sol xhigh)", feature)
        self.assertIn("feature-implementer-routine (gpt-6.2-sol medium)", feature)
        self.assertIn("feature-implementer-escalation (gpt-6.3-astra high)", feature)
        self.assertNotIn("Inherit the configured model", feature)
        self.assertIn("exact agent_type from the Codex routes", feature)
        self.assertIn("**M:** `devils-advocate-m`", feature)
        self.assertNotIn("explicit model and reasoning_effort", feature)
