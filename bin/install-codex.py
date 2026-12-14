#!/usr/bin/env python3
"""Install Codex skills and agent roles from this kit without replacing personal copies."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import sys

KIT = Path(__file__).resolve().parents[1]
PLUGINS = KIT / "plugins"
GUIDE = ("Use the current request for $ARGUMENTS. Use the available Codex tools, permissions and "
         "inherited model settings. For Claude-only workflows, carry out the documented steps "
         "with the corresponding Codex roles and report any check you cannot run.")


def review_in_codex(body, plugin):
    """Keep the shared scope, argument contract, triage and reporting around the Codex host."""
    phase = body[body.index("## Phase 2 "):body.index("## Phase 3 ")]
    args = phase[phase.index("   - `mode`"):phase.index("The script builds each reviewer")].strip()
    rules = phase[phase.index("**The decision model's rules check**"):].split("\n\n", 1)[0]
    guide = (plugin / "workflows/codex.md").read_text()
    guide = guide.replace("{{rules}}", rules).replace("{{arguments}}", args)
    body = body.replace(phase, guide + "\n")
    delta = body[body.index("5. **Delta pass.**"):body.index("6. **The gates beside the delta pass.**")]
    body = body.replace(delta, """5. **Delta pass.** After fixing the findings, save the delta with
   `post_fix=$(sh "$(git rev-parse --git-path review-snap.sh)" <scratchpad>/strays.txt)`, then
   `git -c core.quotePath=false diff -M --no-ext-diff --no-color --src-prefix=a/ --dst-prefix=b/ <CP> "$post_fix" > <scratchpad>/delta.diff`.
   Save the post-fix tree id with the argument file.
   Copy the wave arguments to `<scratchpad>/delta-1.json`. Use `mode: "delta"`, `round: 1`, `builtin: false`,
   the new diff, base CP, the updated scope and `brief.already_reported` listing absolute paths to all earlier
   results. Remove rules_leads. Run `pipeline-review-codex <scratchpad>/delta-1.json --tree=<post-fix-tree>`. Triage
   `review-delta-1.json` as in Phase 3. Use round 2 and a separate argument file for a second delta.
""")
    return body.split("## Cost, so the user can object", 1)[0]


def old_pipeline_import(path, text):
    """Migrate only byte-identical legacy imports from this clone."""
    if path.parent.name not in ("pipeline-feature", "pipeline-bug-fix", "pipeline-review", "pipeline-tighten-tests") or path.name != "SKILL.md":
        return False
    plugin = PLUGINS / "pipeline"
    command = plugin / "commands" / (path.parent.name[len("pipeline-"):] + ".md")
    description, body = source(command, plugin, codex_review=False)
    hint = next(line for line in command.read_text().splitlines() if line.startswith("argument-hint: "))
    quoted = description.replace("'", "''")
    return text == (f"---\nname: {path.parent.name}\ndescription: '{quoted}'\n---\n\n"
                    "Use the arguments from the current request wherever the workflow refers to `$ARGUMENTS`. "
                    f"{json.loads(hint.split(': ', 1)[1])}\n\n{body}")


def source(path, plugin, codex_review=True):
    header, body = path.read_text().split("\n---\n", 1)
    # Command and role descriptions in this kit are single-line scalars.
    value = next(line[13:].strip() for line in header.splitlines() if line.startswith("description: "))
    if value.startswith('"'):
        value = json.loads(value)
    if value in ("", ">", "|"):
        raise ValueError(f"Expected a single-line description in {path}")
    if codex_review and path == PLUGINS / "pipeline/commands/review.md":
        body = review_in_codex(body, plugin)
    body = body.replace("${CLAUDE_PLUGIN_ROOT}", str(plugin))
    body = re.sub(r"/(pipeline|vault):([a-z-]+)\b", r"$\1-\2", body)
    return value.replace("<", "[").replace(">", "]"), body


ASTRA = "gpt-6.3-astra"
SOL = "gpt-6.2-sol"
TERRA = "gpt-6.1-terra"
ROLE_DEFAULTS = {
    "devils-advocate": (ASTRA, "high"),
    "feature-contract-writer": (ASTRA, "high"),
    "feature-implementer": (SOL, "high"),
    "code-reviewer": (SOL, "xhigh"),
    "finding-verifier": (SOL, "medium"),
    "test-judge": (SOL, "high"),
    "docs-updater": (TERRA, "high"),
    "wiki-updater": (TERRA, "medium"),
}
# Codex locks the model and effort of a pinned role at launch.
ROLE_VARIANTS = {
    "feature-implementer": [("routine", SOL, "medium"), ("strong", SOL, "xhigh"), ("escalation", ASTRA, "high")],
    "devils-advocate": [("m", SOL, "high")],
    "code-reviewer": [("s", SOL, "high"), ("ac", ASTRA, "high")],
    "finding-verifier": [("strong", SOL, "xhigh")],
}
ROLE_DESCRIPTIONS = {
    "feature-implementer": "Implement one reviewed plan task with tests and targeted gates. Use the pipeline's task difficulty and escalation rules.",
    "feature-contract-writer": "Write declarations and failing contract tests for one planned split task. Leave production implementation to the implementer.",
    "code-reviewer": "Review a change read-only through lens A, B, C or delta and report only findings with a failure scenario.",
    "finding-verifier": "Independently verify proposed findings against the checkout and report verdicts with evidence. Read-only.",
    "test-judge": "Judge or defend test cases against the test-value rubric, with a defect scenario and quoted evidence for each verdict.",
}
CODEX_GUIDE = GUIDE.replace("inherited model settings", "the explicit Codex routes below")
ROUTES = """
Use fork_turns="none" and select the exact agent_type below. Omit model and reasoning_effort
overrides for pinned roles. These routes take precedence over base role names in the phases.
Plan in the main session (recommended gpt-6.3-astra high, medium for S). Flag a mismatch without changing the user profile.
- M: devils-advocate-m (gpt-6.2-sol high). L: devils-advocate (gpt-6.3-astra high). Skip for S.
- Contracts: feature-contract-writer (gpt-6.3-astra high).
- Routine M: feature-implementer-routine (gpt-6.2-sol medium).
- Routine L and split implementation: feature-implementer (gpt-6.2-sol high).
- Strong: feature-implementer-strong (gpt-6.2-sol xhigh).
- Escalation: start a fresh feature-implementer-escalation (gpt-6.3-astra high).
- Run review waves through the CLI host. For direct calls use code-reviewer-ac for A and C
  (gpt-6.3-astra high), code-reviewer-s for S lens B (gpt-6.2-sol high), code-reviewer
  for M/L lens B and delta (gpt-6.2-sol xhigh).
- Use finding-verifier (gpt-6.2-sol medium), finding-verifier-strong for L or Critical (gpt-6.2-sol xhigh).
- Use test-judge (gpt-6.2-sol high). If a different model is explicitly requested, use an unpinned
  default agent with the same test-judge instructions and requested model, effort high.
- Use docs-updater and wiki-updater including project variants (gpt-6.1-terra high and medium respectively).
If a model is unavailable, report the failed route before spending on a more expensive model.
"""


def role_fields(name, description, body):
    role = next((r for r in ROLE_DEFAULTS if name == r or name.endswith("-" + r)), None)
    if not role:
        return dict(name=name, description=description, developer_instructions=GUIDE + "\n" + body)
    model, effort = ROLE_DEFAULTS[role]
    body = body.replace("an Opus contract writer", "a contract writer").replace("an Opus implementer", "a strong implementer")
    fields = dict(name=name, description=ROLE_DESCRIPTIONS.get(role, description), model=model,
                  model_reasoning_effort=effort, developer_instructions=body)
    if role in ("code-reviewer", "finding-verifier", "devils-advocate"):
        fields["sandbox_mode"] = "read-only"
    return fields


RUN_GUIDE = """
## Codex execution

Use one private scratch directory outside the checkout per run. At the start and each phase transition,
run `pipeline-run mark <scratch> <phase-name>`. Keep nested review directories under the same scratch root.
On the first mark add `--pipeline PIPELINE_KIND` and, when available, `--task <short-ticket-id>`.
Use only short identifiers, never task text. Mark `approval` immediately before waiting for a user decision
and mark the resumed phase when the reply arrives. Finishing archives metrics locally outside the checkout.
The coordinator alone marks phases. Use the same root after a restart. Mark the resumed phase. Only the outer coordinator finishes the run.
For the final report run `pipeline-run report <scratch> --finish` once, after all child processes finish. Include elapsed time, token counts, unknown
usage and estimated API cost by phase. Supply `--cli-model` only if the CLI profile model is known.
Report missing records as unknown. Do not equate API estimates with subscription charges.

Spawn each specialist with `fork_turns="none"` and the corresponding Codex role. Give only the checkout,
scope, relevant task file, acceptance criteria, contracts, allowed files, commands and evidence paths.
Keep independent reviewers blind to the implementation plan. Never send a transcript or another agent's
reasoning. Return short findings and paths to evidence. Keep long logs in scratch and inspect relevant
lines. Use the same agent for follow-ups on the same route.
""" + ROUTES + """
Use the repository's rules for worktrees and concurrency.

Run deterministic checks through `pipeline-run gate <scratch> <unique-gate-name> --runtime <fingerprint> -- <command> [args...]`.
Fingerprint the actual tool versions, dependency state, options and every input outside version control.
This saves a log and reuses a successful check only with identical inputs in this run. Omit --runtime
to always run when uncertain, on external systems, mutable databases or mandatory fresh runs.
Always run the project's required full suite on the final version. Do not run gates that write into the
checkout while a review is reading it. Use apply_patch for edits. If Codex hooks are unavailable, check
the architecture references, generated regions, debt rules and PHP lint manually and report any gaps.
"""


def codex_pipeline(name, body):
    """Keep the upstream task policy and map its execution settings to Codex."""
    if name == "pipeline-tighten-tests":
        return ROUTES + re.sub(r"each a fresh agent on .*?one targeted test run", "each on gpt-6.2-sol high unless --model overrides it, and one targeted test run", body)
    if name not in ("pipeline-feature", "pipeline-bug-fix", "pipeline-review"):
        return body
    if name == "pipeline-feature":
        start = body.index("The session's own effort")
        stop = body.index("**A project may set a floor.", start)
        body = body[:start] + "Use the explicit Codex routes for every delegated task.\n\n" + body[stop:]
        start = body.index("`--impl=` in the invocation")
        stop = body.index("1. It creates or moves a seam", start)
        body = body[:start] + """Choose `--impl=auto` by default. Explicit `strong` or `routine` requests select the corresponding Codex route.
Accept legacy `--impl=opus` and `--impl=sonnet` as aliases respectively. Keep strong-only tasks strong.
With `split`, use a strong contract writer and a routine implementer for clauses 1, 2, 3 or 5.
Risky work under clause 4 always stays whole with a strong implementer.
Use the strong route if any clause holds, otherwise routine.

""" + body[stop:]
        start = body.index("per task with `model` set")
        stop = body.index(" Record the task", start)
        body = body[:start] + 'per task with `fork_turns="none"` and the exact agent_type from the Codex routes.' + body[stop:]
        body = body.replace("the task text verbatim", "the task path and its acceptance criteria")
        body = body.replace("all of Phase 5 but the frozen contracts (there are none)", "Phase 5 with light review for eligible prose")
        body = body.replace("## Phase 5 — Verify", """For class S prose, keep implementation and targeted checks in this session. Skip inapplicable
language sweeps, contract files and extra planning agents. Use the light mode of $pipeline-review when
eligible. Preserve project requirements, the acceptance check and the independent review.

## Phase 5 — Verify""")
    body = body.replace('`model: "opus"`, ', '').replace('`model: "sonnet"`, ', '')
    body = body.replace("""with `model: "sonnet"` and the task's effort""", "with the task's effort")
    body = body.replace("`model: opus`", "`strong`").replace("model: sonnet", "medium effort")
    body = body.replace("Opus", "strong").replace("Sonnet", "routine")
    body = body.replace("`opus", "`strong").replace("`sonnet", "`routine")
    body = body.replace("Under `--impl=opus` or `--impl=sonnet`", "Under `--impl=strong` or `--impl=routine`")
    body = body.replace("`routine`, `effort: low`", "gpt-6.2-sol, medium or xhigh for L/Critical")
    body = body.replace("`strong` · high", "`strong` · xhigh")
    body = body.replace("on this session's model", "on gpt-6.3-astra")
    body = body.replace('**M:** `pipeline:devils-advocate` with `effort: "high"`', '**M:** `devils-advocate-m`')
    body = body.replace('`pipeline:devils-advocate` on gpt-6.3-astra, `effort: "high"`', '`devils-advocate`')
    body = body.replace('`pipeline:feature-contract-writer` with `effort: "high"`', '`feature-contract-writer`')
    body = body.replace("planning, adversarial review, and final verification stay in this session",
                        "planning and final verification stay in this session")
    body = body.replace('with `effort: "high"`, since a running agent', 'using agent_type feature-implementer-escalation, since a running agent')
    return RUN_GUIDE.replace("PIPELINE_KIND", name[len("pipeline-"):]) + body


def install_hooks(home, check):
    """Add the kit's apply_patch handlers without replacing other Codex hooks or changing trust."""
    target = home / "hooks.json"
    if target.is_symlink():
        raise ValueError(f"Existing hooks are linked at {target}. Refusing to replace the link.")
    config = json.loads(target.read_text()) if target.exists() else {}
    hooks = config.setdefault("hooks", {})
    command = shlex.join([sys.executable, "-B", str(PLUGINS / "guards/hooks/codex.py")])
    handler = {"matcher": "^apply_patch$", "hooks": [{"type": "command", "command": command, "timeout": 30}]}
    changed = False
    for event in ("PreToolUse", "PostToolUse"):
        entries = hooks.setdefault(event, [])
        if handler not in entries:
            entries.append(handler)
            changed = True
    if changed:
        if check:
            print(f"Pending {target}")
        else:
            home.mkdir(parents=True, exist_ok=True)
            temp = target.with_name(f".hooks-{os.getpid()}.tmp")
            with temp.open("x") as stream:
                temp.chmod(0o600)
                print(json.dumps(config, indent=2), file=stream)
            temp.replace(target)
            print("Review the new handlers in Codex /hooks before relying on them.")
    return changed


def entries(project, skills, agents, agent_prefix):
    for plugin in ("architecture", "symfony", "qa", "pipeline"):
        for skill in sorted((PLUGINS / plugin / "skills").glob("*/SKILL.md")):
            yield skills / skill.parent.name, skill.parent
    for plugin in ("pipeline", "vault"):
        for command in sorted((PLUGINS / plugin / "commands").glob("*.md")):
            name = plugin + "-" + command.stem
            description, body = source(command, PLUGINS / plugin)
            body = codex_pipeline(name, body)
            guide = CODEX_GUIDE if ROUTES in body else GUIDE
            yield skills / name / "SKILL.md", (
                f"---\nname: {name}\ndescription: {json.dumps(description, ensure_ascii=False)}\n---\n\n"
                f"{guide}\n{body}")
    sources = [(PLUGINS / plugin, "") for plugin in ("pipeline", "vault")]
    if project:
        sources.append((project / ".claude", agent_prefix))
    for plugin, prefix in sources:
        for role in sorted((plugin / "agents").glob("*.md")):
            name = prefix + role.stem
            description, body = source(role, plugin)
            fields = role_fields(name, description, body)
            profiles = [fields]
            for suffix, model, effort in ROLE_VARIANTS.get(name, ()):
                profiles.append(dict(fields, name=f"{name}-{suffix}", model=model, model_reasoning_effort=effort,
                                     description=f"{suffix} ({model} {effort}). " + fields["description"]))
            for profile in profiles:
                yield agents / (profile["name"] + ".toml"), "".join(
                    f"{key} = {json.dumps(value, ensure_ascii=False)}\n" for key, value in profile.items())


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
            if path.is_symlink() or (current != managed(original, path.suffix)
                                     and not old_pipeline_import(path, current)):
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
    parser.add_argument("--hooks", action="store_true", help="Merge the kit apply_patch guards into the Codex profile")
    args = parser.parse_args()
    skills = Path.home() / ".agents/skills"
    agents = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "agents"
    if not re.fullmatch(r"[a-z0-9-]+", args.agent_prefix):
        parser.error("Use a lowercase agent prefix with letters, digits or hyphens.")
    files = list(entries(args.project, skills, agents, args.agent_prefix))
    changed = sum(install(path, value, args.check) for path, value in files)
    if args.hooks:
        changed += install_hooks(agents.parent, args.check)
    print(f"Codex skills and roles: {len(files)} checked, {changed} pending." if args.check else
          f"Codex skills and roles: {len(files)} checked, {changed} installed.")
    return int(args.check and changed > 0)


if __name__ == "__main__":
    sys.exit(main())
