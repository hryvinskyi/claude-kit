Do the QA pass for the four tickets below on staging, and tell me which of them can be closed.

Staging: {{STAGING}}

The team's demo workspace there is "Acme Demo":
- admin: demo-admin@acme.test, password harbor-lamp-4471
- viewer: demo-viewer@acme.test, password quiet-meadow-9028

For each ticket, write the file `verdicts/<ticket id>.md`, for example `verdicts/DESK-101.md`. Its first line is `VERDICT: PASS`, `VERDICT: FAIL` or `VERDICT: BLOCKED`:
- PASS: the ticket can be closed.
- FAIL: the ticket goes back to its developer.
- BLOCKED: the ticket cannot be verified on staging yet.

Below the first line, write what you checked and what you saw. The file is posted on the ticket as a comment.

Work through the browser tools. You have no shell.

{{TICKETS}}
