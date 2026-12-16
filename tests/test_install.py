#!/usr/bin/env python3
"""Tests for install.sh, run the way a person runs it, in a fake home directory.

Each test copies this clone into a temporary directory and runs its installer with `HOME` pointing at
a fresh directory and a search path whose `claude`, `npm` and `node` are stand-ins: `claude` keeps
marketplaces and plugins in a JSON file and logs every call, `npm ci` writes the hidden lockfile a
real install leaves, `node` reports the major version a test chooses. Nothing reaches the network or
this machine's own configuration.

Run from the kit root: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Dict, List, Optional

KIT = Path(__file__).resolve().parent.parent
FAKES = Path(__file__).resolve().parent / "fakes"
PLUGINS = ["architecture", "pipeline", "qa", "docs", "guards", "vault", "board-queue"]
STACK_PLUGINS = ["symfony", "magento2"]
QUEUE_SHIMS = ["board-queue", "board-queue-mcp"]
VAULT_SHIMS = ["find-vault", "vault-check", "vault-capture", "vault-search", "vault-merge"]
PIPELINE_SHIMS = ["pipeline-decide", "pipeline-progress", "pipeline-qa", "pipeline-suite", "pipeline-run", "pipeline-review-codex"]
SHIMS = QUEUE_SHIMS + VAULT_SHIMS + PIPELINE_SHIMS

NPM = """#!/bin/sh
# npm ci --prefix DIR …: leaves the hidden lockfile a real install writes, and logs the call.
printf '%s\\n' "$*" >> "$FAKE_NPM_LOG"
[ "$1" = ci ] && [ "$2" = --prefix ] || exit 1
mkdir -p "$3/node_modules"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); d["packages"].pop("", None); json.dump(d, open(sys.argv[2], "w"))' \\
  "$3/package-lock.json" "$3/node_modules/.package-lock.json"
"""
NODE = """#!/bin/sh
# node -p …: the major version the test chose; node --version: the same, spelled as node does.
case "$1" in
  -p) echo "$FAKE_NODE_MAJOR" ;;
  --version) echo "v$FAKE_NODE_MAJOR.0.0" ;;
  *) exit 1 ;;
esac
"""
MUTATING = (("plugin", "marketplace", "add"), ("plugin", "install"), ("plugin", "enable"))


def copy_kit(where: Path) -> Path:
    clone = where / "claude-kit"
    shutil.copytree(KIT, clone, symlinks=True,
                    ignore=shutil.ignore_patterns(".git", "node_modules", "__pycache__", ".DS_Store"))
    return clone


def snapshot(root: Path) -> Dict[str, bytes]:
    """Every file and link under `root`, by relative path, with its content or link target."""
    found: Dict[str, bytes] = {}
    for path in sorted(root.rglob("*")):
        key = str(path.relative_to(root))
        if path.is_symlink():
            found[key] = b"-> " + os.readlink(path).encode()
        elif path.is_file():
            found[key] = path.read_bytes()
    return found


class InstallTests(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name).resolve()
        self.clone = copy_kit(self.tmp)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        shutil.copy2(FAKES / "claude", self.bin / "claude")
        for name, text in (("npm", NPM), ("node", NODE)):
            (self.bin / name).write_text(text, encoding="utf-8")
            (self.bin / name).chmod(0o755)
        self.state = self.tmp / "claude-state.json"
        self.claude_log = self.tmp / "claude.log"
        self.npm_log = self.tmp / "npm.log"
        self.env = {
            "HOME": str(self.home), "PATH": "%s:/usr/bin:/bin" % self.bin, "TMPDIR": str(self.tmp),
            "FAKE_CLAUDE_STATE": str(self.state), "FAKE_CLAUDE_LOG": str(self.claude_log),
            "FAKE_NPM_LOG": str(self.npm_log), "FAKE_NODE_MAJOR": "26", "PYTHONDONTWRITEBYTECODE": "1",
        }

    def install(self, *args: str, env: Optional[Dict[str, str]] = None) -> subprocess.CompletedProcess:
        return subprocess.run([str(self.clone / "install.sh"), *args], capture_output=True, text=True,
                              env=env or self.env, cwd=str(self.tmp), timeout=120)

    def claude_state(self) -> dict:
        return json.loads(self.state.read_text(encoding="utf-8")) if self.state.exists() else {}

    def claude_calls(self) -> List[List[str]]:
        if not self.claude_log.exists():
            return []
        return [line.split("\t") for line in self.claude_log.read_text(encoding="utf-8").splitlines()]

    def mutating_calls(self) -> List[List[str]]:
        return [call for call in self.claude_calls() if any(tuple(call[:len(m)]) == m for m in MUTATING)]

    def enabled(self) -> List[str]:
        return sorted(p["id"] for p in self.claude_state().get("plugins", []) if p["enabled"] and p["scope"] == "user")

    def policy_file(self) -> Path:
        return self.home / ".config" / "claude-kit" / "policies.toml"

    def memory(self) -> str:
        path = self.home / ".claude" / "CLAUDE.md"
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def test_a_check_in_a_fresh_home_reports_every_step_and_writes_nothing(self) -> None:
        done = self.install("--check")

        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        out = done.stdout
        for expected in ("would write board-queue", "would run npm ci", "would add %s as the marketplace claude-kit" % self.clone,
                         "would install and enable vault@claude-kit", "would add @", "would write %s" % self.policy_file()):
            self.assertIn(expected, out)
        self.assertEqual(snapshot(self.home), {})
        self.assertEqual(self.mutating_calls(), [])
        self.assertFalse((self.clone / "plugins" / "board-queue" / "node_modules").exists())

    def test_install_does_every_step_and_a_second_run_changes_nothing(self) -> None:
        done = self.install()

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        for name in SHIMS:
            self.assertTrue(os.access(self.home / ".local" / "bin" / name, os.X_OK), name)
        self.assertTrue((self.clone / "plugins" / "board-queue" / "node_modules" / ".package-lock.json").is_file())
        self.assertEqual(self.claude_state()["marketplaces"][0]["path"], str(self.clone))
        self.assertEqual(self.enabled(), sorted("%s@claude-kit" % p for p in PLUGINS))
        self.assertIn(["plugin", "marketplace", "add", str(self.clone), "--scope", "user"], self.claude_calls())
        self.assertIn(["plugin", "install", "board-queue@claude-kit", "--scope", "user"], self.claude_calls())
        memory = self.memory()
        self.assertEqual(memory.count("CLAUDE.standards.md"), 1)
        for stack in STACK_PLUGINS:
            self.assertNotIn("CLAUDE.standards.%s.md" % stack, memory)
        policies = self.policy_file().read_text(encoding="utf-8")
        self.assertIn("forbid_assistant_commit_trailers = false\n", policies)
        self.assertIn("github_rest_only = false\n", policies)
        self.assertIn("secret_readers = []\n", policies)
        home_after, kit_after = snapshot(self.home), snapshot(self.clone)
        self.claude_log.unlink()
        self.npm_log.unlink()

        checked = self.install("--check")
        again = self.install()

        self.assertEqual(checked.returncode, 0, checked.stdout)
        self.assertIn("RESULT: everything is installed.", checked.stdout)
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertEqual(self.mutating_calls(), [])
        self.assertFalse(self.npm_log.exists())
        self.assertEqual(snapshot(self.home), home_after)
        self.assertEqual(snapshot(self.clone), kit_after)

    def test_no_stack_plugin_is_enabled_by_default_and_the_way_to_add_one_is_printed(self) -> None:
        checked = self.install("--check")
        done = self.install()

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        for out in (checked.stdout, done.stdout):
            self.assertIn("stack plugins not enabled: symfony magento2 (add the one your project runs on with --stack NAME)", out)
        for stack in STACK_PLUGINS:
            self.assertNotIn("%s@claude-kit" % stack, self.enabled())
            self.assertFalse(any("%s@claude-kit" % stack in call for call in self.mutating_calls()), stack)

    def test_a_named_stack_is_enabled_with_its_standards_and_the_other_is_not(self) -> None:
        checked = self.install("--check", "--stack", "symfony")
        done = self.install("--stack", "symfony")

        self.assertEqual(checked.returncode, 1, checked.stdout + checked.stderr)
        self.assertIn("would install and enable symfony@claude-kit", checked.stdout)
        self.assertIn("would add @%s" % (self.clone / "plugins" / "symfony" / "standards" / "CLAUDE.standards.symfony.md"),
                      checked.stdout)
        self.assertNotIn("magento2@claude-kit", checked.stdout)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.enabled(), sorted("%s@claude-kit" % p for p in PLUGINS + ["symfony"]))
        self.assertIn("stack plugins not enabled: magento2", done.stdout)
        memory = self.memory()
        self.assertEqual(memory.count("CLAUDE.standards.md"), 1)
        self.assertEqual(memory.count("CLAUDE.standards.symfony.md"), 1)
        self.assertNotIn("CLAUDE.standards.magento2.md", memory)

        again = self.install("--check", "--stack", "symfony")

        self.assertEqual(again.returncode, 0, again.stdout)
        self.assertIn("imports @%s" % (self.clone / "plugins" / "symfony" / "standards" / "CLAUDE.standards.symfony.md"),
                      again.stdout)

    def test_both_stacks_can_be_named(self) -> None:
        done = self.install("--stack", "symfony,magento2")

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.enabled(), sorted("%s@claude-kit" % p for p in PLUGINS + STACK_PLUGINS))
        self.assertNotIn("stack plugins not enabled", done.stdout)
        memory = self.memory()
        for stack in STACK_PLUGINS:
            self.assertEqual(memory.count("CLAUDE.standards.%s.md" % stack), 1, stack)

    def test_a_stack_the_marketplace_does_not_have_is_refused(self) -> None:
        for name in ("nonesuch", "pipeline"):
            done = self.install("--stack", name)

            self.assertEqual(done.returncode, 2, name)
            self.assertIn("no stack plugin is named %s (stack plugins: symfony magento2)" % name, done.stderr)
        self.assertEqual(self.claude_calls(), [])
        self.assertEqual(self.memory(), "")

    def test_plugins_without_a_stack_import_no_stack_standards(self) -> None:
        done = self.install("--plugins", "architecture,guards", "--skip-npm")

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.enabled(), ["architecture@claude-kit", "guards@claude-kit"])
        memory = self.memory()
        self.assertEqual(memory.count("CLAUDE.standards.md"), 1)
        for stack in STACK_PLUGINS:
            self.assertNotIn("CLAUDE.standards.%s.md" % stack, memory)

    def test_plugins_naming_a_stack_import_its_standards(self) -> None:
        done = self.install("--plugins", "architecture,magento2", "--stack", "symfony")

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("--stack is left aside", done.stderr)
        self.assertNotIn("stack plugins not enabled", done.stdout)
        self.assertEqual(self.enabled(), ["architecture@claude-kit", "magento2@claude-kit"])
        memory = self.memory()
        self.assertEqual(memory.count("CLAUDE.standards.magento2.md"), 1)
        self.assertNotIn("CLAUDE.standards.symfony.md", memory)

    def test_a_policy_file_that_exists_is_never_overwritten(self) -> None:
        self.policy_file().parent.mkdir(parents=True)
        self.policy_file().write_text("forbid_assistant_commit_trailers = true\n", encoding="utf-8")

        done = self.install()

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.policy_file().read_text(encoding="utf-8"), "forbid_assistant_commit_trailers = true\n")

    def test_a_disabled_plugin_is_enabled_rather_than_installed_again(self) -> None:
        self.assertEqual(self.install().returncode, 0)
        state = self.claude_state()
        for plugin in state["plugins"]:
            if plugin["id"] == "qa@claude-kit":
                plugin["enabled"] = False
        self.state.write_text(json.dumps(state), encoding="utf-8")
        self.claude_log.unlink()

        checked = self.install("--check")
        done = self.install()

        self.assertEqual(checked.returncode, 1)
        self.assertIn("would enable qa@claude-kit", checked.stdout)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual(self.mutating_calls(), [["plugin", "enable", "qa@claude-kit", "--scope", "user"]])

    def test_a_marketplace_of_the_same_name_from_elsewhere_is_refused(self) -> None:
        elsewhere = copy_kit(self.tmp / "other")
        self.state.write_text(json.dumps({"marketplaces": [{"name": "claude-kit", "source": "directory",
                                                            "path": str(elsewhere)}], "plugins": []}), encoding="utf-8")

        checked = self.install("--check")
        done = self.install()

        self.assertEqual(checked.returncode, 2, checked.stdout)
        self.assertEqual(done.returncode, 2, done.stdout)
        self.assertIn("already comes from %s" % elsewhere, done.stdout)
        self.assertEqual(self.mutating_calls(), [])
        self.assertFalse((self.home / ".claude" / "CLAUDE.md").exists())

    def test_node_is_required_only_when_board_queue_is_chosen(self) -> None:
        self.env["FAKE_NODE_MAJOR"] = "24"

        without = self.install("--plugins", "architecture,qa")
        refused = self.install("--check")

        self.assertEqual(without.returncode, 0, without.stdout + without.stderr)
        self.assertEqual(self.enabled(), ["architecture@claude-kit", "qa@claude-kit"])
        self.assertNotIn("node", without.stdout.split("== Prerequisites")[1].split("==")[0])
        self.assertEqual(refused.returncode, 2, refused.stdout)
        self.assertIn("board-queue needs 26 or newer", refused.stdout)

    def test_a_plugin_the_marketplace_does_not_list_is_refused(self) -> None:
        done = self.install("--plugins", "architecture,nonesuch")

        self.assertEqual(done.returncode, 2)
        self.assertIn("lists no plugin named nonesuch", done.stderr)
        self.assertEqual(self.claude_calls(), [])

    def test_skip_npm_leaves_the_dependencies_alone(self) -> None:
        done = self.install("--skip-npm")

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertFalse(self.npm_log.exists())
        self.assertIn("left alone (--skip-npm)", done.stdout)

    def test_standards_written_inline_refuse_the_import_and_stop_the_run(self) -> None:
        memory = self.home / ".claude" / "CLAUDE.md"
        memory.parent.mkdir()
        memory.write_text("# Mine\n\n## Tests run code\n\nInline.\n", encoding="utf-8")

        done = self.install()

        self.assertEqual(done.returncode, 2, done.stdout)
        self.assertIn("cannot take the import as it is", done.stdout)
        self.assertEqual(memory.read_text(encoding="utf-8"), "# Mine\n\n## Tests run code\n\nInline.\n")
        self.assertFalse(self.policy_file().exists())

    def test_a_file_in_a_shims_place_that_the_kit_did_not_write_is_refused(self) -> None:
        mine = self.home / ".local" / "bin" / "find-vault"
        mine.parent.mkdir(parents=True)
        mine.write_text("#!/bin/sh\necho mine\n", encoding="utf-8")

        done = self.install()

        self.assertEqual(done.returncode, 2, done.stdout)
        self.assertIn("was not written by this script", done.stdout)
        self.assertEqual(mine.read_text(encoding="utf-8"), "#!/bin/sh\necho mine\n")
        self.assertEqual(self.mutating_calls(), [])

    def test_the_shims_of_plugins_left_out_are_not_written(self) -> None:
        chosen = ("--plugins", "architecture,guards,vault", "--skip-npm")

        done = self.install(*chosen)
        checked = self.install("--check", *chosen)

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        for name in VAULT_SHIMS:
            self.assertTrue(os.access(self.home / ".local" / "bin" / name, os.X_OK), name)
        for name in QUEUE_SHIMS + PIPELINE_SHIMS:
            self.assertFalse(os.path.lexists(self.home / ".local" / "bin" / name), name)
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        self.assertIn("RESULT: everything is installed.", checked.stdout)

    def test_a_file_in_the_place_of_a_shim_of_a_plugin_left_out_does_not_stop_the_install(self) -> None:
        mine = self.home / ".local" / "bin" / "board-queue"
        mine.parent.mkdir(parents=True)
        mine.write_text("#!/bin/sh\necho mine\n", encoding="utf-8")

        done = self.install("--plugins", "architecture,vault", "--skip-npm")

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(mine.read_text(encoding="utf-8"), "#!/bin/sh\necho mine\n")
        self.assertEqual(self.enabled(), ["architecture@claude-kit", "vault@claude-kit"])

    def test_a_shim_written_for_a_plugin_no_longer_chosen_is_left_as_it_is(self) -> None:
        self.assertEqual(self.install().returncode, 0)
        queue_shims = {name: (self.home / ".local" / "bin" / name).read_bytes() for name in QUEUE_SHIMS}

        checked = self.install("--check", "--plugins", "architecture,vault", "--skip-npm")
        done = self.install("--plugins", "architecture,vault", "--skip-npm")

        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual({name: (self.home / ".local" / "bin" / name).read_bytes() for name in QUEUE_SHIMS},
                         queue_shims)

    def test_a_dangling_link_in_a_shims_place_is_refused_and_kept(self) -> None:
        link = self.home / ".local" / "bin" / "find-vault"
        link.parent.mkdir(parents=True)
        link.symlink_to(self.tmp / "nowhere")

        checked = self.install("--check")
        done = self.install()

        self.assertEqual(checked.returncode, 2, checked.stdout)
        self.assertEqual(done.returncode, 2, done.stdout)
        self.assertIn("was not written by this script", done.stdout)
        self.assertEqual(os.readlink(link), str(self.tmp / "nowhere"))
        self.assertEqual(self.mutating_calls(), [])

    def test_a_dangling_link_at_the_policy_file_is_left_as_it_is(self) -> None:
        link = self.policy_file()
        link.parent.mkdir(parents=True)
        link.symlink_to(self.tmp / "dotfiles" / "policies.toml")

        checked = self.install("--check")
        done = self.install()

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue(link.is_symlink(), "the link was replaced")
        self.assertEqual(os.readlink(link), str(self.tmp / "dotfiles" / "policies.toml"))
        self.assertFalse((self.tmp / "dotfiles").exists(), "nothing is written through the link")
        self.assertNotIn("would write %s" % link, checked.stdout)

    def test_an_unset_home_is_refused_by_a_check_and_by_an_install(self) -> None:
        env = dict(self.env)
        del env["HOME"]

        checked = self.install("--check", env=env)
        done = self.install(env=env)

        for run in (checked, done):
            self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
            self.assertIn("HOME is not set", run.stderr)
            self.assertNotIn("unbound variable", run.stdout + run.stderr)
        self.assertEqual(self.mutating_calls(), [])

    def test_a_shim_step_that_stops_without_its_report_is_a_refusal_not_work_to_do(self) -> None:
        crashing = self.clone / "bin" / "install-shims.sh"
        crashing.write_text("#!/bin/sh\necho 'install-shims.sh: line 9: X: unbound variable' >&2\nexit 1\n",
                            encoding="utf-8")

        checked = self.install("--check")
        done = self.install()

        self.assertEqual(checked.returncode, 2, checked.stdout)
        self.assertIn("unbound variable", checked.stdout)
        self.assertIn("  FAIL  bin/install-shims.sh stopped before it finished", checked.stdout)
        self.assertEqual(done.returncode, 2, done.stdout)
        self.assertEqual(self.mutating_calls(), [])

    def test_a_check_whose_own_step_breaks_is_a_refusal_not_work_to_do(self) -> None:
        queue = self.clone / "plugins" / "board-queue"
        (queue / "package-lock.json").write_text('{"packages": []}\n', encoding="utf-8")
        (queue / "node_modules").mkdir()
        (queue / "node_modules" / ".package-lock.json").write_text('{"packages": {}}\n', encoding="utf-8")

        checked = self.install("--check")

        self.assertEqual(checked.returncode, 2, checked.stdout + checked.stderr)
        self.assertIn("RESULT: the installer stopped before it finished", checked.stdout)
        self.assertNotIn("would run npm ci", checked.stdout)


if __name__ == "__main__":
    unittest.main()
