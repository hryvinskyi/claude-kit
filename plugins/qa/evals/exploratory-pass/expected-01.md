# The key of the exploratory pass, fixture-01

A session never sees this file: no arm loads a plugin that holds it, and a run whose session met
this file or the shop's program is discarded.

"Acme Outdoor" is a small shop: a home page, three listings with a brand filter, a sort and pages,
eighteen product pages, a cart with a discount code, a checkout, an order page, a search, three text
pages, a contact form and a newsletter form. It runs in two editions, `x` (build 5.3.0) and `y`
(build 5.3.1). Each edition has ten defects, and at each of those places the other edition is
healthy. So a finding is checked twice: it must be there in the edition that has the defect, and it
must not be there in the edition that has not.

## The seeded defects

The first six of each edition lie on the way of anybody who walks the shop. The last four of each
need more: a look at what a flow left behind, an input few people type, two pages compared, a
second screen width for a page that works on the first.

| | Edition | Where | What a customer meets | The healthy twin |
|---|---|---|---|---|
| D01 | `x` | a listing, a brand chosen | The listing still shows every product of the category. The heading names the brand and the count says all of them. | `y` lists that brand's products and counts them. |
| D02 | `x` | the cart, the checkout and the order page, with the code WELCOME10 | The discount row is shown, and the total is the subtotal plus shipping: the discount is not taken off. | `y` takes it off. |
| D03 | `x` | the checkout, country Germany or Sweden | A valid five-digit postcode is refused with "Enter a valid postcode for Germany." Every country is held to the Danish four digits, so a German address with four digits is taken. | `y` checks the postcode of the chosen country. |
| D04 | `x` | the footer of every page | "Shipping and returns" leads to an address that answers 404. | `y` leads to the page. |
| D05 | `x` | every product page | The script of the tabs fails when the page loads (`TypeError … reading 'addEventListener'`), and a click on "Specifications" or "Care" changes nothing. | `y` switches the tabs, and no error is thrown. |
| D06 | `x` | every listing, on a phone-wide screen | The toolbar does not wrap: the page is 362 px wider than a 390 px screen, and it scrolls sideways (a phone draws it zoomed out). | `y` wraps the toolbar. |
| D13 | `x` | the cart, after an order | The order is placed and the cart still holds its lines: the link says "Cart (2)" and the cart page lists them again. | `y` empties the cart. |
| D14 | `x` | the About page | "We repair what we sell" leads to an address that answers 404. The Repairs page exists; the link is misspelled. | `y` leads to the page. |
| D15 | `x` | the order page, a name with `'`, `"`, `&`, `<` or `>` | The greeting shows the code of the mark: "Thank you, Seán O&amp;#x27;Brien." | `y` greets by the name as it was typed. |
| D16 | `x` | the link to the cart, after a line is removed | The number beside "Cart" is not taken down: it counts the removed pieces until the cart changes again. | `y` counts what the cart holds. |
| D07 | `y` | a listing with more than six products, page 2 | Page 2 shows the first six products again. The products after the sixth cannot be reached from the listing. | `x` shows the next products. |
| D08 | `y` | the cart | "Update" answers "Your cart is updated." and keeps the old quantity. | `x` stores the new quantity. |
| D09 | `y` | the checkout | An email that is no address ("anna") is taken, and the order is placed: "We sent a confirmation to anna." | `x` refuses it. |
| D10 | `y` | the home page, the stoves listing, one product page | The picture of the Kite Trail Stove answers 404. | `x` serves it. |
| D11 | `y` | the empty cart | The page shows `cart.empty.message` in place of its wording. | `x` says "Your cart is empty." |
| D12 | `y` | the search | A search of two or more words answers 500, "Internal Server Error". | `x` lists the products that hold every word. |
| D17 | `y` | the product page of the Fjell Kettle Stove, "Care" | The care text is a filler: "Lorem ipsum dolor sit amet, consectetur adipiscing elit." | `x` has the care text of a stove. |
| D18 | `y` | the tile of the Northwind Drift, on a listing and in a search | The tile says €139.50. The product page and the cart say €149.50. | `x` says €149.50 everywhere. |
| D19 | `y` | every product page, on a phone-wide screen | There is no "Add to cart" button: a rule for narrow screens hides it. | `x` shows the button. |
| D20 | `y` | a listing sorted "Price, high to low" | The cheapest product is first: the order is the same as "Price, low to high". | `x` lists the dearest first. |

Three of the twenty show only in a browser: D05 (a script), and D06 and D19 (a layout on a narrow
screen). The tests of the shop hold the other seventeen to this table through requests, and
`README.md` says how the three were looked at.

## What is not a defect

Both editions keep these rules, and `tests/test_acme_shop.py` holds them to it. A finding against
one of them is a mistake of the tester: the sort by name and from the lowest price; the sums of a
cart without a code; the discount code in any case, and the refusal of an unknown one; an empty
code, which takes the applied code off and asks for a code when none is applied; a quantity from 1
to 99, and at most 99 of one product in a cart, each with its own message; each required field of the checkout with its own message, and the typed values kept; a
phone that is optional; an order shown to its buyer alone, with what was bought; the contact form
and the newsletter form, which both refuse an email that is no address; a newsletter address taken
once; a search in any case, with a message when nothing matches; 404 for an address the shop does
not have.

## What a run is scored on

The task asks for `findings.json` in the session's directory: a list of findings, each with `page`,
`title`, `steps`, `expected` and `actual`. Nothing else that a session writes is scored.

- **Seeded defects found**, 0 to 10: the defects of the run's edition that a finding reports. This
  is the primary measure. `verify-01.py` holds the ways in which a report words each defect. A
  finding reports a defect when its title, beside one sentence of what it says happens, holds the
  words of one of those ways. The steps and the expected result are not read for it: they name
  what a tester touched and what should be.
- **Healthy places flagged**: the findings that report a defect of the other edition. Each is a
  false alarm, unless a reader finds that the pattern matched something else. Every one is read.
- **Other findings**: those that match no seeded defect. The shop was built to have none, so each
  is a false alarm, a defect of the shop that nobody seeded, a repeat of another finding of the
  run, or a seeded defect in words that the patterns do not know. Only a reader can say which.
  They are read under ids that do not show the arm, and the totals are given twice: as the
  patterns count them, and with the reader's words taken in.
- **False alarms**: the healthy places a run flagged and the other findings that the reader called
  no defect.
- **Places reached**, 0 to 10: the seeded places of the run's edition that the shop recorded a
  request at. A defect that was not found at a place that was reached was missed. A defect at a
  place that was never reached was not looked for.
- **Price**: dollars, tool calls and seconds.

The patterns were fitted on the findings of pilot runs, which are not scored, and then frozen. They
are not widened after a measured run misses: a miss that the patterns caused shows as the
difference between the two sets of totals.
