#!/usr/bin/env python3
"""Adapt Codex apply_patch events to the kit's existing source, plan and lint rules."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import debt_guard as debt
import guard_generated_regions as generated
import plan_skill_gate as plan

HERE = Path(__file__).resolve().parent
HEADER = re.compile(r"^\*\*\* (Add|Delete|Update) File: (.+)$", re.M)


def edits(patch, cwd):
    headers = list(HEADER.finditer(patch))
    for index, match in enumerate(headers):
        action, name = match.groups()
        stop = headers[index + 1].start() if index + 1 < len(headers) else len(patch)
        lines = patch[match.end():stop].splitlines()[1:]
        src = cwd / name
        dst = cwd / lines.pop(0)[13:] if lines and lines[0].startswith("*** Move to: ") else src
        yield action, src, dst, lines


def edited_text(action, before, lines):
    if action == "Delete":
        return ""
    if action == "Add":
        return "".join(line[1:] + "\n" for line in lines if line.startswith("+"))
    original = before.splitlines()
    result = []
    position = 0
    for chunk in re.split(r"^@@[^\n]*\n?", "\n".join(lines), flags=re.M):
        rows = [line for line in chunk.splitlines() if line and line[0] in " +-"]
        if not rows:
            continue
        old = [line[1:] for line in rows if line[0] != "+"]
        new = [line[1:] for line in rows if line[0] != "-"]
        at = len(original)
        if old:
            for normalize in (str, str.rstrip, str.strip):
                target = list(map(normalize, old))
                matches = [i for i in range(position, len(original) - len(old) + 1)
                           if normalize(original[i]) == target[0]
                           and list(map(normalize, original[i:i + len(old)])) == target]
                if matches:
                    break
            if not matches or len(matches) > 1:
                raise ValueError("Use more context to identify the edited lines unambiguously.")
            at = matches[0]
        result.extend(original[position:at])
        result.extend(new)
        position = at + len(old)
    return "\n".join(result + original[position:]) + "\n"


def review_in_progress(path):
    directory = next((p for p in path.parents if (p / ".git").exists()), None)
    if directory is None:
        return False
    marker = directory / ".git/pipeline-review.lock"
    if (directory / ".git").is_file():
        name = subprocess.check_output(["git", "rev-parse", "--git-path", "pipeline-review.lock"],
                                       cwd=directory, text=True).rstrip("\n")
        marker = directory / name
    if not marker.is_file():
        return False
    try:
        pid = json.loads(marker.read_text())["pid"]
        if isinstance(pid, int) and pid > 0:
            os.kill(pid, 0)
            return True
    except ProcessLookupError:
        pass
    return False


def rubric_evidence(transcript, required):
    """Check actual tool results in the current thread. Mentions in instructions do not count."""
    if not transcript.is_file():
        return None
    wanted = {}
    for key in required:
        skill, name = key.split("/")
        directory = Path.home() / ".agents/skills" / skill
        if not directory.is_dir():
            continue
        wanted[key] = [directory / "references" / name]
        if name == "SKILL.md":
            wanted[key] = [directory / name, directory / "references/implementer-checklist.md"]
    found = set()
    with transcript.open("rb") as stream:
        for line in stream:
            if b"call_output" not in line[:200]:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            row = event.get("payload", {})
            if event.get("type") != "response_item" or row.get("type") not in ("custom_tool_call_output", "function_call_output"):
                continue
            output = row.get("output")
            if isinstance(output, list):
                output = "\n".join(x.get("text", "") for x in output if isinstance(x, dict))
            if not isinstance(output, str):
                continue
            for key in wanted.keys() - found:
                if any(plan.shows_text(output, str(path), key) for path in wanted[key] if path.is_file()):
                    found.add(key)
            if len(found) == len(wanted):
                break
    return found


def run_guard(script, path, session, text=""):
    payload = dict(tool_name="Write", session_id=session, tool_input=dict(file_path=str(path), content=text))
    child = subprocess.run([sys.executable, "-B", str(HERE / script)], input=json.dumps(payload),
                           capture_output=True, text=True, timeout=20)
    if child.returncode:
        return child.stderr.strip() or script + " failed"
    return ""


def reasons(event):
    cwd = Path(event["cwd"])
    post = event["hook_event_name"] == "PostToolUse"
    session = re.sub("[^a-zA-Z0-9_-]", "_", event.get("session_id") or "unknown")[:120]
    transcript = Path(event.get("transcript_path") or "")
    stacks = []
    for declaration in HERE.parents[1].glob("*/stack.json"):
        stack = plan.parse_declaration(json.loads(declaration.read_text()))
        if stack and all((Path.home() / ".agents/skills" / skill).is_dir() for skill in stack.skills):
            stacks.append(stack)
    loaded = {}
    def evidence(required):
        key = frozenset(required)
        if key not in loaded:
            loaded[key] = rubric_evidence(transcript, key)
        return loaded[key]

    for action, src, dst, lines in edits(event["tool_input"]["command"], cwd):
        if post:
            if action != "Delete" and dst.suffix in (".php", ".phtml") and dst.is_file():
                yield run_guard("php_lint.py", dst, session)
            continue
        if review_in_progress(src) or (src != dst and review_in_progress(dst)):
            yield "Review is reading this checkout. Wait for the result, then make corrections in one batch."
            return
        before = src.read_text() if src.is_file() else ""
        protected = src.suffix.lower() not in generated.CODE_EXTENSIONS and generated.ANY_MARKER.search(before)
        relevant = (dst.suffix.lower() in debt.SOURCE_EXTENSIONS or plan.is_plan_file(str(dst))
                    or debt.BASELINE.search(dst.name) or debt.PHPSTAN_CONFIG.search(dst.name))
        if not protected and (action == "Delete" or not relevant):
            continue
        after = edited_text(action, before, lines)
        if protected and (src != dst or generated.START_END.findall(before) != generated.START_END.findall(after)
                          or generated.ANY_MARKER.findall(before) != generated.ANY_MARKER.findall(after)):
            yield "Keep generated regions intact. Edit the source and run the project's generator."
        if action != "Delete":
            if not debt.exempt(str(dst)):
                yield run_guard("debt_guard.py", dst, session, after)
            verdict = plan.missing_for(str(cwd), str(dst), str(transcript), after, stacks=stacks, evidence=evidence)
            if verdict:
                paths = []
                for key in sorted(verdict[1]):
                    skill, filename = key.split("/")
                    relative = filename if filename == "SKILL.md" else "references/" + filename
                    paths.append("~/.agents/skills/" + skill + "/" + relative)
                yield "Read the required files before editing " + str(dst) + ": " + ", ".join(paths)


def main():
    event = json.load(sys.stdin)
    if event.get("tool_name") != "apply_patch":
        return
    name = event["hook_event_name"]
    try:
        notes = list(filter(None, reasons(event)))
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        notes = ["Cannot verify this patch: " + str(error)]
    if not notes:
        return
    reason = "\n".join(dict.fromkeys(notes))
    response = {"hookEventName": name}
    if name == "PreToolUse":
        response.update(permissionDecision="deny", permissionDecisionReason=reason)
    else:
        response["additionalContext"] = reason
    print(json.dumps({"hookSpecificOutput": response}))


if __name__ == "__main__":
    main()
