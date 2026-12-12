#!/usr/bin/env python3
"""Install Codex skills and agent roles from this kit without replacing personal copies."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys

KIT = Path(__file__).resolve().parents[1]
PLUGINS = KIT / "plugins"
GUIDE = ("Use the current request for $ARGUMENTS. Use the available Codex tools, permissions and "
         "inherited model settings. For Claude-only workflows, carry out the documented steps "
         "with the corresponding Codex roles and report any check you cannot run.")


def source(path, plugin):
    header, body = path.read_text().split("\n---\n", 1)
    # Command and role descriptions in this kit are single-line scalars.
    value = next(line[13:].strip() for line in header.splitlines() if line.startswith("description: "))
    if value.startswith('"'):
        value = json.loads(value)
    if value in ("", ">", "|"):
        raise ValueError(f"Expected a single-line description in {path}")
    body = body.replace("${CLAUDE_PLUGIN_ROOT}", str(plugin))
    body = re.sub(r"/(pipeline|vault):([a-z-]+)\b", r"$\1-\2", body)
    return value.replace("<", "[").replace(">", "]"), body


def entries(project, skills, agents, agent_prefix):
    for plugin in ("architecture", "symfony", "qa", "pipeline"):
        for skill in sorted((PLUGINS / plugin / "skills").glob("*/SKILL.md")):
            yield skills / skill.parent.name, skill.parent
    for plugin in ("pipeline", "vault"):
        for command in sorted((PLUGINS / plugin / "commands").glob("*.md")):
            name = plugin + "-" + command.stem
            description, body = source(command, PLUGINS / plugin)
            yield skills / name / "SKILL.md", (
                f"---\nname: {name}\ndescription: {json.dumps(description, ensure_ascii=False)}\n---\n\n"
                f"{GUIDE}\n{body}")
    sources = [(PLUGINS / plugin, "") for plugin in ("pipeline", "vault")]
    if project:
        sources.append((project / ".claude", agent_prefix))
    for plugin, prefix in sources:
        for role in sorted((plugin / "agents").glob("*.md")):
            name = prefix + role.stem
            description, body = source(role, plugin)
            fields = dict(name=name, description=description, developer_instructions=GUIDE + "\n" + body)
            yield agents / (name + ".toml"), "".join(
                f"{key} = {json.dumps(value, ensure_ascii=False)}\n" for key, value in fields.items())


def managed(text, prefix):
    digest = hashlib.sha256(text.encode()).hexdigest()
    marker = f"claude-kit codex {digest}"
    return f"# {marker}\n{text}" if prefix == ".toml" else f"{text}\n<!-- {marker} -->\n"


def install(path, value, check):
    if isinstance(value, Path):
        if (path / "SKILL.md").is_file():
            return False
    else:
        text = managed(value, path.suffix)
        if path.is_file():
            current = path.read_text()
            if current == text:
                return False
            original = (current.partition("\n")[2] if path.suffix == ".toml"
                        else current.rpartition("\n<!-- ")[0])
            if path.is_symlink() or current != managed(original, path.suffix):
                print(f"Keeping personal copy {path}")
                return False
    if path.is_symlink() or (path.exists() and (isinstance(value, Path) or not path.is_file())):
        raise ValueError(f"Cannot install over {path}")
    if check:
        print(f"Pending {path}")
        return True
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(value, Path):
        path.symlink_to(value, target_is_directory=True)
    else:
        path.write_text(text)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, help="Checkout containing .claude/agents")
    parser.add_argument("--agent-prefix", default="project-")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    skills = Path.home() / ".agents/skills"
    agents = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "agents"
    if not re.fullmatch(r"[a-z0-9-]+", args.agent_prefix):
        parser.error("Use a lowercase agent prefix with letters, digits or hyphens.")
    files = list(entries(args.project, skills, agents, args.agent_prefix))
    changed = sum(install(path, value, args.check) for path, value in files)
    print(f"Codex skills and roles: {len(files)} checked, {changed} pending." if args.check else
          f"Codex skills and roles: {len(files)} checked, {changed} installed.")
    return int(args.check and changed > 0)


if __name__ == "__main__":
    sys.exit(main())
