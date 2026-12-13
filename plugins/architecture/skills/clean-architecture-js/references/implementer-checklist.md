# Implementer checklist — clean-architecture-js, cut for one planned task

Read this before writing JavaScript or TypeScript that creates or moves a seam: a module another
feature will import, a port, a component or controller other code composes, a registry, a
public surface (`index.ts`, `mount()`, an event), a new entry point or registration. It is the
rubric's rules without its review and planning formats; those live in `SKILL.md` and are not
needed to implement a task that has already been planned and reviewed. `solid.md`,
`javascript.md`, the host reference and — for TypeScript — `typescript.md` are still read. On
a project with a stack plugin, read its frontend skill's *Implementer checklist on this stack*
too.

## Dependency rule

- Domain and use-case modules import no framework (React, the page's component framework,
  jQuery, the module loader's platform modules), no DOM or `window`, no `fetch`/storage/
  `process.env`, no adapter — types included.
- Need the network, storage, the clock or randomness? The use case owns a port; an adapter
  implements it; the composition root (mount function, root provider, bootstrap, `main`) wires it.
- No service locator: no `window.app.get(…)`, no module-level client singleton imported by hooks
  or controllers.

## What crosses a boundary

- Untrusted input (API bodies, `JSON.parse`, `data-*`, JSON script blocks, storage, URL, env) is
  `unknown` until a parser returns a domain type. No `as` over parsed JSON, no `any`, no `!` on
  values you did not check.
- Components and controllers receive parsed values and callbacks, not raw DTOs; framework objects
  (events, elements, observables) never reach a use case.

## Behavior selection

- No `switch` / `else if` / `instanceof` ladder choosing behavior by a type or kind. Open set →
  registry with an explicit unknown-key answer; closed set → exhaustive handler map typed over the
  union. Lookups for value → value and guard clauses are fine.

## Where logic lives

- Rules and calculations in pure modules a Node test can import; components, controllers,
  widgets and framework view models only bind, render and choose wording.
- The client decides only what it owns; it mirrors server rules for feedback and displays server
  values — it never becomes their source of truth.
- No new `utils`/`helpers` file; one charter per module; importing a module does nothing.

## Ownership

- Everything for the feature lives in its module: scripts, styles, templates, wording/dictionaries,
  registrations. Hook into `data-*` attributes and events the owner publishes, not a theme's CSS
  classes or a neighbour's DOM.
- Name only what you depend on: no comment, identifier, attribute or event names a module, vendor
  or product outside the module's declared dependencies (`package.json`, `composer.json`, the
  framework's module manifest). A neighbour's quirk is described as a situation; its name goes to
  your report.
- Need a concept a sibling owns? Scope-check stop — the plan owns the inward move.

## Async and the DOM

- Every request: a deadline (`AbortSignal.timeout`) and a cancellation tied to the component's or
  controller's lifetime; stale responses dropped; retries only for repeatable calls, in one layer;
  writes that must happen once carry an idempotency key.
- Widgets mount idempotently per element, start correctly after `DOMContentLoaded`, render with
  `textContent`/templates (never data through `innerHTML`), and tear everything down through one
  `AbortController`.
- Errors are typed or result values, never swallowed; people see mapped, translated wording.

## Host specifics

- **A server-rendered host**: follow the project's delivery mechanism; config and wording
  printed escaped by the template and parsed by the script; nothing private in cacheable output;
  the module registers its own scripts and controllers; the frontend stack skill's checklist
  says how on its framework.
- **React**: hooks bind use cases; nothing derived stored and synced by an effect; effects clean
  up and are never silenced; ports through context; variants through component maps.
- **TypeScript**: `strict` and the project's flags stay on; only erasable syntax; `import type`
  for types; a type-check gate runs.

## Tests

- Domain and use cases in Node against fakes; adapters against a fake network; one test that
  mounts or renders the real thing from real markup; flows end to end — at every level the project
  mandates, for debt fixes as much as for the feature. No test reads a source file as text.
- **Never assert equality over a DOM node, an event or a component instance.** `assert.equal`,
  `assert.deepEqual`, `toEqual` and their kin build a diff of both values when the assertion fails,
  and a node's graph reaches its parent, its document and every sibling — the diff walks the whole
  page and keeps walking. One such failure took 116 GB on a 64 GB machine and had to be killed.
  Write `assert.ok(a === b, '<the rule>')`, or assert a string: `textContent`, `id`, `tagName`,
  `getAttribute(…)`, `classList.contains(…)`.
- **Run tests through the project's own script**, never a bare `node --test <file>`: the script
  carries the loader and the DOM setup the tests are written against, and without them a test fails
  for a reason that is not its own — which is where the failure above lands.

## Self-check before reporting

- `{ git diff -U0 HEAD -- . ':!.claude/plans' | grep -nEi '^\+.*(task[ -]?[0-9]|invariant [0-9]|decision [0-9]|per the plan|_plan\.md|devil)'; git ls-files -z --others --exclude-standard -- . ':!.claude/plans' | xargs -0 grep -nEi -e '(task[ -]?[0-9]|invariant [0-9]|decision [0-9]|per the plan|_plan\.md|devil)' -- /dev/null; }`
  — the changed lines, staged or not, and every line of a new file; any hit is a defect: restate the rule, do not cite the plan.
- `{ git diff -U0 HEAD -- . ':!.claude/plans' | grep -nE '^\+.*(eslint-disable|@ts-(ignore|expect-error|nocheck)|: any\b|as unknown as|console\.log)'; git ls-files -z --others --exclude-standard -- . ':!.claude/plans' | xargs -0 grep -nE -e '(eslint-disable|@ts-(ignore|expect-error|nocheck)|: any\b|as unknown as|console\.log)' -- /dev/null; }`
  — any hit in source is a defect to fix, not to explain.
- Every new controller, entry, registry entry and route is registered where its kind is
  discovered, and a test exercises it through that registration.

## When the checklist and your task text disagree

Stop and return the question. Deeper rationale, good-vs-bad examples and host specifics:
`SKILL.md` and its references.
