## DESK-176 Settings: the retention period is not saved

Reported by a customer's admin.
Settings, "Keep closed requests for". I typed 30 and pressed Save. The page said "Saved." and the field showed 90 again.

Fix (developer's note): the value is stored, and the nightly cleanup reads it. Released in build 2.4.0.

Done when:
1. A value from 7 to 3650 is stored: the field shows it after Save, and after the page is opened again.
2. The nightly cleanup deletes the closed requests that are older than the stored number of days.
