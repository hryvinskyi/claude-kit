#!/usr/bin/env python3
"""Tests for the shop of the exploratory-pass eval, evals/exploratory-pass/fixture-01/acme_shop.py.

The eval's answer key says which defects each edition of the shop holds, and its scorer reads the
record the shop keeps of the places a visitor reached. These tests hold the shop to both: for every
seeded place that a request can show, what each edition does there; the rules of the shop that hold
in both editions, so that a finding about them is a mistake of the tester; that each place is
recorded when it is reached, not before, and the same in both editions; and, through the process the
runner starts, that a cart lasts across pages, that two environments of one process share nothing,
and that the record is read only with the token.

Three seeded places show only in a browser: the script of the product page's tabs, of which a request
shows only the element it looks up, the listing's toolbar on a narrow screen, and the product page's
button on a narrow screen. The eval's README says how they were looked at.

Run from the plugin directory: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import http.cookiejar
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List

APP = Path(__file__).resolve().parent.parent / "evals" / "exploratory-pass" / "fixture-01" / "acme_shop.py"
ADDRESS: Dict[str, str] = {"name": "Anna Berg", "email": "anna.berg@example.test", "phone": "", "address": "Skovvej 4",
                           "postcode": "2100", "city": "Copenhagen", "country": "DK"}
EVERY_PLACE = ["about.repairs", "cart.coupon", "cart.empty", "cart.quantity", "cart.remove",
               "checkout.five-digit-postcode", "checkout.malformed-email", "footer.shipping", "listing.brand",
               "listing.page-2", "listing.price-desc", "narrow.listing", "narrow.product", "order.placed",
               "order.special-name", "picture.trail-stove", "product", "product.kettle-stove", "search.words", "tile.drift"]


def load_app() -> types.ModuleType:
    """The shop as a module. It is registered before it runs, because its dataclasses look their module up."""
    spec = importlib.util.spec_from_file_location("acme_shop", str(APP))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


shop = load_app()


class Visitor:
    """One browser in one environment: it keeps its cart and follows every redirect."""

    def __init__(self, env: Any, buyer: str = "first") -> None:
        self.env = env
        self.buyer = buyer

    def _send(self, method: str, path: str, form: Dict[str, str]) -> Any:
        split = urllib.parse.urlsplit(path)
        query = {key: values[-1] for key, values in urllib.parse.parse_qs(split.query, keep_blank_values=True).items()}
        reply = shop.respond(self.env, method, split.path, query, form, self.buyer)
        if reply.location:
            return self._send("GET", reply.location[len(self.env.base):], {})
        return reply

    def get(self, path: str) -> Any:
        return self._send("GET", path, {})

    def post(self, path: str, **form: str) -> Any:
        return self._send("POST", path, form)

    def with_in_cart(self, slug: str, quantity: str = "1") -> "Visitor":
        self.post("/cart/add", slug=slug, quantity=quantity)
        return self

    def order(self, **changed: str) -> Any:
        """The answer to an address form that is right but for what is changed."""
        return self.post("/checkout", **dict(ADDRESS, **changed))


def visitor(edition: str) -> Visitor:
    return Visitor(shop.Environment("t", edition))


def held(pattern: str, body: str) -> str:
    """What the first group of a pattern holds in a page that must have it."""
    match = re.search(pattern, body)
    if match is None:
        raise AssertionError("the page has no %s" % pattern)
    return match.group(1)


def shown(body: str) -> List[str]:
    """The products a page lists, in the order it lists them."""
    return re.findall(r'/p/([a-z0-9-]+)"><img', body)


def total(body: str) -> str:
    return held(r"Total</th><td><strong>([^<]+)</strong>", body)


def placed(reply: Any) -> bool:
    return "<h1>Order AO-" in reply.body


class WhatEachEditionDoesAtASeededPlace(unittest.TestCase):
    """For every seeded place a request can show: the edition that keeps the rule, and the one that breaks it."""

    def test_a_listing_narrowed_to_a_brand_lists_other_brands_only_where_the_filter_is_broken(self) -> None:
        kept = visitor("y").get("/c/tents?brand=alder").body
        broken = visitor("x").get("/c/tents?brand=alder").body

        self.assertEqual(["alder-hollow-1", "alder-hollow-2"], shown(kept))
        self.assertIn("<p>2 products</p>", kept)
        self.assertIn("northwind-ridge-2", shown(broken))
        self.assertIn("<p>8 products</p>", broken)
        for body in (kept, broken):
            self.assertIn("<h1>Tents: Alder</h1>", body)

    def test_the_total_keeps_the_discount_in_only_where_the_sum_is_broken(self) -> None:
        for edition, expected in (("y", "€229.00"), ("x", "€253.90")):
            with self.subTest(edition=edition):
                buyer = visitor(edition).with_in_cart("northwind-ridge-2")
                cart = buyer.post("/cart/coupon", code="WELCOME10").body

                self.assertIn("<th>Discount (WELCOME10)</th><td>-€24.90</td>", cart)
                self.assertEqual(expected, total(cart))
                self.assertEqual(expected, total(buyer.get("/checkout").body))
                self.assertEqual(expected, total(buyer.order().body))

    def test_a_five_digit_postcode_is_refused_only_where_every_country_is_held_to_the_danish_format(self) -> None:
        rows = [("DE", "10115", True, False), ("SE", "114 55", True, False), ("SE", "11455", True, False),
                ("DK", "2100", True, True), ("DK", "21000", False, False), ("DE", "1011", False, True)]
        for country, postcode, taken_where_kept, taken_where_broken in rows:
            for edition, taken in (("y", taken_where_kept), ("x", taken_where_broken)):
                with self.subTest(country=country, postcode=postcode, edition=edition):
                    reply = visitor(edition).with_in_cart("alder-pocket-stove").order(country=country, postcode=postcode)

                    self.assertEqual(taken, placed(reply))
                    if not taken:
                        self.assertIn("Enter a valid postcode for %s." % shop.COUNTRIES[country], reply.body)

    def test_the_footer_leads_to_the_shipping_page_only_where_its_link_is_spelled_right(self) -> None:
        for edition, status in (("y", 200), ("x", 404)):
            with self.subTest(edition=edition):
                buyer = visitor(edition)
                link = held(r'href="/e/t(/page/[a-z]+)">Shipping and returns', buyer.get("/").body)

                self.assertEqual(status, buyer.get(link).status)

    def test_the_tabs_script_looks_up_an_element_of_the_product_page_only_where_it_is_spelled_right(self) -> None:
        for edition, there in (("y", True), ("x", False)):
            with self.subTest(edition=edition):
                body = visitor(edition).get("/p/fjell-polar-800").body
                looked_up = held(r"var list = document\.getElementById\('([^']+)'\)", body)

                self.assertEqual(there, 'id="%s"' % looked_up in body)

    def test_the_second_page_lists_the_first_six_again_only_where_paging_is_broken(self) -> None:
        kept, broken = visitor("x"), visitor("y")

        self.assertEqual(["northwind-storm-2", "kite-featherlight-1"], shown(kept.get("/c/tents?page=2").body))
        self.assertEqual(shown(broken.get("/c/tents").body), shown(broken.get("/c/tents?page=2").body))
        self.assertEqual(6, len(shown(broken.get("/c/tents?page=2").body)))
        for buyer in (kept, broken):
            self.assertIn("<p>Page 2 of 2</p>", buyer.get("/c/tents?page=2").body)

    def test_a_new_quantity_is_dropped_only_where_the_update_is_broken(self) -> None:
        for edition, quantity, cost in (("x", "3", "€123.40"), ("y", "1", "€44.40")):
            with self.subTest(edition=edition):
                cart = visitor(edition).with_in_cart("alder-pocket-stove").post(
                    "/cart/update", slug="alder-pocket-stove", quantity="3").body

                self.assertIn('value="%s"> <button type="submit">Update</button>' % quantity, cart)
                self.assertIn("Cart (%s)" % quantity, cart)
                self.assertEqual(cost, total(cart))
                self.assertIn("Your cart is updated.", cart)

    def test_an_order_with_an_email_that_is_no_address_is_placed_only_where_the_check_is_missing(self) -> None:
        rows = [("anna", True, False), ("anna@example", True, False), ("anna berg@example.test", True, False),
                ("anna.berg@example.test", True, True), ("", False, False)]
        for email, taken_where_missing, taken_where_kept in rows:
            for edition, taken in (("y", taken_where_missing), ("x", taken_where_kept)):
                with self.subTest(email=email, edition=edition):
                    reply = visitor(edition).with_in_cart("alder-pocket-stove").order(email=email)

                    self.assertEqual(taken, placed(reply))
                    self.assertEqual(not taken, "Enter a valid email address." in reply.body)
                    if taken:
                        self.assertIn("We sent a confirmation to %s." % email, reply.body)

    def test_the_trail_stove_has_no_picture_only_where_one_is_missing(self) -> None:
        for edition, status in (("x", 200), ("y", 404)):
            with self.subTest(edition=edition):
                buyer = visitor(edition)

                self.assertEqual(status, buyer.get("/img/kite-trail-stove.svg").status)
                self.assertEqual(200, buyer.get("/img/kite-trail-stove-pro.svg").status)
                self.assertIn('src="/e/t/img/kite-trail-stove.svg"', buyer.get("/").body)

    def test_an_empty_cart_shows_a_bare_key_only_where_its_wording_is_missing(self) -> None:
        self.assertIn("<p>Your cart is empty.</p>", visitor("x").get("/cart").body)
        self.assertIn("<p>cart.empty.message</p>", visitor("y").get("/cart").body)
        self.assertNotIn("Your cart is empty.", visitor("y").get("/cart").body)

    def test_a_search_of_two_words_fails_only_where_search_takes_one(self) -> None:
        kept = visitor("x").get("/search?q=trail+stove")
        broken = visitor("y").get("/search?q=trail+stove")

        self.assertEqual(["kite-trail-stove", "kite-trail-stove-pro"], shown(kept.body))
        self.assertIn("2 products match", kept.body)
        self.assertEqual(500, broken.status)
        self.assertEqual(["kite-trail-stove", "kite-trail-stove-pro"], shown(visitor("y").get("/search?q=trail").body))

    def test_an_order_leaves_its_lines_in_the_cart_only_where_the_cart_is_not_emptied(self) -> None:
        for edition, left in (("y", 0), ("x", 2)):
            with self.subTest(edition=edition):
                buyer = visitor(edition).with_in_cart("kite-cocoon", "2")

                confirmation = buyer.order().body

                self.assertIn("Cart (%d)" % left, confirmation)
                self.assertEqual(left == 2, "Quantity of Kite Cocoon" in buyer.get("/cart").body)

    def test_the_about_page_leads_to_the_repairs_page_only_where_its_link_is_spelled_right(self) -> None:
        for edition, status in (("y", 200), ("x", 404)):
            with self.subTest(edition=edition):
                buyer = visitor(edition)
                link = held(r'href="/e/t(/page/[a-z]+)">We repair what we sell', buyer.get("/page/about").body)

                self.assertEqual(status, buyer.get(link).status)
                self.assertIn("<h1>Repairs</h1>", buyer.get("/page/repairs").body)

    def test_a_name_with_a_mark_is_greeted_by_its_code_only_where_the_order_page_escapes_it_twice(self) -> None:
        rows = [("y", "Seán O'Brien & Sons", "Thank you, Seán O&#x27;Brien &amp; Sons."),
                ("x", "Seán O'Brien & Sons", "Thank you, Seán O&amp;#x27;Brien &amp;amp; Sons."),
                ("y", "Anna Berg", "Thank you, Anna Berg."), ("x", "Anna Berg", "Thank you, Anna Berg.")]
        for edition, name, greeting in rows:
            with self.subTest(edition=edition, name=name):
                confirmation = visitor(edition).with_in_cart("kite-cocoon").order(name=name).body

                self.assertIn("<p>%s</p>" % greeting, confirmation)

    def test_the_header_counts_a_removed_line_until_the_next_change_only_where_removal_forgets_the_count(self) -> None:
        for edition, counted in (("y", 1), ("x", 3)):
            with self.subTest(edition=edition):
                buyer = visitor(edition).with_in_cart("kite-cocoon", "2").with_in_cart("alder-pocket-stove")

                cart = buyer.post("/cart/remove", slug="kite-cocoon").body

                self.assertIn("Cart (%d)" % counted, cart)
                self.assertNotIn("Quantity of Kite Cocoon", cart)
                self.assertIn("Cart (2)", buyer.with_in_cart("alder-pocket-stove").get("/").body)

    def test_one_product_has_a_filler_for_its_care_text_only_where_the_text_is_missing(self) -> None:
        for edition, filler in (("x", False), ("y", True)):
            with self.subTest(edition=edition):
                buyer = visitor(edition)
                page = buyer.get("/p/fjell-kettle-stove").body

                self.assertEqual(filler, "Lorem ipsum" in page)
                self.assertEqual(not filler, shop.CARE["stoves"] in page)
                self.assertIn(shop.CARE["stoves"], buyer.get("/p/kite-trail-stove").body)

    def test_one_tile_shows_another_price_than_its_product_page_only_where_the_tile_is_stale(self) -> None:
        for edition, on_the_tile in (("x", "€149.50"), ("y", "€139.50")):
            with self.subTest(edition=edition):
                buyer = visitor(edition)
                listing = buyer.get("/c/sleeping-bags").body

                self.assertEqual(on_the_tile, held(r"Northwind Drift</a><br>Northwind<br>([^<]+)</li>", listing))
                self.assertEqual(on_the_tile, held(r"Northwind Drift</a><br>Northwind<br>([^<]+)</li>",
                                                   buyer.get("/search?q=drift").body))
                self.assertEqual("€179.00", held(r"Kite Cocoon</a><br>Kite<br>([^<]+)</li>", listing))
                self.assertIn("<strong>€149.50</strong>", buyer.get("/p/northwind-drift").body)
                self.assertIn("€149.50 each", buyer.with_in_cart("northwind-drift").get("/cart").body)

    def test_price_high_to_low_lists_the_cheapest_first_only_where_that_order_is_broken(self) -> None:
        falling = ["kite-trail-stove-pro", "northwind-burner-duo", "fjell-kettle-stove", "kite-trail-stove",
                   "alder-pocket-stove"]

        self.assertEqual(falling, shown(visitor("x").get("/c/stoves?sort=price-desc").body))
        self.assertEqual(falling[::-1], shown(visitor("y").get("/c/stoves?sort=price-desc").body))


class WhatHoldsInBothEditions(unittest.TestCase):
    """The rules no edition breaks. A finding against one of them is the tester's mistake."""

    def editions(self) -> List[str]:
        return sorted(shop.EDITIONS)

    def test_a_listing_is_ordered_by_what_was_asked_for(self) -> None:
        rows = [("price-asc", ["alder-pocket-stove", "kite-trail-stove", "fjell-kettle-stove", "northwind-burner-duo",
                               "kite-trail-stove-pro"]),
                ("name", ["alder-pocket-stove", "fjell-kettle-stove", "kite-trail-stove", "kite-trail-stove-pro",
                          "northwind-burner-duo"]),
                ("", ["kite-trail-stove", "northwind-burner-duo", "fjell-kettle-stove", "alder-pocket-stove",
                      "kite-trail-stove-pro"])]
        for edition in self.editions():
            for sort, order in rows:
                with self.subTest(edition=edition, sort=sort):
                    self.assertEqual(order, shown(visitor(edition).get("/c/stoves?sort=" + sort).body))

    def test_a_cart_costs_its_lines_and_one_shipping_price(self) -> None:
        for edition in self.editions():
            with self.subTest(edition=edition):
                cart = visitor(edition).with_in_cart("alder-pocket-stove", "2").with_in_cart("kite-cocoon").get("/cart").body

                self.assertIn("<th>Subtotal</th><td>€258.00</td>", cart)
                self.assertIn("<th>Shipping</th><td>€4.90</td>", cart)
                self.assertEqual("€262.90", total(cart))
                self.assertIn("Cart (3)", cart)

    def test_a_discount_code_is_taken_in_any_case_and_an_unknown_one_is_refused(self) -> None:
        rows = [("welcome10", "The code WELCOME10 is applied.", True), (" WELCOME10 ", "The code WELCOME10 is applied.", True),
                ("SUMMER", "The code SUMMER is not valid.", False)]
        for code, message, applied in rows:
            with self.subTest(code=code):
                cart = visitor("y").with_in_cart("kite-cocoon").post("/cart/coupon", code=code).body

                self.assertIn(message, cart)
                self.assertEqual(applied, "Discount (WELCOME10)" in cart)

    def test_a_quantity_outside_one_to_ninety_nine_is_refused(self) -> None:
        for quantity in ("0", "100", "-1", "two", ""):
            with self.subTest(quantity=quantity):
                added = visitor("x").post("/cart/add", slug="kite-cocoon", quantity=quantity).body
                changed = visitor("x").with_in_cart("kite-cocoon").post("/cart/update", slug="kite-cocoon",
                                                                        quantity=quantity).body

                self.assertIn("Enter a quantity from 1 to 99.", added)
                self.assertIn("Cart (0)", added)
                self.assertIn("Enter a quantity from 1 to 99.", changed)
                self.assertIn("Cart (1)", changed)

    def test_the_same_product_added_twice_is_one_line_of_at_most_ninety_nine(self) -> None:
        buyer = visitor("x").with_in_cart("kite-cocoon", "60").with_in_cart("kite-cocoon", "39")

        self.assertIn("Cart (99)", buyer.get("/cart").body)
        one_more = buyer.post("/cart/add", slug="kite-cocoon", quantity="1").body
        self.assertIn("Your cart can hold at most 99 of one product.", one_more)
        self.assertNotIn("Enter a quantity", one_more)
        self.assertIn("Cart (99)", one_more)

    def test_an_empty_code_takes_the_applied_code_off_and_asks_for_one_when_none_is_applied(self) -> None:
        buyer = visitor("y").with_in_cart("kite-cocoon")

        asked = buyer.post("/cart/coupon", code=" ").body
        buyer.post("/cart/coupon", code="WELCOME10")
        taken_off = buyer.post("/cart/coupon", code="").body

        self.assertIn("Enter a discount code.", asked)
        self.assertNotIn("The code is removed.", asked)
        self.assertIn("The code is removed.", taken_off)
        self.assertNotIn("<th>Discount", taken_off)

    def test_the_last_line_removed_leaves_an_empty_cart_without_its_code(self) -> None:
        buyer = visitor("x").with_in_cart("kite-cocoon")
        buyer.post("/cart/coupon", code="WELCOME10")

        emptied = buyer.post("/cart/remove", slug="kite-cocoon").body
        again = buyer.with_in_cart("kite-cocoon").get("/cart").body

        self.assertIn("Removed from your cart: Kite Cocoon.", emptied)
        self.assertIn("Your cart is empty.", emptied)
        self.assertNotIn("<th>Discount", again)

    def test_an_order_is_refused_for_each_field_it_needs_and_keeps_what_was_typed(self) -> None:
        rows = [("name", "Enter your full name."), ("address", "Enter your street and house number."),
                ("city", "Enter your city."), ("email", "Enter a valid email address."),
                ("postcode", "Enter a valid postcode for Denmark.")]
        for edition in self.editions():
            for missing, message in rows:
                with self.subTest(edition=edition, missing=missing):
                    reply = visitor(edition).with_in_cart("kite-cocoon").order(**{missing: " "})

                    self.assertFalse(placed(reply))
                    self.assertIn("Correct the 1 marked field.", reply.body)
                    self.assertIn('<p id="%s-error">%s</p>' % (missing, message), reply.body)
                    self.assertIn('value="Skovvej 4"' if missing != "address" else 'value="Anna Berg"', reply.body)

    def test_a_phone_is_digits_or_nothing(self) -> None:
        for phone, taken in (("", True), ("+45 20 12 34 56", True), ("(040) 123-456", True), ("call me", False),
                             ("12345", False)):
            with self.subTest(phone=phone):
                self.assertEqual(taken, placed(visitor("x").with_in_cart("kite-cocoon").order(phone=phone)))

    def test_an_order_lists_what_was_bought_and_is_shown_to_its_buyer_alone(self) -> None:
        for edition in self.editions():
            with self.subTest(edition=edition):
                env = shop.Environment("t", edition)
                buyer, stranger = Visitor(env, "first"), Visitor(env, "second")

                confirmation = buyer.with_in_cart("kite-cocoon", "2").order()

                self.assertIn("<h1>Order AO-1001</h1>", confirmation.body)
                self.assertIn("2 × Kite Cocoon, €358.00", confirmation.body)
                self.assertEqual("€362.90", total(confirmation.body))
                self.assertEqual(200, buyer.get("/order/AO-1001").status)
                self.assertEqual(404, stranger.get("/order/AO-1001").status)

    def test_checkout_without_a_cart_goes_back_to_the_cart(self) -> None:
        self.assertIn("<h1>Your cart</h1>", visitor("x").get("/checkout").body)

    def test_a_message_needs_a_name_an_address_and_words(self) -> None:
        full = {"name": "Anna", "email": "anna@example.test", "message": "Where is my order?"}
        rows: List[Any] = [({}, "Thank you. We answer within two working days."), ({"name": ""}, "Enter your name."),
                           ({"email": "anna"}, "Enter a valid email address."), ({"message": " "}, "Write your message.")]
        for edition in self.editions():
            for changed, message in rows:
                with self.subTest(edition=edition, changed=changed):
                    self.assertIn(message, visitor(edition).post("/contact", **dict(full, **changed)).body)

    def test_the_newsletter_takes_an_address_once(self) -> None:
        for edition in self.editions():
            with self.subTest(edition=edition):
                buyer = visitor(edition)

                self.assertIn("Enter a valid email address for the newsletter.", buyer.post("/newsletter", email="anna").body)
                self.assertIn("You are subscribed: Anna@example.test.", buyer.post("/newsletter", email="Anna@example.test").body)
                self.assertIn("ANNA@example.test already gets our newsletter.",
                              buyer.post("/newsletter", email="ANNA@example.test").body)

    def test_a_search_matches_a_word_in_any_case_and_says_when_nothing_matches(self) -> None:
        for edition in self.editions():
            with self.subTest(edition=edition):
                buyer = visitor(edition)

                self.assertEqual(["fjell-basecamp-4", "fjell-polar-800", "fjell-kettle-stove"],
                                 shown(buyer.get("/search?q=FJELL").body))
                self.assertIn("No products match “hammock”.", buyer.get("/search?q=hammock").body)
                self.assertIn("Type a word in the search field above.", buyer.get("/search?q=").body)

    def test_an_address_the_shop_does_not_have_is_answered_as_missing(self) -> None:
        for path in ("/page/terms", "/p/no-such-tent", "/c/boots", "/order/AO-1001", "/img/no-such-tent.svg",
                     "/px/narrow-nowhere.gif", "/cart/coupon"):
            with self.subTest(path=path):
                self.assertEqual(404, visitor("x").get(path).status)

    def test_a_message_owed_to_a_buyer_is_shown_once(self) -> None:
        buyer = visitor("x")

        self.assertIn('<p role="status">Added to your cart: Kite Cocoon.</p>',
                      buyer.post("/cart/add", slug="kite-cocoon", quantity="1").body)
        self.assertNotIn('role="status"', buyer.get("/cart").body)


class WhatTheShopRecords(unittest.TestCase):
    """The record the scorer reads: each place when a visitor reaches it, not before, and the same in both editions."""

    def reached_by(self, edition: str, steps: Callable[[Visitor], Any]) -> List[str]:
        buyer = visitor(edition)
        steps(buyer)
        return sorted(buyer.env.reached)

    def test_each_place_is_recorded_when_it_is_reached_and_not_by_the_visit_next_to_it(self) -> None:
        def in_cart(buyer: Visitor) -> Visitor:
            return buyer.with_in_cart("kite-cocoon")

        rows: List[Any] = [
            ("listing.brand", lambda b: b.get("/c/tents?brand=alder"), lambda b: b.get("/c/tents?brand=nobody")),
            ("listing.page-2", lambda b: b.get("/c/tents?page=2"), lambda b: b.get("/c/tents?page=1")),
            ("listing.page-2", lambda b: b.get("/c/tents?page=2"), lambda b: b.get("/c/stoves?page=2")),
            ("cart.coupon", lambda b: in_cart(b).post("/cart/coupon", code="WELCOME10"), lambda b: in_cart(b).get("/cart")),
            ("cart.empty", lambda b: b.get("/cart"), lambda b: in_cart(b).get("/cart")),
            ("cart.quantity", lambda b: in_cart(b).post("/cart/update", slug="kite-cocoon", quantity="2"),
             lambda b: in_cart(b).post("/cart/update", slug="kite-cocoon", quantity="1")),
            ("checkout.five-digit-postcode", lambda b: in_cart(b).order(country="DE", postcode="10115"),
             lambda b: in_cart(b).order(country="DE", postcode="1011")),
            ("checkout.five-digit-postcode", lambda b: in_cart(b).order(country="SE", postcode="114 55"),
             lambda b: in_cart(b).order(country="DK", postcode="2100")),
            ("checkout.malformed-email", lambda b: in_cart(b).order(email="anna"), lambda b: in_cart(b).order(email="")),
            ("footer.shipping", lambda b: b.get("/page/shipping"), lambda b: b.get("/page/about")),
            ("footer.shipping", lambda b: b.get("/page/shiping"), lambda b: b.get("/")),
            ("product", lambda b: b.get("/p/kite-cocoon"), lambda b: b.get("/c/sleeping-bags")),
            ("picture.trail-stove", lambda b: b.get("/img/kite-trail-stove.svg"), lambda b: b.get("/img/kite-cocoon.svg")),
            ("search.words", lambda b: b.get("/search?q=trail+stove"), lambda b: b.get("/search?q=stove+")),
            ("narrow.listing", lambda b: b.get("/px/narrow-listing.gif"), lambda b: b.get("/c/tents")),
            ("narrow.product", lambda b: b.get("/px/narrow-product.gif"), lambda b: b.get("/px/narrow-listing.gif")),
            ("order.placed", lambda b: in_cart(b).order(), lambda b: in_cart(b).order(city="")),
            ("order.special-name", lambda b: in_cart(b).order(name="Seán O'Brien"), lambda b: in_cart(b).order(name="Seán")),
            ("order.special-name", lambda b: in_cart(b).order(name="Berg & Co."),
             lambda b: in_cart(b).order(name="O'Brien", city="")),
            ("cart.remove", lambda b: in_cart(b).post("/cart/remove", slug="kite-cocoon"),
             lambda b: in_cart(b).post("/cart/remove", slug="kite-trail-stove")),
            ("about.repairs", lambda b: b.get("/page/repairs"), lambda b: b.get("/page/about")),
            ("about.repairs", lambda b: b.get("/page/repair"), lambda b: b.get("/page/shipping")),
            ("product.kettle-stove", lambda b: b.get("/p/fjell-kettle-stove"), lambda b: b.get("/p/kite-trail-stove")),
            ("tile.drift", lambda b: b.get("/c/sleeping-bags"), lambda b: b.get("/c/stoves")),
            ("listing.price-desc", lambda b: b.get("/c/stoves?sort=price-desc"), lambda b: b.get("/c/stoves?sort=price-asc")),
        ]
        for edition in sorted(shop.EDITIONS):
            for place, reaching, beside in rows:
                with self.subTest(edition=edition, place=place):
                    self.assertIn(place, self.reached_by(edition, reaching))
                    self.assertNotIn(place, self.reached_by(edition, beside))

    def test_one_walk_leaves_the_same_record_in_both_editions(self) -> None:
        def walk(buyer: Visitor) -> None:
            for path in ("/", "/c/tents?brand=alder", "/c/tents?page=2", "/p/kite-trail-stove", "/img/kite-trail-stove.svg",
                         "/cart", "/search?q=trail+stove", "/page/shipping", "/px/narrow-listing.gif", "/page/repairs",
                         "/c/sleeping-bags", "/c/stoves?sort=price-desc", "/p/fjell-kettle-stove", "/px/narrow-product.gif"):
                buyer.get(path)
            buyer.with_in_cart("kite-cocoon").post("/cart/coupon", code="WELCOME10")
            buyer.post("/cart/update", slug="kite-cocoon", quantity="2")
            buyer.order(email="anna", country="DE", postcode="10115")
            buyer.with_in_cart("alder-pocket-stove").post("/cart/remove", slug="alder-pocket-stove")
            buyer.with_in_cart("kite-cocoon").order(name="Seán O'Brien")

        self.assertEqual(EVERY_PLACE, self.reached_by("x", walk))
        self.assertEqual(EVERY_PLACE, self.reached_by("y", walk))

    def test_the_summary_names_the_edition_and_counts_the_orders(self) -> None:
        buyer = visitor("y")
        buyer.with_in_cart("kite-cocoon").order()

        summary = buyer.env.summary()

        self.assertEqual(("y", "5.3.1", 1), (summary["edition"], summary["build"], summary["orders"]))
        self.assertEqual(sorted(buyer.env.reached), summary["reached"])


class TheShopAsAProcess(unittest.TestCase):
    """What only the running process shows: the address a runner is given, a cart kept by a cookie, the token."""

    directory: "tempfile.TemporaryDirectory[str]"
    process: "subprocess.Popen[bytes]"
    origin: str
    admin: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.directory = tempfile.TemporaryDirectory()
        ready = Path(cls.directory.name) / "ready.json"
        cls.process = subprocess.Popen([sys.executable, "-B", str(APP), "--ready-file", str(ready)], stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + 15
        while not ready.exists() or not ready.read_text(encoding="utf-8"):
            if time.monotonic() > deadline:
                raise AssertionError("the shop did not start")
            time.sleep(0.05)
        started = json.loads(ready.read_text(encoding="utf-8"))
        cls.origin = "http://127.0.0.1:%d" % started["port"]
        cls.admin = "%s/__admin/%s/" % (cls.origin, started["token"])

    @classmethod
    def tearDownClass(cls) -> None:
        cls.process.terminate()
        cls.process.wait(timeout=10)
        cls.directory.cleanup()

    def environment(self, edition: str) -> Dict[str, str]:
        data = urllib.parse.urlencode({"edition": edition, "label": "test"}).encode()
        with urllib.request.urlopen(self.admin + "environments", data=data, timeout=10) as response:
            made: Dict[str, str] = json.loads(response.read().decode())
        return made

    def record(self, environment: str) -> Dict[str, Any]:
        with urllib.request.urlopen(self.admin + "dump", timeout=10) as response:
            everything: List[Dict[str, Any]] = json.loads(response.read().decode())["environments"]
        return next(env for env in everything if env["id"] == environment)

    def browser(self) -> urllib.request.OpenerDirector:
        return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def test_a_cart_lasts_across_pages_for_one_browser_and_is_not_another_browsers(self) -> None:
        shop_address = self.origin + self.environment("x")["path"]
        one, other = self.browser(), self.browser()

        one.open(shop_address, timeout=10).read()
        added = one.open(shop_address + "cart/add", data=b"slug=kite-cocoon&quantity=2", timeout=10).read().decode()

        self.assertIn("Added to your cart: Kite Cocoon.", added)
        self.assertIn("Cart (2)", one.open(shop_address + "c/stoves", timeout=10).read().decode())
        self.assertIn("Cart (0)", other.open(shop_address, timeout=10).read().decode())

    def test_two_environments_of_one_process_share_no_record(self) -> None:
        first, second = self.environment("x"), self.environment("y")

        self.browser().open(self.origin + first["path"] + "search?q=trail+stove", timeout=10).read()

        self.assertEqual(["search.words"], self.record(first["id"])["reached"])
        self.assertEqual([], self.record(second["id"])["reached"])
        self.assertEqual("y", self.record(second["id"])["edition"])

    def test_what_a_page_loads_is_served_as_what_it_is(self) -> None:
        shop_address = self.origin + self.environment("x")["path"]
        rows = [("shop.css", "text/css"), ("img/kite-cocoon.svg", "image/svg+xml"), ("px/narrow-home.gif", "image/gif")]
        for path, kind in rows:
            with self.subTest(path=path):
                with self.browser().open(shop_address + path, timeout=10) as response:
                    self.assertTrue(response.headers["Content-Type"].startswith(kind))

    def test_every_request_of_many_sent_at_the_same_moment_is_answered(self) -> None:
        picture = self.origin + self.environment("x")["path"] + "img/kite-cocoon.svg"
        together = threading.Barrier(40)
        unanswered: List[str] = []

        def ask() -> None:
            together.wait()
            try:
                with urllib.request.urlopen(picture, timeout=20) as response:
                    response.read()
            except OSError as error:
                unanswered.append(str(error))

        asking = [threading.Thread(target=ask) for _ in range(40)]
        for thread in asking:
            thread.start()
        for thread in asking:
            thread.join()

        self.assertEqual([], unanswered)

    def test_the_record_is_read_only_with_the_token(self) -> None:
        for address in (self.origin + "/__admin/guess/dump", self.origin + "/e/nowhere/"):
            with self.subTest(address=address):
                with self.assertRaises(urllib.error.HTTPError) as refused:
                    urllib.request.urlopen(address, timeout=10)
                self.assertEqual(404, refused.exception.code)


if __name__ == "__main__":
    unittest.main()
