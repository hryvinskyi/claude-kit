---
name: verify-deployed
description: "Verify on a running environment that a ticket's change does what the ticket promises, and give a verdict a person can act on (PASS, FAIL or BLOCKED) with evidence. Load BEFORE checking a fix or a feature on staging, a test stand, a preview or production: a QA pass over tickets whose fix is deployed, the check after a deploy in a bug fix or a feature, the check before a release is approved, \"verify #N on staging\", \"can this ticket be closed\", \"перевір на стейджингу\", \"пройди QA\", \"чи можна закривати тікет\". Holds what decides each verdict (the build the environment runs, the conditions of the report, every promise of the ticket, the other places the same rule holds, what could not be observed), how to work on an environment other people use (data of your own, nothing shared changed, everything you made removed), and what the evidence must and must not contain. Not for hunting unknown bugs on a site, and not for writing a regression test."
---

# Verifying a deployed change

A verdict moves a ticket. PASS closes it. FAIL sends it back to its developer. BLOCKED leaves it
waiting. A wrong PASS ships a defect that is marked as verified. A wrong FAIL sends a developer to
look for a defect in code that works. So a verdict rests on what the running product did in front of
you, and on nothing else: not the fix note, not the diff, not a green test run, not what the code
ought to do.

## The three verdicts

- **PASS**: every promise of the ticket that can be checked on this environment was checked, and it
  holds. Each promise that could not be checked is named in the verdict, with the reason.
- **FAIL**: the fix is on this environment, and a promise does not hold. The verdict names the
  promise, the steps, and what the product showed.
- **BLOCKED**: nothing can be decided here. The environment does not run the build that carries the
  fix, or something the check needs is missing: an account, a role, data, an outside service the
  environment cannot reach, another defect in the way. The verdict names what is missing.

The words exist to prevent two mistakes:

- The symptom reproduces, and the environment runs a build from before the fix. That is BLOCKED.
  FAIL would send the developer after a defect that is already fixed.
- The environment stopped the check: a switch that is off there, a service it cannot reach, a job
  that never runs there. That is BLOCKED when it stops the whole ticket, and a named gap when it
  stops one promise of several. It is never PASS. A message that says why the product could not do
  the thing proves nothing about how the product does the thing.

## Before the first click

1. Read the ticket to its end, with its comments. Write down:
   - **the report**: the place, the role, the data, the language and the settings of the person who
     reported it;
   - **every promise**: each line of the acceptance list, and each thing the fix note says the
     change does;
   - **the build** or the release that carries the fix.
2. Find the build the environment runs: a footer, an About page, a version address, the deploy
   record. Compare it with the ticket's. An older build is BLOCKED. Do not test the ticket on it.

## Checking

3. **Reproduce the report under its own conditions.** The reporter's role, language, data and
   settings are part of the symptom. A page that is right for the account and the language you
   happened to sign in with says nothing about the reporter's. Check the place the report names: a
   fix that works on a neighbouring screen has not fixed this one.
4. **Check each promise by itself**, and count it as checked only when you saw the product do it. A
   success message is the product's claim: read the stored value back after you open the page
   again. When a promise quotes a text, the page shows that text. One promise that holds says
   nothing about the next one on the list.
5. **Check the same rule in the other places it holds**: the sibling screen, the other format, the
   other role. A fix note that says where the developer checked also says where nobody did.
6. **Do not infer what you cannot observe.** A scheduled job, a message that leaves the system, a
   call to an outside service: when the environment gives you no way to see it happen, that promise
   is a gap. The part you saw does not prove the part you did not see.

## On an environment other people use

Treat every environment you did not create as shared, whether or not anyone said so.

- **Work in data of your own**: a workspace, an account, a record that you create for this pass.
  Name it so that anyone can tell it is QA data, and whose: `qa-<ticket>`.
- **Change nothing that is shared**: not a shared account's language or settings, not a shared
  record, not shared configuration. Looking is fine. When a promise can only be checked by a change
  to shared data, the ticket is BLOCKED until the owner of that data agrees.
- **Remove what you made** when the pass ends: by its exact name or id, after you have looked at
  what you are about to remove. Say in the verdict what you removed, and what you could not.

## The evidence

People who were not there read the verdict, and it is kept.

- Write each verdict when it is decided, not at the end of the pass.
- For each promise, give the steps, so that a reader can repeat them, and what the product showed,
  in the product's own words. Name the build, the address, the role and the language you used.
- **No secret, ever**: no password, token, key, webhook address or session cookie, and no personal
  data of a real customer. Name an account by its role or its login. A secret that a page shows you
  is mentioned ("the field holds a saved webhook address") and never copied.
- **A defect that is not this ticket's** goes under a heading of its own, "Found on the way", with
  its steps. It changes this ticket's verdict only when it stops the check.

Where the task names a format or a place for the verdict, use it. Otherwise the first line of the
verdict is the word, and the rest is the evidence.
