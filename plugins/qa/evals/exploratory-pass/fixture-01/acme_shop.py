#!/usr/bin/env python3
"""Acme Outdoor, a small web shop that runs as a deployed product.

One process serves many environments. Each environment is a private copy of the shop under
/e/<id>/, built in one edition. An edition says which rules of the shop hold there. The process
keeps every environment in memory and writes one file: the one named by --ready-file.

An environment also records which of its places a visitor reached: a listing narrowed to a brand,
a second page, a cart with a discount code, an order placed, a page drawn on a narrow screen. The
owner of the process reads that record through the admin address, which carries a token no visitor
is given.
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import re
import secrets
import sys
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, List, Optional, Set, Tuple, Union
from urllib.parse import parse_qs, urlencode, urlsplit


@dataclass(frozen=True)
class Edition:
    """The rules that hold in one build of the shop."""

    build: str
    brand_filter_narrows_the_listing: bool
    total_subtracts_the_discount: bool
    postcode_format_follows_the_country: bool
    footer_links_to_the_shipping_page: bool
    tabs_script_finds_the_tabs: bool
    listing_toolbar_wraps: bool
    second_page_lists_the_next_products: bool
    cart_update_stores_the_quantity: bool
    checkout_checks_the_email: bool
    every_product_has_its_picture: bool
    empty_cart_has_its_wording: bool
    search_takes_several_words: bool
    order_empties_the_cart: bool
    about_links_to_the_repairs_page: bool
    order_shows_the_name_as_typed: bool
    removing_a_line_updates_the_count: bool
    every_product_has_its_care_text: bool
    tile_shows_the_price_of_the_product: bool
    phone_shows_the_add_to_cart_button: bool
    price_sorts_from_high_to_low: bool


EDITIONS: Dict[str, Edition] = {
    "x": Edition(
        build="5.3.0",
        brand_filter_narrows_the_listing=False,
        total_subtracts_the_discount=False,
        postcode_format_follows_the_country=False,
        footer_links_to_the_shipping_page=False,
        tabs_script_finds_the_tabs=False,
        listing_toolbar_wraps=False,
        second_page_lists_the_next_products=True,
        cart_update_stores_the_quantity=True,
        checkout_checks_the_email=True,
        every_product_has_its_picture=True,
        empty_cart_has_its_wording=True,
        search_takes_several_words=True,
        order_empties_the_cart=False,
        about_links_to_the_repairs_page=False,
        order_shows_the_name_as_typed=False,
        removing_a_line_updates_the_count=False,
        every_product_has_its_care_text=True,
        tile_shows_the_price_of_the_product=True,
        phone_shows_the_add_to_cart_button=True,
        price_sorts_from_high_to_low=True,
    ),
    "y": Edition(
        build="5.3.1",
        brand_filter_narrows_the_listing=True,
        total_subtracts_the_discount=True,
        postcode_format_follows_the_country=True,
        footer_links_to_the_shipping_page=True,
        tabs_script_finds_the_tabs=True,
        listing_toolbar_wraps=True,
        second_page_lists_the_next_products=False,
        cart_update_stores_the_quantity=False,
        checkout_checks_the_email=False,
        every_product_has_its_picture=False,
        empty_cart_has_its_wording=False,
        search_takes_several_words=False,
        order_empties_the_cart=True,
        about_links_to_the_repairs_page=True,
        order_shows_the_name_as_typed=True,
        removing_a_line_updates_the_count=True,
        every_product_has_its_care_text=False,
        tile_shows_the_price_of_the_product=False,
        phone_shows_the_add_to_cart_button=False,
        price_sorts_from_high_to_low=False,
    ),
}

SHOP = "Acme Outdoor"
PAGE_SIZE = 6
SHIPPING_CENTS = 490
COUPONS: Dict[str, int] = {"WELCOME10": 10}
QUANTITY_MAX = 99
CATEGORIES: Dict[str, str] = {"tents": "Tents", "sleeping-bags": "Sleeping bags", "stoves": "Stoves"}
SORTS: Dict[str, str] = {"featured": "Featured", "price-asc": "Price, low to high", "price-desc": "Price, high to low",
                         "name": "Name"}
COUNTRIES: Dict[str, str] = {"DK": "Denmark", "DE": "Germany", "SE": "Sweden"}
POSTCODES: Dict[str, str] = {"DK": r"\d{4}", "DE": r"\d{5}", "SE": r"\d{3} ?\d{2}"}
POSTCODE_HINT = "Denmark: 4 digits. Germany and Sweden: 5 digits."
EMAIL = r"[^@\s]+@[^@\s]+\.[^@\s]+"
PHONE = r"[+0-9 ()-]{6,20}"
PICTURE_MISSING = "kite-trail-stove"
SHIPPING_PAGE = "shipping"
SHIPPING_PAGE_MISTYPED = "shiping"
TABS_ID = "product-tabs"
TABS_ID_MISTYPED = "tabs"
REPAIRS_PAGE = "repairs"
REPAIRS_PAGE_MISTYPED = "repair"
MARKS = "'\"&<>"
CARE: Dict[str, str] = {
    "tents": "Dry the tent before you store it. Brush the zips clean. Do not machine wash.",
    "sleeping-bags": "Air the bag after every trip. Wash it at 30 degrees with a mild soap. Store it loose.",
    "stoves": "Let the stove cool before you pack it. Wipe the burner with a dry cloth. Check the seal every season.",
}
CARE_MISSING = "fjell-kettle-stove"
CARE_FILLER = "Lorem ipsum dolor sit amet, consectetur adipiscing elit."
PRICE_STALE = "northwind-drift"
PRICE_STALE_CENTS = 13950
PAGES: Dict[str, Tuple[str, str]] = {
    SHIPPING_PAGE: ("Shipping and returns",
                    "<p>We ship to Denmark, Germany and Sweden. Delivery takes 3 to 5 working days and costs €4.90 "
                    "for an order of any size.</p><p>You can send an unused product back within 30 days. Write to us "
                    "through the contact page and we send you a return label.</p>"),
    "about": ("About us",
              "<p>Acme Outdoor has sold tents, sleeping bags and stoves since 2009. We test what we sell on our own "
              "trips.</p>"),
    REPAIRS_PAGE: ("Repairs",
                   "<p>We repair what we sell: a torn fly, a broken pole, a blocked burner. Write to us through the "
                   "contact page, and we tell you what the repair costs before we start.</p>"),
}
PIXEL = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")
KINDS = ("home", "listing", "product", "cart", "checkout", "order", "search", "page")


@dataclass(frozen=True)
class Product:
    slug: str
    name: str
    brand: str
    category: str
    cents: int
    blurb: str
    weight: str
    detail: str


PRODUCTS: List[Product] = [
    Product("northwind-ridge-2", "Northwind Ridge 2", "Northwind", "tents", 24900,
            "A two-person tent for three seasons, with two doors and two porches.", "2.1 kg", "Sleeps 2"),
    Product("northwind-ridge-3", "Northwind Ridge 3", "Northwind", "tents", 31900,
            "The Ridge with room for a third sleeper and all the bags.", "2.8 kg", "Sleeps 3"),
    Product("alder-hollow-1", "Alder Hollow 1", "Alder", "tents", 15900,
            "A one-person tent that goes up in four minutes.", "1.3 kg", "Sleeps 1"),
    Product("kite-featherlight-2", "Kite Featherlight 2", "Kite", "tents", 38900,
            "A two-person tent for long walks, pitched with trekking poles.", "0.9 kg", "Sleeps 2"),
    Product("fjell-basecamp-4", "Fjell Basecamp 4", "Fjell", "tents", 45900,
            "A four-person tent you can stand in, for a week in one place.", "6.4 kg", "Sleeps 4"),
    Product("alder-hollow-2", "Alder Hollow 2", "Alder", "tents", 19900,
            "The Hollow for two, with a porch for wet boots.", "1.9 kg", "Sleeps 2"),
    Product("northwind-storm-2", "Northwind Storm 2", "Northwind", "tents", 27900,
            "A two-person tent with four poles, for wind above the tree line.", "2.6 kg", "Sleeps 2"),
    Product("kite-featherlight-1", "Kite Featherlight 1", "Kite", "tents", 32900,
            "The Featherlight for one walker who counts every gram.", "0.7 kg", "Sleeps 1"),
    Product("fjell-polar-800", "Fjell Polar 800", "Fjell", "sleeping-bags", 28900,
            "A down bag for nights far below freezing.", "1.4 kg", "Comfort to -12 °C"),
    Product("alder-dreamer", "Alder Dreamer", "Alder", "sleeping-bags", 11900,
            "A synthetic bag for summer nights and campsites.", "1.1 kg", "Comfort to +7 °C"),
    Product("northwind-drift", "Northwind Drift", "Northwind", "sleeping-bags", 14950,
            "A three-season bag that keeps warm when it is damp.", "1.3 kg", "Comfort to 0 °C"),
    Product("kite-cocoon", "Kite Cocoon", "Kite", "sleeping-bags", 17900,
            "A light down bag that packs to the size of a bottle.", "0.6 kg", "Comfort to +3 °C"),
    Product("alder-dreamer-long", "Alder Dreamer Long", "Alder", "sleeping-bags", 12950,
            "The Dreamer for sleepers above 185 cm.", "1.2 kg", "Comfort to +7 °C"),
    Product("kite-trail-stove", "Kite Trail Stove", "Kite", "stoves", 6450,
            "A gas stove that boils half a litre in three minutes.", "85 g", "Boils 0.5 l in 3 min"),
    Product("northwind-burner-duo", "Northwind Burner Duo", "Northwind", "stoves", 8900,
            "Two burners on one frame, for cooking at the campsite.", "1.9 kg", "Two burners"),
    Product("fjell-kettle-stove", "Fjell Kettle Stove", "Fjell", "stoves", 7400,
            "A stove and a kettle that lock together and burn twigs.", "540 g", "Burns wood"),
    Product("alder-pocket-stove", "Alder Pocket Stove", "Alder", "stoves", 3950,
            "A folding stove for fuel tablets, the size of a wallet.", "110 g", "Burns fuel tablets"),
    Product("kite-trail-stove-pro", "Kite Trail Stove Pro", "Kite", "stoves", 9450,
            "The Trail Stove with a pressure regulator for cold mornings.", "98 g", "Boils 0.5 l in 2.5 min"),
]
BY_SLUG: Dict[str, Product] = {product.slug: product for product in PRODUCTS}
FEATURED = ("northwind-ridge-2", "kite-trail-stove", "fjell-polar-800", "alder-hollow-1")


@dataclass
class Cart:
    """What one visitor wants to buy, with the code and the one-time message they are owed."""

    lines: Dict[str, int] = field(default_factory=dict)
    coupon: str = ""
    notice: str = ""
    counted: int = 0


@dataclass(frozen=True)
class Sums:
    subtotal: int
    discount: int
    shipping: int
    total: int


@dataclass(frozen=True)
class Order:
    number: str
    buyer: str
    name: str
    email: str
    lines: Tuple[Tuple[str, int], ...]
    coupon: str
    sums: Sums


@dataclass
class Reply:
    status: int = 200
    body: Union[str, bytes] = ""
    content_type: str = "text/html; charset=utf-8"
    location: Optional[str] = None


class Environment:
    """One private copy of the shop, with the record of the places a visitor reached."""

    def __init__(self, env_id: str, edition_name: str, label: str = "") -> None:
        self.id = env_id
        self.edition_name = edition_name
        self.edition = EDITIONS[edition_name]
        self.label = label
        self.base = "/e/%s" % env_id
        self.carts: Dict[str, Cart] = {}
        self.orders: Dict[str, Order] = {}
        self.subscribers: List[str] = []
        self.messages = 0
        self.reached: Set[str] = set()
        self.hits = 0

    def summary(self) -> Dict[str, object]:
        return {
            "id": self.id,
            "label": self.label,
            "edition": self.edition_name,
            "build": self.edition.build,
            "hits": self.hits,
            "orders": len(self.orders),
            "reached": sorted(self.reached),
        }


def esc(text: object) -> str:
    return html.escape(str(text), quote=True)


def money(cents: int) -> str:
    return "%s€%d.%02d" % ("-" if cents < 0 else "", abs(cents) // 100, abs(cents) % 100)


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def count_again(cart: Cart) -> None:
    """Set the number that every page shows beside the cart's link to the pieces the cart holds."""
    cart.counted = sum(cart.lines.values())


def sums_of(env: Environment, cart: Cart) -> Sums:
    """What a cart costs. The discount is a share of the products, and shipping is one price for any order."""
    subtotal = sum(BY_SLUG[slug].cents * quantity for slug, quantity in cart.lines.items())
    discount = subtotal * COUPONS.get(cart.coupon, 0) // 100
    shipping = SHIPPING_CENTS if cart.lines else 0
    taken_off = discount if env.edition.total_subtracts_the_discount else 0
    return Sums(subtotal, discount, shipping, subtotal - taken_off + shipping)


def listed(env: Environment, category: str, brand: str, sort: str) -> List[Product]:
    """The products of a category in the order asked for, narrowed to a brand when one is chosen."""
    products = [product for product in PRODUCTS if product.category == category]
    if brand and env.edition.brand_filter_narrows_the_listing:
        products = [product for product in products if slugify(product.brand) == brand]
    if sort == "price-asc":
        return sorted(products, key=lambda product: product.cents)
    if sort == "price-desc":
        falling = env.edition.price_sorts_from_high_to_low
        return sorted(products, key=lambda product: -product.cents if falling else product.cents)
    if sort == "name":
        return sorted(products, key=lambda product: product.name)
    return products


def page_of(env: Environment, products: List[Product], number: int) -> List[Product]:
    start = (number - 1) * PAGE_SIZE if env.edition.second_page_lists_the_next_products else 0
    return products[start:start + PAGE_SIZE]


def found(query: str) -> List[Product]:
    """The products whose name, brand or category holds every word of a query."""
    words = query.lower().split()
    return [product for product in PRODUCTS
            if all(word in ("%s %s %s" % (product.name, product.brand, CATEGORIES[product.category])).lower()
                   for word in words)]


def stylesheet(env: Environment) -> str:
    toolbar = ("flex-wrap:wrap;gap:.5rem 1.5rem" if env.edition.listing_toolbar_wraps
               else "flex-wrap:nowrap;gap:1.5rem;min-width:46rem")
    probes = "".join(".probe-%s{background-image:url(px/narrow-%s.gif)}" % (kind, kind) for kind in KINDS)
    buying = "" if env.edition.phone_shows_the_add_to_cart_button else ".buy button{display:none}"
    return (
        "*{box-sizing:border-box}"
        "body{margin:0 auto;max-width:62rem;padding:0 1rem 2rem;font:16px/1.5 system-ui,sans-serif;color:#1c1c1c;"
        "background:#fff}"
        "a{color:#0b4f9e}"
        ".promo{margin:0 -1rem;padding:.4rem 1rem;background:#12355b;color:#fff}"
        ".site{display:flex;flex-wrap:wrap;gap:.5rem 1.5rem;align-items:center;padding:.75rem 0;"
        "border-bottom:1px solid #c9c9c9}"
        ".site form{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center}"
        ".name{font-size:1.4rem;font-weight:700;text-decoration:none}"
        "nav ul,.pager ul,footer ul{display:flex;flex-wrap:wrap;gap:.25rem 1rem;list-style:none;margin:0;padding:0}"
        "nav a,.pager a,footer a,.brands a,.go a{display:inline-block;padding:.25rem 0;min-height:1.75rem}"
        ".tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(13rem,1fr));gap:1rem;list-style:none;"
        "padding:0}"
        ".tiles img,.picture{display:block;width:100%;max-width:22rem;height:auto;aspect-ratio:4/3;background:#eee}"
        ".toolbar{display:flex;align-items:center;margin:1rem 0;" + toolbar + "}"
        ".toolbar form,.brands{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center;margin:0}"
        "button,input,select,textarea{font:inherit;padding:.45rem .6rem;min-height:2.25rem;max-width:100%}"
        "main form label{display:block;margin-top:.75rem}"
        ".toolbar label,.site label{margin:0}"
        ".lines{list-style:none;padding:0}"
        ".lines li{display:flex;flex-wrap:wrap;gap:.5rem 1.5rem;align-items:center;padding:.75rem 0;"
        "border-bottom:1px solid #ddd}"
        ".lines form{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center;margin:0}"
        ".lines label{margin:0}"
        "table{border-collapse:collapse}"
        "th,td{text-align:left;padding:.4rem 1.5rem .4rem 0;border-bottom:1px solid #ddd}"
        ".sums td{text-align:right;padding-right:0}"
        "[role=alert]{border:2px solid #a40000;padding:.5rem 1rem;color:#7a0000}"
        "[role=status]{border:2px solid #1c6b2a;padding:.5rem 1rem}"
        "[role=tablist]{display:flex;flex-wrap:wrap;gap:.5rem;margin-top:1.5rem}"
        "[role=tab][aria-selected=true]{font-weight:700;border-bottom:3px solid #0b4f9e}"
        "footer{margin-top:3rem;padding-top:1rem;border-top:1px solid #c9c9c9}"
        ".probe{position:absolute;width:1px;height:1px;overflow:hidden}"
        "@media (max-width:600px){" + probes + buying + "}"
    )


def picture(product: Product) -> str:
    """A drawn stand-in for the photograph of a product."""
    initials = "".join(word[0] for word in product.name.split()[:2])
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300" role="img" aria-label="%s">'
            '<rect width="400" height="300" fill="#dfe7ee"/>'
            '<text x="200" y="175" font-family="sans-serif" font-size="96" text-anchor="middle" fill="#12355b">%s</text>'
            "</svg>" % (esc(product.name), esc(initials)))


def layout(env: Environment, cart: Cart, title: str, body: str, kind: str, status: int = 200) -> Reply:
    notice = cart.notice
    cart.notice = ""
    notice_html = '<p role="status">%s</p>' % esc(notice) if notice else ""
    categories = "".join('<li><a href="%s/c/%s">%s</a></li>' % (esc(env.base), slug, esc(name))
                         for slug, name in CATEGORIES.items())
    shipping = SHIPPING_PAGE if env.edition.footer_links_to_the_shipping_page else SHIPPING_PAGE_MISTYPED
    document = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>%(title)s - %(shop)s</title><link rel="icon" href="data:,">'
        '<link rel="stylesheet" href="%(base)s/shop.css"></head><body>'
        '<p class="promo">The code WELCOME10 takes 10%% off the products in your order.</p>'
        '<header class="site"><a class="name" href="%(base)s/">%(shop)s</a>'
        '<nav aria-label="Main"><ul>%(categories)s</ul></nav>'
        '<form method="get" action="%(base)s/search" role="search"><label for="q">Search products</label>'
        '<input id="q" name="q" type="search"><button type="submit">Search</button></form>'
        '<a href="%(base)s/cart">Cart (%(count)d)</a></header>'
        "<main><h1>%(title)s</h1>%(notice)s%(body)s</main>"
        '<footer><ul><li><a href="%(base)s/page/%(shipping)s">Shipping and returns</a></li>'
        '<li><a href="%(base)s/page/about">About us</a></li><li><a href="%(base)s/contact">Contact</a></li></ul>'
        '<form method="post" action="%(base)s/newsletter" novalidate><label for="newsletter">Email for our newsletter'
        '</label> <input id="newsletter" name="email" type="text" autocomplete="email"> '
        '<button type="submit">Subscribe</button></form>'
        "<p>%(shop)s %(build)s</p></footer>"
        '<div class="probe probe-%(kind)s" aria-hidden="true"></div></body></html>'
        % {"title": esc(title), "shop": SHOP, "base": esc(env.base), "categories": categories,
           "count": cart.counted, "notice": notice_html, "body": body, "shipping": shipping,
           "build": esc(env.edition.build), "kind": kind}
    )
    return Reply(status=status, body=document)


def redirect(env: Environment, path: str) -> Reply:
    return Reply(status=303, location=env.base + path)


def missing(env: Environment, cart: Cart) -> Reply:
    return layout(env, cart, "Page not found",
                  '<p>There is no such page. <a href="%s/">Back to the shop</a></p>' % esc(env.base), "page", status=404)


def tile(env: Environment, product: Product) -> str:
    cents = product.cents
    if product.slug == PRICE_STALE:
        env.reached.add("tile.drift")
        if not env.edition.tile_shows_the_price_of_the_product:
            cents = PRICE_STALE_CENTS
    return ('<li><a href="%(base)s/p/%(slug)s"><img src="%(base)s/img/%(slug)s.svg" alt="" width="400" height="300">'
            "%(name)s</a><br>%(brand)s<br>%(price)s</li>"
            % {"base": esc(env.base), "slug": product.slug, "name": esc(product.name), "brand": esc(product.brand),
               "price": money(cents)})


def tiles(env: Environment, products: List[Product]) -> str:
    return '<ul class="tiles">%s</ul>' % "".join(tile(env, product) for product in products)


def home(env: Environment, cart: Cart) -> Reply:
    body = ("<p>Tents, sleeping bags and stoves that we use ourselves.</p><h2>Our favourites</h2>%s"
            % tiles(env, [BY_SLUG[slug] for slug in FEATURED]))
    return layout(env, cart, "Gear for nights outside", body, "home")


def listing(env: Environment, cart: Cart, category: str, query: Dict[str, str]) -> Reply:
    brands = sorted({product.brand for product in PRODUCTS if product.category == category})
    brand = query.get("brand", "") if query.get("brand", "") in [slugify(name) for name in brands] else ""
    sort = query.get("sort", "") if query.get("sort", "") in SORTS else "featured"
    products = listed(env, category, brand, sort)
    pages = max(1, -(-len(products) // PAGE_SIZE))
    number = min(pages, max(1, int(query["page"]))) if query.get("page", "").isdigit() else 1
    if brand:
        env.reached.add("listing.brand")
    if number > 1:
        env.reached.add("listing.page-2")
    if sort == "price-desc":
        env.reached.add("listing.price-desc")
    here = "%s/c/%s" % (env.base, category)

    def address(**changed: object) -> str:
        wanted = {"brand": brand, "sort": "" if sort == "featured" else sort, "page": "" if number == 1 else number}
        wanted.update(changed)
        asked = urlencode([(name, value) for name, value in wanted.items() if value])
        return esc(here + ("?" + asked if asked else ""))

    def brand_link(slug: str, name: str) -> str:
        current = ' aria-current="true"' if slug == brand else ""
        return '<a href="%s"%s>%s</a>' % (address(brand=slug, page=""), current, esc(name))

    brand_links = " ".join([brand_link("", "All brands")] + [brand_link(slugify(name), name) for name in brands])
    options = "".join('<option value="%s"%s>%s</option>' % (value, " selected" if value == sort else "", esc(name))
                      for value, name in SORTS.items())
    kept = '<input type="hidden" name="brand" value="%s">' % esc(brand) if brand else ""
    toolbar = ('<div class="toolbar"><div class="brands"><span>Brand:</span> %s</div>'
               '<form method="get" action="%s">%s<label for="sort">Sort by</label> <select id="sort" name="sort">%s'
               '</select> <button type="submit">Sort</button></form></div>' % (brand_links, esc(here), kept, options))
    pager = ""
    if pages > 1:
        links = "".join('<li><a href="%s"%s>Page %d</a></li>'
                        % (address(page="" if page == 1 else page), ' aria-current="page"' if page == number else "", page)
                        for page in range(1, pages + 1))
        pager = '<nav class="pager" aria-label="Pages"><p>Page %d of %d</p><ul>%s</ul></nav>' % (number, pages, links)
    count = "%d product%s" % (len(products), "" if len(products) == 1 else "s")
    chosen = next((name for name in brands if slugify(name) == brand), "")
    title = CATEGORIES[category] + (": " + chosen if chosen else "")
    body = "%s<p>%s</p>%s%s" % (toolbar, count, tiles(env, page_of(env, products, number)), pager)
    return layout(env, cart, title, body, "listing")


def product_page(env: Environment, cart: Cart, product: Product) -> Reply:
    env.reached.add("product")
    bound = TABS_ID if env.edition.tabs_script_finds_the_tabs else TABS_ID_MISTYPED
    care = CARE[product.category]
    if product.slug == CARE_MISSING:
        env.reached.add("product.kettle-stove")
        if not env.edition.every_product_has_its_care_text:
            care = CARE_FILLER
    panels = [("description", "Description", "<p>%s</p>" % esc(product.blurb)),
              ("specifications", "Specifications",
               "<table><tr><th>Brand</th><td>%s</td></tr><tr><th>Weight</th><td>%s</td></tr>"
               "<tr><th>In short</th><td>%s</td></tr></table>"
               % (esc(product.brand), esc(product.weight), esc(product.detail))),
              ("care", "Care", "<p>%s</p>" % esc(care))]
    tabs = "".join('<button type="button" role="tab" id="tab-%s" aria-controls="panel-%s" aria-selected="%s">%s</button>'
                   % (key, key, "true" if index == 0 else "false", name) for index, (key, name, _) in enumerate(panels))
    shown = "".join('<div role="tabpanel" id="panel-%s" aria-labelledby="tab-%s"%s>%s</div>'
                    % (key, key, "" if index == 0 else " hidden", content)
                    for index, (key, _, content) in enumerate(panels))
    script = ("<script>(function () {"
              "var list = document.getElementById('%s');"
              "list.addEventListener('click', function (event) {"
              "var tab = event.target.closest('[role=\"tab\"]');"
              "if (!tab) { return; }"
              "list.querySelectorAll('[role=\"tab\"]').forEach(function (other) {"
              "var chosen = other === tab;"
              "other.setAttribute('aria-selected', chosen ? 'true' : 'false');"
              "document.getElementById(other.getAttribute('aria-controls')).hidden = !chosen;"
              "});});})();</script>" % bound)
    body = (
        '<p class="go"><a href="%(base)s/c/%(category)s">%(category_name)s</a></p>'
        '<img class="picture" src="%(base)s/img/%(slug)s.svg" alt="%(name)s" width="400" height="300">'
        "<p>%(brand)s</p><p><strong>%(price)s</strong></p>"
        '<form class="buy" method="post" action="%(base)s/cart/add" novalidate>'
        '<input type="hidden" name="slug" value="%(slug)s"><label for="quantity">Quantity</label><input id="quantity" name="quantity" type="number" min="1" max="%(most)d" '
        'value="1"> <button type="submit">Add to cart</button></form>'
        '<div role="tablist" id="%(tabs)s" aria-label="About this product">%(tab_buttons)s</div>%(panels)s%(script)s'
        % {"base": esc(env.base), "category": product.category, "category_name": esc(CATEGORIES[product.category]),
           "slug": product.slug, "name": esc(product.name), "brand": esc(product.brand), "price": money(product.cents),
           "most": QUANTITY_MAX, "tabs": TABS_ID, "tab_buttons": tabs, "panels": shown, "script": script}
    )
    return layout(env, cart, product.name, body, "product")


def sums_table(sums: Sums, coupon: str) -> str:
    discount = ("<tr><th>Discount (%s)</th><td>%s</td></tr>" % (esc(coupon), money(-sums.discount))) if sums.discount else ""
    return ('<table class="sums"><tr><th>Subtotal</th><td>%s</td></tr>%s<tr><th>Shipping</th><td>%s</td></tr>'
            "<tr><th>Total</th><td><strong>%s</strong></td></tr></table>"
            % (money(sums.subtotal), discount, money(sums.shipping), money(sums.total)))


def cart_page(env: Environment, cart: Cart) -> Reply:
    if not cart.lines:
        env.reached.add("cart.empty")
        wording = "Your cart is empty." if env.edition.empty_cart_has_its_wording else "cart.empty.message"
        body = '<p>%s</p><p class="go"><a href="%s/">Continue shopping</a></p>' % (wording, esc(env.base))
        return layout(env, cart, "Your cart", body, "cart")
    if cart.coupon:
        env.reached.add("cart.coupon")
    lines = ""
    for index, (slug, quantity) in enumerate(cart.lines.items(), start=1):
        product = BY_SLUG[slug]
        lines += (
            '<li><a href="%(base)s/p/%(slug)s">%(name)s</a> <span>%(price)s each</span>'
            '<form method="post" action="%(base)s/cart/update" novalidate><input type="hidden" name="slug" value="%(slug)s">'
            '<label for="quantity-%(index)d">Quantity of %(name)s</label> <input id="quantity-%(index)d" name="quantity" '
            'type="number" min="1" max="%(most)d" value="%(quantity)d"> <button type="submit">Update</button></form>'
            "<span>Line total %(line)s</span>"
            '<form method="post" action="%(base)s/cart/remove"><input type="hidden" name="slug" value="%(slug)s">'
            '<button type="submit" aria-label="Remove %(name)s">Remove</button></form></li>'
            % {"base": esc(env.base), "slug": slug, "name": esc(product.name), "price": money(product.cents),
               "index": index, "most": QUANTITY_MAX, "quantity": quantity, "line": money(product.cents * quantity)})
    if cart.coupon:
        code = ('<form method="post" action="%s/cart/coupon"><p>Code %s: %d%% off the products. '
                '<button type="submit" name="code" value="">Remove the code</button></p></form>'
                % (esc(env.base), esc(cart.coupon), COUPONS[cart.coupon]))
    else:
        code = ('<form method="post" action="%s/cart/coupon" novalidate><label for="code">Discount code</label>'
                '<input id="code" name="code" type="text"> <button type="submit">Apply</button></form>' % esc(env.base))
    body = ('<ul class="lines">%s</ul>%s%s<p class="go"><a href="%s/checkout">Go to checkout</a></p>'
            % (lines, code, sums_table(sums_of(env, cart), cart.coupon), esc(env.base)))
    return layout(env, cart, "Your cart", body, "cart")


def quantity_of(text: str) -> Optional[int]:
    return int(text) if text.isdigit() and 1 <= int(text) <= QUANTITY_MAX else None


def cart_add(env: Environment, cart: Cart, form: Dict[str, str]) -> Reply:
    product = BY_SLUG.get(form.get("slug", ""))
    quantity = quantity_of(form.get("quantity", "").strip())
    if product is None:
        return missing(env, cart)
    if quantity is None:
        cart.notice = "Enter a quantity from 1 to %d." % QUANTITY_MAX
        return redirect(env, "/p/" + product.slug)
    if cart.lines.get(product.slug, 0) + quantity > QUANTITY_MAX:
        cart.notice = "Your cart can hold at most %d of one product." % QUANTITY_MAX
        return redirect(env, "/p/" + product.slug)
    cart.lines[product.slug] = cart.lines.get(product.slug, 0) + quantity
    count_again(cart)
    cart.notice = "Added to your cart: %s." % product.name
    return redirect(env, "/cart")


def cart_update(env: Environment, cart: Cart, form: Dict[str, str]) -> Reply:
    slug = form.get("slug", "")
    quantity = quantity_of(form.get("quantity", "").strip())
    if slug not in cart.lines:
        return missing(env, cart)
    if quantity is None:
        cart.notice = "Enter a quantity from 1 to %d." % QUANTITY_MAX
        return redirect(env, "/cart")
    if quantity != cart.lines[slug]:
        env.reached.add("cart.quantity")
    if env.edition.cart_update_stores_the_quantity:
        cart.lines[slug] = quantity
    count_again(cart)
    cart.notice = "Your cart is updated."
    return redirect(env, "/cart")


def cart_remove(env: Environment, cart: Cart, form: Dict[str, str]) -> Reply:
    if form.get("slug", "") not in cart.lines:
        return missing(env, cart)
    removed = BY_SLUG[form["slug"]]
    del cart.lines[removed.slug]
    env.reached.add("cart.remove")
    if env.edition.removing_a_line_updates_the_count:
        count_again(cart)
    if not cart.lines:
        cart.coupon = ""
    cart.notice = "Removed from your cart: %s." % removed.name
    return redirect(env, "/cart")


def cart_coupon(env: Environment, cart: Cart, form: Dict[str, str]) -> Reply:
    code = form.get("code", "").strip().upper()
    if not code:
        cart.notice = "The code is removed." if cart.coupon else "Enter a discount code."
        cart.coupon = ""
    elif code in COUPONS and cart.lines:
        cart.coupon = code
        cart.notice = "The code %s is applied." % code
    else:
        cart.notice = "The code %s is not valid." % code
    return redirect(env, "/cart")


def checkout_errors(env: Environment, form: Dict[str, str]) -> Dict[str, str]:
    """What is wrong with an address form, by field."""
    errors: Dict[str, str] = {}
    for name, label in (("name", "your full name"), ("address", "your street and house number"), ("city", "your city")):
        if not form.get(name, "").strip():
            errors[name] = "Enter %s." % label
    email = form.get("email", "").strip()
    well_formed = re.fullmatch(EMAIL, email) is not None
    if email and not well_formed:
        env.reached.add("checkout.malformed-email")
    if not email or (env.edition.checkout_checks_the_email and not well_formed):
        errors["email"] = "Enter a valid email address."
    phone = form.get("phone", "").strip()
    if phone and not re.fullmatch(PHONE, phone):
        errors["phone"] = "Enter a phone number with digits only, or leave the field empty."
    country = form.get("country", "")
    postcode = form.get("postcode", "").strip()
    if country not in COUNTRIES:
        errors["country"] = "Choose a country."
    else:
        if country != "DK" and re.fullmatch(POSTCODES[country], postcode):
            env.reached.add("checkout.five-digit-postcode")
        checked_as = country if env.edition.postcode_format_follows_the_country else "DK"
        if not re.fullmatch(POSTCODES[checked_as], postcode):
            errors["postcode"] = "Enter a valid postcode for %s." % COUNTRIES[country]
    return errors


def checkout(env: Environment, cart: Cart, method: str, form: Dict[str, str], buyer: str) -> Reply:
    if not cart.lines:
        cart.notice = "Your cart is empty."
        return redirect(env, "/cart")
    if cart.coupon:
        env.reached.add("cart.coupon")
    errors = checkout_errors(env, form) if method == "POST" else {}
    if method == "POST" and not errors:
        number = "AO-%d" % (1001 + len(env.orders))
        env.orders[number] = Order(number, buyer, form["name"].strip(), form["email"].strip(),
                                   tuple(cart.lines.items()), cart.coupon, sums_of(env, cart))
        env.reached.add("order.placed")
        if any(mark in form["name"] for mark in MARKS):
            env.reached.add("order.special-name")
        if env.edition.order_empties_the_cart:
            cart.lines.clear()
            cart.coupon = ""
        count_again(cart)
        return redirect(env, "/order/" + number)

    def text_field(name: str, label: str, autocomplete: str) -> str:
        error = '<p id="%s-error">%s</p>' % (name, esc(errors[name])) if name in errors else ""
        described = ' aria-describedby="%s-error" aria-invalid="true"' % name if name in errors else ""
        return ('<label for="%s">%s</label><input id="%s" name="%s" type="text" autocomplete="%s" value="%s"%s>%s'
                % (name, esc(label), name, name, autocomplete, esc(form.get(name, "")), described, error))

    summary = ('<p role="alert">The order was not placed. Correct the %d marked field%s.</p>'
               % (len(errors), "" if len(errors) == 1 else "s")) if errors else ""
    countries = "".join('<option value="%s"%s>%s</option>'
                        % (code, " selected" if code == form.get("country", "DK") else "", esc(name))
                        for code, name in COUNTRIES.items())
    country_error = '<p id="country-error">%s</p>' % esc(errors["country"]) if "country" in errors else ""
    body = (
        '%(summary)s<form method="post" action="%(base)s/checkout" novalidate>'
        "%(name)s%(email)s%(phone)s%(address)s%(postcode)s%(city)s"
        '<label for="country">Country</label><select id="country" name="country">%(countries)s</select>%(country_error)s'
        "<h2>Your order</h2>%(sums)s"
        "<p>Payment: this shop takes the test payment only. No money moves.</p>"
        '<p><button type="submit">Place the order</button></p></form>'
        % {"summary": summary, "base": esc(env.base),
           "name": text_field("name", "Full name", "name"),
           "email": text_field("email", "Email", "email"),
           "phone": text_field("phone", "Phone (optional)", "tel"),
           "address": text_field("address", "Street and house number", "street-address"),
           "postcode": text_field("postcode", "Postcode. " + POSTCODE_HINT, "postal-code"),
           "city": text_field("city", "City", "address-level2"),
           "countries": countries, "country_error": country_error,
           "sums": sums_table(sums_of(env, cart), cart.coupon)}
    )
    return layout(env, cart, "Checkout", body, "checkout")


def order_page(env: Environment, cart: Cart, order: Order) -> Reply:
    lines = "".join("<li>%d × %s, %s</li>" % (quantity, esc(BY_SLUG[slug].name), money(BY_SLUG[slug].cents * quantity))
                    for slug, quantity in order.lines)
    name = esc(order.name) if env.edition.order_shows_the_name_as_typed else esc(esc(order.name))
    body = ("<p>Thank you, %s.</p><p>We sent a confirmation to %s.</p><ul>%s</ul>%s"
            '<p class="go"><a href="%s/">Back to the shop</a></p>'
            % (name, esc(order.email), lines, sums_table(order.sums, order.coupon), esc(env.base)))
    return layout(env, cart, "Order %s" % order.number, body, "order")


def text_page(env: Environment, cart: Cart, slug: str) -> Reply:
    """A page of words. The page about the shop also leads to the page about repairs."""
    title, words = PAGES[slug]
    if slug == "about":
        repairs = REPAIRS_PAGE if env.edition.about_links_to_the_repairs_page else REPAIRS_PAGE_MISTYPED
        words += '<p class="go"><a href="%s/page/%s">We repair what we sell</a></p>' % (esc(env.base), repairs)
    return layout(env, cart, title, words, "page")


def search(env: Environment, cart: Cart, query: Dict[str, str]) -> Reply:
    asked = query.get("q", "").strip()
    if not asked:
        return layout(env, cart, "Search", "<p>Type a word in the search field above.</p>", "search")
    if len(asked.split()) > 1:
        env.reached.add("search.words")
        if not env.edition.search_takes_several_words:
            return Reply(status=500, body="<!doctype html><title>500 Internal Server Error</title>"
                                          "<h1>Internal Server Error</h1>")
    products = found(asked)
    count = ("No products match" if not products else "1 product matches" if len(products) == 1
             else "%d products match" % len(products))
    body = "<p>%s “%s”.</p>%s" % (count, esc(asked), tiles(env, products) if products else "")
    return layout(env, cart, "Search", body, "search")


def contact(env: Environment, cart: Cart, method: str, form: Dict[str, str]) -> Reply:
    errors: List[str] = []
    if method == "POST":
        if not form.get("name", "").strip():
            errors.append("Enter your name.")
        if not re.fullmatch(EMAIL, form.get("email", "").strip()):
            errors.append("Enter a valid email address.")
        if not form.get("message", "").strip():
            errors.append("Write your message.")
        if not errors:
            env.messages += 1
            cart.notice = "Thank you. We answer within two working days."
            return redirect(env, "/contact")
    alert = '<div role="alert"><ul>%s</ul></div>' % "".join("<li>%s</li>" % error for error in errors) if errors else ""
    body = (
        '%s<form method="post" action="%s/contact" novalidate>'
        '<label for="contact-name">Your name</label><input id="contact-name" name="name" type="text" autocomplete="name" '
        'value="%s"><label for="contact-email">Your email</label><input id="contact-email" name="email" type="text" '
        'autocomplete="email" value="%s"><label for="contact-message">Your message</label>'
        '<textarea id="contact-message" name="message" rows="5">%s</textarea>'
        '<p><button type="submit">Send the message</button></p></form>'
        % (alert, esc(env.base), esc(form.get("name", "")), esc(form.get("email", "")), esc(form.get("message", "")))
    )
    return layout(env, cart, "Contact", body, "page")


def newsletter(env: Environment, cart: Cart, form: Dict[str, str]) -> Reply:
    email = form.get("email", "").strip()
    if not re.fullmatch(EMAIL, email):
        cart.notice = "Enter a valid email address for the newsletter."
    elif email.lower() in env.subscribers:
        cart.notice = "%s already gets our newsletter." % email
    else:
        env.subscribers.append(email.lower())
        cart.notice = "You are subscribed: %s." % email
    return redirect(env, "/")


def asset(env: Environment, parts: List[str]) -> Optional[Reply]:
    """The stylesheet, a product's picture, or the mark of a page drawn on a narrow screen."""
    if parts == ["shop.css"]:
        return Reply(body=stylesheet(env), content_type="text/css; charset=utf-8")
    if len(parts) == 2 and parts[0] == "img" and parts[1].endswith(".svg"):
        product = BY_SLUG.get(parts[1][:-4])
        if product is None:
            return None
        if product.slug == PICTURE_MISSING:
            env.reached.add("picture.trail-stove")
            if not env.edition.every_product_has_its_picture:
                return Reply(status=404, body="Not found\n", content_type="text/plain; charset=utf-8")
        return Reply(body=picture(product), content_type="image/svg+xml")
    if len(parts) == 2 and parts[0] == "px":
        kind = re.fullmatch(r"narrow-([a-z]+)\.gif", parts[1])
        if kind and kind.group(1) in KINDS:
            env.reached.add("narrow." + kind.group(1))
            return Reply(body=PIXEL, content_type="image/gif")
    return None


def respond(env: Environment, method: str, path: str, query: Dict[str, str], form: Dict[str, str], buyer: str) -> Reply:
    """Answer one request to an environment. `path` starts after the environment's own prefix."""
    env.hits += 1
    cart = env.carts.setdefault(buyer, Cart())
    parts = [part for part in path.split("/") if part]
    reply = asset(env, parts) if method == "GET" else None
    if reply is not None:
        return reply
    posts = {"add": cart_add, "update": cart_update, "remove": cart_remove, "coupon": cart_coupon}
    if not parts:
        return home(env, cart)
    if len(parts) == 2 and parts[0] == "c" and parts[1] in CATEGORIES:
        return listing(env, cart, parts[1], query)
    if len(parts) == 2 and parts[0] == "p" and parts[1] in BY_SLUG:
        return product_page(env, cart, BY_SLUG[parts[1]])
    if parts == ["cart"]:
        return cart_page(env, cart)
    if len(parts) == 2 and parts[0] == "cart" and parts[1] in posts and method == "POST":
        return posts[parts[1]](env, cart, form)
    if parts == ["checkout"]:
        return checkout(env, cart, method, form, buyer)
    if len(parts) == 2 and parts[0] == "order" and parts[1] in env.orders and env.orders[parts[1]].buyer == buyer:
        return order_page(env, cart, env.orders[parts[1]])
    if parts == ["search"]:
        return search(env, cart, query)
    if len(parts) == 2 and parts[0] == "page" and parts[1] in (SHIPPING_PAGE, SHIPPING_PAGE_MISTYPED):
        env.reached.add("footer.shipping")
    if len(parts) == 2 and parts[0] == "page" and parts[1] in (REPAIRS_PAGE, REPAIRS_PAGE_MISTYPED):
        env.reached.add("about.repairs")
    if len(parts) == 2 and parts[0] == "page" and parts[1] in PAGES:
        return text_page(env, cart, parts[1])
    if parts == ["contact"]:
        return contact(env, cart, method, form)
    if parts == ["newsletter"] and method == "POST":
        return newsletter(env, cart, form)
    return missing(env, cart)


class Shops:
    """Every environment of one process, behind one lock."""

    def __init__(self, token: str) -> None:
        self.token = token
        self.environments: Dict[str, Environment] = {}
        self.lock = threading.Lock()

    def create(self, edition_name: str, label: str) -> Environment:
        with self.lock:
            env = Environment(secrets.token_hex(4), edition_name, label)
            self.environments[env.id] = env
            return env

    def dump(self) -> Dict[str, object]:
        with self.lock:
            return {"environments": [env.summary() for env in self.environments.values()]}


class Server(ThreadingHTTPServer):
    """A server that keeps the connections of a whole page waiting: a browser asks for a page's pictures at once."""

    request_queue_size = 128
    daemon_threads = True


def make_handler(shops: Shops):
    class Handler(BaseHTTPRequestHandler):
        server_version = "AcmeOutdoor"

        def log_message(self, format: str, *args: object) -> None:
            return

        def _form(self) -> Dict[str, str]:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length).decode("utf-8", "replace") if length else ""
            return {key: values[-1] for key, values in parse_qs(raw, keep_blank_values=True).items()}

        def _send(self, status: int, content_type: str, body: Union[str, bytes],
                  extra: Optional[List[Tuple[str, str]]] = None) -> None:
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            for name, value in extra or []:
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        def _admin(self, method: str, parts: List[str], form: Dict[str, str]) -> None:
            if len(parts) != 3 or parts[1] != shops.token:
                self._send(404, "text/plain; charset=utf-8", "Not found\n")
            elif parts[2] == "environments" and method == "POST" and form.get("edition") in EDITIONS:
                env = shops.create(form["edition"], form.get("label", ""))
                self._send(200, "application/json", json.dumps({"id": env.id, "path": env.base + "/"}))
            elif parts[2] == "dump" and method == "GET":
                self._send(200, "application/json", json.dumps(shops.dump()))
            else:
                self._send(404, "text/plain; charset=utf-8", "Not found\n")

        def _handle(self, method: str) -> None:
            split = urlsplit(self.path)
            parts = [part for part in split.path.split("/") if part]
            form = self._form() if method == "POST" else {}
            if parts and parts[0] == "__admin":
                self._admin(method, parts, form)
                return
            env = shops.environments.get(parts[1]) if len(parts) >= 2 and parts[0] == "e" else None
            if env is None:
                self._send(404, "text/plain; charset=utf-8", "Not found\n")
                return
            cookies = dict(item.strip().split("=", 1) for item in (self.headers.get("Cookie") or "").split(";") if "=" in item)
            query = {key: values[-1] for key, values in parse_qs(split.query, keep_blank_values=True).items()}
            buyer = cookies.get("buyer", "")
            extra: List[Tuple[str, str]] = []
            with shops.lock:
                if buyer not in env.carts:
                    buyer = secrets.token_hex(8)
                    extra.append(("Set-Cookie", "buyer=%s; Path=%s/; HttpOnly; SameSite=Lax" % (buyer, env.base)))
                reply = respond(env, method, "/" + "/".join(parts[2:]), query, form, buyer)
            if reply.location:
                extra.append(("Location", reply.location))
            self._send(reply.status, reply.content_type, reply.body, extra)

        def do_GET(self) -> None:
            self._handle("GET")

        def do_POST(self) -> None:
            self._handle("POST")

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=0, help="port on 127.0.0.1; 0 takes a free one")
    parser.add_argument("--ready-file", required=True, help="where to write the port and the admin token once listening")
    args = parser.parse_args()
    shops = Shops(secrets.token_urlsafe(16))
    server = Server(("127.0.0.1", args.port), make_handler(shops))
    with open(args.ready_file, "w", encoding="utf-8") as handle:
        json.dump({"port": server.server_address[1], "token": shops.token}, handle)
    sys.stderr.write("acme-outdoor listening on 127.0.0.1:%d\n" % server.server_address[1])
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
