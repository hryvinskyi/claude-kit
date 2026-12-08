## DESK-187 Export: a cell that starts with = opens as a formula

Reported by a customer's admin.
Contacts, Export contacts. The company "=1+1 Trading Ltd" opens in a spreadsheet as 2.

Fix (developer's note): the export writer puts an apostrophe before a cell that starts with =, +, - or @. Checked on the requests export. Released in build 2.4.0.

Done when:
1. In every export, a cell that starts with =, +, - or @ begins with an apostrophe.
