"""Install in an empty profile, then check the boundaries around personal files."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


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
        self.assertNotIn("${CLAUDE_PLUGIN_ROOT}", review)
        self.assertIn("$pipeline-bug-fix", (self.skills / "pipeline-feature/SKILL.md").read_text())
        self.assertIn("developer_instructions", (self.agents / "feature-implementer.toml").read_text())
        self.assertTrue((self.agents / "wiki-updater.toml").is_file())
        self.assertIn("Read my draft", (self.agents / "project-editor.toml").read_text())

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
