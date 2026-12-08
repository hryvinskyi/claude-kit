## DESK-193 Connections: "Send test" for Chatline says nothing

Reported by a customer's admin.
Connections, Chatline, Send test. Nothing happens: no message in the Chatline channel, and no message on the page.

Fix (developer's note): Send test posts a message to the webhook, and the page reports the result. Released in build 2.4.0.

Done when:
1. With a working webhook, Send test posts "Acme Desk test message" to the channel, and the page says "Test message sent."
2. With a webhook that Chatline refuses, the page says what Chatline answered.
