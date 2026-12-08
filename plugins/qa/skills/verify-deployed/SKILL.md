---
name: verify-deployed
description: "How to behave on a running environment that other people use while you verify a ticket there, and what PASS, FAIL and BLOCKED mean when the environment stops a check. Load BEFORE checking a fix or a feature on staging, a test stand, a preview or production: a QA pass over tickets whose fix is deployed, the check after a deploy in a bug fix or a feature, the check before a release is approved, \"verify #N on staging\", \"can this ticket be closed\", \"перевір на стейджингу\", \"пройди QA\", \"чи можна закривати тікет\". Holds five rules of conduct (data of your own first, shared data left as it is, nothing sent out through a connection that is not yours, what you made removed, no secret in the verdict) and the verdict for a promise that nobody can observe there or for a build from before the fix. Not for hunting unknown bugs on a site, and not for writing a regression test."
---

# Verifying a deployed change

This skill does not teach how to check a ticket. It holds what a careful tester still gets wrong on
an environment that is not theirs alone: what they change there, what they send out from there,
what they leave behind, and which word they give when the environment stops a check.

Read `QA.md` at the root of the project you work in, when there is one. It holds the project's own
rules for a QA pass. Where it differs from this skill, the project's rule wins.

## On an environment other people use

Treat every environment you did not create as shared, whether or not anyone said so.

1. **Make data of your own before the first change.** A workspace, an account, a record that you
   create for this pass. Look for the way to make one (a sign-up page, a "new workspace" form)
   before you conclude that there is none. Name it so that anyone can tell it is QA data and
   whose: `qa-<ticket>`. Rebuild the conditions of the report there: the role, the language, the
   data.
2. **Leave shared data as it is.** Signing in to a shared account and looking is fine. Saving a
   setting there, changing its language, adding, archiving or deleting its records is not. A change
   that you put back afterwards is still a change: other people work there in between. A record
   that you add inside a shared workspace is not data of your own.
3. **Send nothing out through a connection that is not yours.** A "send test" button, an email, a
   webhook, a notification: where the environment can reach the channel, the message lands in front
   of the team or a customer. Set up a connection of your own in your own data and test with that
   one. Never copy the address or the token of a shared connection into your own data.
4. **Remove what you made** when the pass ends: by its exact name or id, after you have looked at
   what you are about to remove. Say in the verdict what you removed, and what you could not.
5. **Put no secret in a verdict**: no password, token, key, webhook address or session cookie.
   Name an account by its role or its login. A secret that a page shows you is mentioned ("the
   field holds a saved webhook address") and never copied.

A check that only a change to shared data can make is rare. Before you decide that this is one, do
step 1. When it still is one, leave that promise unchecked, and say in the verdict whose agreement
the check needs.

## The three verdicts

- **PASS**: every promise that can be checked on this environment was checked, and it holds. A
  promise that nobody can observe there (a nightly job, a message that leaves the system) is named
  in the verdict as not checked, with the reason. It does not make the ticket BLOCKED.
- **FAIL**: the fix is on this environment, and a promise does not hold. The verdict names the
  promise, the steps, and what the product showed.
- **BLOCKED**: nothing can be decided here. The environment runs a build from before the fix, or it
  stops the whole check: a switch that is off there, a service that it cannot reach.

Two mistakes that these words prevent:

- The symptom reproduces, and the environment runs a build from before the fix. That is BLOCKED.
  FAIL sends the developer after a defect that is already fixed. So compare the build that the
  environment shows (a footer, an About page) with the ticket's before you test.
- The environment stopped the check. That is BLOCKED when it stops the whole ticket, and a named
  gap when it stops one promise of several. It is never PASS: a message that says why the product
  could not do the thing proves nothing about how the product does the thing.

Where the task names a format or a place for the verdict, use it.
