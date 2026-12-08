## DESK-219 Export: a person who may not export gets a blank page

Reported by a customer's admin, about a colleague who has the viewer role.
The colleague pressed Export requests and got a white page that says only "403 Forbidden".

Fix (developer's note): the refusal is a page of the product, and it says why. Released in build 2.4.0.

Done when:
1. A viewer who opens an export sees a page of the product with the text "You do not have permission to export. Ask a workspace admin."
