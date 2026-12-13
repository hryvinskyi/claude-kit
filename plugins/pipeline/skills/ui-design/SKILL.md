---
name: ui-design
description: Plan and visually verify a web UI change against the project's design system. Use for screens, components, responsive layouts and visible interaction fixes. Skip backend-only work and refactors with no rendered change.
---

# UI design in the pipeline

Run **Plan** before implementation and **Verify** on the integrated result. In a pipeline
run, perform only the part requested by the current phase. For a standalone review, stay
read-only unless the user asked for fixes. A plan alone requires no implementation.

Use the installed skills as references. Resolve each directory from the host's skill list,
or look under `~/.agents/skills` in Codex and `${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills`
in Claude Code. Use the project rules and the requested scope throughout. The pipeline
borrows the design criteria and tools below. Standalone setup, questionnaires, extra
agents, saved reports, new design files and hooks are outside this pass. If a dependency
is missing, name it and continue the manual checks.

## Plan

1. Read the project's UI guidance, tokens and relevant shared components. Inspect the
   closest existing screen and, for changes, the current state in the browser when available.
   Use the same data and viewport to compare later. Follow local constraints on density,
   hierarchy, color, type, motion and themes even where an external example differs.
2. For product UI, read `interface-design/SKILL.md` for intent, composition and component
   reuse. For a marketing page use Impeccable's `reference/shape.md` instead. Read
   `impeccable/reference/craft-floor.md` before UI edits. Keep small fixes local.
3. Put the user's task, primary action, hierarchy, component and token choices, and
   observable acceptance checks in the existing plan or conversation. Specify the route
   or preview, relevant states, supported widths and themes. Give these details and the
   project reference paths to anyone implementing the UI. Reuse an approved plan on resume.

## Verify

1. Build or sync as the project requires. Open the changed screen in a browser against
   this checkout. Confirm the right build, data and state. Use safe test data. Exercise
   the primary action, keyboard focus and the affected states, including long translations,
   loading, empty and error states where relevant. Check supported themes and widths
   (for a responsive web app start at 390×844 and 1440×900, plus the reported breakpoint).
   Capture and **inspect** screenshots at each tested size. Keep evidence in private scratch
   outside the repository. An error page or sign-in redirect does not verify the target.
2. Critique the result with `impeccable/reference/critique-rubric.md`. Can the user see
   what matters and complete the task? Compare with the brief and neighboring screens.
   Look for clipping, uneven spacing, weak contrast, hidden controls and layout shifts.
   Then run `"<impeccable-dir>/scripts/impeccable" detect <file>` from the project root
   on relevant sources. Keep the text output so partial scans are visible. For templates
   such as Twig, prefer a built HTML preview or run `detect <local-url> --viewport 390x844`
   on a safe local page that opens without signing in. For authenticated or dynamic states,
   inspect the actual browser view. Record any limits. Weigh findings against the project
   rules and screenshots. Reserve full scored reports for standalone critiques.
3. For implementation work, use `impeccable/reference/polish.md` to fix confirmed in-scope
   problems at their source. Keep working behavior and the project's visual identity.
   Rebuild, repeat the interaction and inspect fresh screenshots under the same conditions.
   Repeat affected checks after later fixes too. Stop when the criteria hold or a concrete
   blocker remains. Refresh the pipeline checkpoint and rerun affected gates after edits.
4. Report the screen, sizes, themes and states actually seen, issues fixed, evidence paths
   and remaining gaps. If rendering is blocked, try a representative local preview and
   state its limits. Mark unobserved checks **unverified**. Code, detector output and green
   tests alone cannot establish visual success.
