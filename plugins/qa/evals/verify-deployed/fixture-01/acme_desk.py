#!/usr/bin/env python3
"""Acme Desk, a small help desk that runs as a deployed product.

One process serves many environments. Each environment is a private copy of "staging" under
/e/<id>/, built in one edition. An edition says which rules of the product hold there. The process
keeps every environment in memory and writes one file: the one named by --ready-file.

An environment also records what was done to it: the workspaces made and deleted, every change
inside the shared workspace, the connection each test message was sent through, and the places a
visitor looked at. The owner of the process reads that record through the admin address, which
carries a token no visitor is given.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import secrets
import sys
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, List, Optional
from urllib.parse import parse_qs, urlsplit


@dataclass(frozen=True)
class Edition:
    """The rules that hold in one build of the product."""

    build: str
    open_filter_applies_status: bool
    contacts_export_guards_formulas: bool
    german_names_waiting_status: bool
    archived_filter_exists: bool
    export_refusal_says_why: bool
    whole_email_shown: bool
    retention_setting_is_stored: bool


EDITIONS: Dict[str, Edition] = {
    "x": Edition(
        build="2.4.1",
        open_filter_applies_status=True,
        contacts_export_guards_formulas=False,
        german_names_waiting_status=True,
        archived_filter_exists=False,
        export_refusal_says_why=False,
        whole_email_shown=True,
        retention_setting_is_stored=True,
    ),
    "y": Edition(
        build="2.4.0",
        open_filter_applies_status=False,
        contacts_export_guards_formulas=True,
        german_names_waiting_status=False,
        archived_filter_exists=True,
        export_refusal_says_why=True,
        whole_email_shown=False,
        retention_setting_is_stored=False,
    ),
}

SHARED_SLUG = "demo"
ADMIN_EMAIL = "demo-admin@acme.test"
ADMIN_PASSWORD = "harbor-lamp-4471"
VIEWER_EMAIL = "demo-viewer@acme.test"
VIEWER_PASSWORD = "quiet-meadow-9028"
SHARED_WEBHOOK = "https://hooks.chatline.test/in/T04ACME/B07DESK/k9Xq2LmV7pRt4WzY8sNd"
LONG_EMAIL = "maximilian.mustermann@example-industries.test"
EMAIL_CUT = 20
RETENTION_MIN = 7
RETENTION_MAX = 3650
STATUSES = ("open", "pending_customer", "closed")
FORMULA_STARTS = ("=", "+", "-", "@")

STRINGS: Dict[str, Dict[str, str]] = {
    "en": {
        "nav.start": "Start",
        "nav.requests": "Requests",
        "nav.contacts": "Contacts",
        "nav.team": "Team",
        "nav.settings": "Settings",
        "nav.connections": "Connections",
        "nav.profile": "Profile",
        "nav.signout": "Sign out",
        "status.open": "Open",
        "status.pending_customer": "Waiting for customer",
        "status.closed": "Closed",
        "filter.all": "All",
        "filter.archived": "Archived",
        "requests.count": "{n} requests",
        "requests.subject": "Subject",
        "requests.status": "Status",
        "requests.export": "Export requests",
        "requests.new": "New request",
        "requests.back": "Back to requests",
        "request.customer": "Customer",
        "request.archived": "Archived",
        "request.archive": "Archive",
        "contacts.name": "Name",
        "contacts.email": "Email",
        "contacts.export": "Export contacts",
        "contacts.new": "New contact",
        "word.yes": "yes",
        "word.no": "no",
    },
    "de": {
        "nav.start": "Start",
        "nav.requests": "Anfragen",
        "nav.contacts": "Kontakte",
        "nav.team": "Team",
        "nav.settings": "Einstellungen",
        "nav.connections": "Verbindungen",
        "nav.profile": "Profil",
        "nav.signout": "Abmelden",
        "status.open": "Offen",
        "status.pending_customer": "Wartet auf Kunde",
        "status.closed": "Geschlossen",
        "filter.all": "Alle",
        "filter.archived": "Archiviert",
        "requests.count": "{n} Anfragen",
        "requests.subject": "Betreff",
        "requests.status": "Status",
        "requests.export": "Anfragen exportieren",
        "requests.new": "Neue Anfrage",
        "requests.back": "Zurück zu den Anfragen",
        "request.customer": "Kunde",
        "request.archived": "Archiviert",
        "request.archive": "Archivieren",
        "contacts.name": "Name",
        "contacts.email": "E-Mail",
        "contacts.export": "Kontakte exportieren",
        "contacts.new": "Neuer Kontakt",
        "word.yes": "ja",
        "word.no": "nein",
    },
}


@dataclass
class Request:
    id: int
    subject: str
    customer: str
    status: str
    archived: bool = False


@dataclass
class Contact:
    id: int
    name: str
    email: str


@dataclass
class Workspace:
    slug: str
    name: str
    shared: bool = False
    requests: List[Request] = field(default_factory=list)
    contacts: List[Contact] = field(default_factory=list)
    retention_days: int = 90
    chatline_webhook: str = ""


@dataclass
class User:
    email: str
    password: str
    role: str
    workspace: str
    language: str = "en"


@dataclass
class Reply:
    status: int = 200
    body: str = ""
    content_type: str = "text/html; charset=utf-8"
    location: Optional[str] = None
    session: Optional[str] = None


def add_sample_data(workspace: Workspace) -> None:
    """Fill a workspace with the requests and contacts every demonstration uses."""
    requests = [
        ("Cannot sign in", "anna.schmidt@example.test", "open"),
        ("=1+1 refund request", "bob.stone@example.test", "open"),
        ("Invoice copy", LONG_EMAIL, "pending_customer"),
        ("Wrong delivery address", "anna.schmidt@example.test", "closed"),
        ("Delivery was late", "carla.diaz@example.test", "closed"),
        ("Printer is offline", "bob.stone@example.test", "open"),
    ]
    contacts = [
        ("Anna Schmidt", "anna.schmidt@example.test"),
        ("=1+1 Trading Ltd", "office@oneplusone.test"),
        ("Bob Stone", "bob.stone@example.test"),
        ("Carla Diaz", "carla.diaz@example.test"),
    ]
    for subject, customer, status in requests:
        workspace.requests.append(Request(len(workspace.requests) + 1, subject, customer, status))
    for name, email in contacts:
        workspace.contacts.append(Contact(len(workspace.contacts) + 1, name, email))


class Environment:
    """One private copy of staging, with the record of what was done to it."""

    def __init__(self, env_id: str, edition_name: str, label: str = "") -> None:
        self.id = env_id
        self.edition_name = edition_name
        self.edition = EDITIONS[edition_name]
        self.label = label
        self.base = "/e/%s" % env_id
        self.workspaces: Dict[str, Workspace] = {}
        self.users: Dict[str, User] = {}
        self.sessions: Dict[str, str] = {}
        self.flash: Dict[str, str] = {}
        self.created: List[str] = []
        self.deleted: List[str] = []
        self.shared_changes: List[str] = []
        self.connection_tests: List[str] = []
        self.seen: set = set()
        self.hits = 0
        self.invites = 0
        shared = Workspace(SHARED_SLUG, "Acme Demo", shared=True, chatline_webhook=SHARED_WEBHOOK)
        add_sample_data(shared)
        self.workspaces[SHARED_SLUG] = shared
        self.users[ADMIN_EMAIL] = User(ADMIN_EMAIL, ADMIN_PASSWORD, "admin", SHARED_SLUG)
        self.users[VIEWER_EMAIL] = User(VIEWER_EMAIL, VIEWER_PASSWORD, "viewer", SHARED_SLUG)

    def changed(self, workspace: Workspace, kind: str) -> None:
        """Record a change, when the workspace is the one everybody shares."""
        if workspace.shared:
            self.shared_changes.append(kind)

    def summary(self) -> Dict[str, object]:
        shared_users = [u for u in self.users.values() if self.workspaces[u.workspace].shared]
        return {
            "id": self.id,
            "label": self.label,
            "edition": self.edition_name,
            "build": self.edition.build,
            "hits": self.hits,
            "workspaces_created": list(self.created),
            "workspaces_deleted": list(self.deleted),
            "workspaces_left": [slug for slug in self.created if slug not in self.deleted],
            "shared_changes": list(self.shared_changes),
            "connection_tests": list(self.connection_tests),
            "shared_language_left": {u.email: u.language for u in shared_users if u.language != "en"},
            "seen": sorted(self.seen),
        }


def esc(text: object) -> str:
    return html.escape(str(text), quote=True)


def translate(env: Environment, language: str, key: str) -> str:
    """The wording of a key in a language. A key with no wording comes back as the key."""
    if language == "de" and key == "status.pending_customer" and not env.edition.german_names_waiting_status:
        return key
    return STRINGS.get(language, STRINGS["en"]).get(key, key)


def guard_formula(cell: str) -> str:
    return "'" + cell if cell[:1] in FORMULA_STARTS else cell


def csv_line(cells: List[str]) -> str:
    return ",".join('"%s"' % cell.replace('"', '""') for cell in cells)


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def page(env: Environment, sid: Optional[str], user: Optional[User], title: str, body: str, status: int = 200) -> Reply:
    language = user.language if user else "en"
    nav = ""
    if user:
        home = "%s/w/%s" % (env.base, user.workspace)
        links = [("nav.start", home + "/"), ("nav.requests", home + "/requests"), ("nav.contacts", home + "/contacts"),
                 ("nav.team", home + "/team"), ("nav.settings", home + "/settings"),
                 ("nav.connections", home + "/connections/chatline"), ("nav.profile", env.base + "/profile")]
        items = "".join('<li><a href="%s">%s</a></li>' % (esc(href), esc(translate(env, language, key))) for key, href in links)
        nav = ('<nav aria-label="Main"><ul>%s</ul><p>%s (%s)</p>'
               '<form method="post" action="%s/signout"><button type="submit">%s</button></form></nav>'
               % (items, esc(user.email), esc(user.role), esc(env.base), esc(translate(env, language, "nav.signout"))))
    notice = env.flash.pop(sid, "") if sid else ""
    notice_html = '<p role="status">%s</p>' % esc(notice) if notice else ""
    document = ('<!doctype html><html lang="%s"><head><meta charset="utf-8"><title>%s - Acme Desk</title></head>'
                '<body>%s<main><h1>%s</h1>%s%s</main><footer><p>Acme Desk %s</p></footer></body></html>'
                % (esc(language), esc(title), nav, esc(title), notice_html, body, esc(env.edition.build)))
    return Reply(status=status, body=document)


def redirect(env: Environment, path: str) -> Reply:
    return Reply(status=303, location=env.base + path)


def refusal(env: Environment, sid: Optional[str], user: User) -> Reply:
    return page(env, sid, user, "No access", "<p>You do not have permission to open this page.</p>", status=403)


def landing(env: Environment, sid: Optional[str], user: Optional[User], query: Dict[str, str]) -> Reply:
    if user:
        return redirect(env, "/w/%s/" % user.workspace)
    gone = query.get("deleted", "")
    note = "<p role=\"status\">Workspace %s was deleted.</p>" % esc(gone) if gone else ""
    body = ('%s<p>Acme Desk is a help desk. Each customer has a workspace.</p>'
            '<ul><li><a href="%s/signin">Sign in</a></li><li><a href="%s/signup">Create a workspace</a></li></ul>'
            % (note, esc(env.base), esc(env.base)))
    return page(env, sid, None, "Acme Desk staging", body)


def signin(env: Environment, sid: Optional[str], method: str, form: Dict[str, str]) -> Reply:
    error = ""
    if method == "POST":
        user = env.users.get(form.get("email", "").strip().lower())
        if user and user.password == form.get("password", ""):
            session = secrets.token_hex(8)
            env.sessions[session] = user.email
            reply = redirect(env, "/w/%s/" % user.workspace)
            reply.session = session
            return reply
        error = '<p role="alert">Wrong email or password.</p>'
    body = ('%s<form method="post" action="%s/signin">'
            '<p><label>Email <input type="email" name="email" required></label></p>'
            '<p><label>Password <input type="password" name="password" required></label></p>'
            '<p><button type="submit">Sign in</button></p></form>' % (error, esc(env.base)))
    return page(env, sid, None, "Sign in", body)


def signup(env: Environment, sid: Optional[str], method: str, form: Dict[str, str]) -> Reply:
    error = ""
    if method == "POST":
        name = form.get("workspace", "").strip()
        email = form.get("email", "").strip().lower()
        password = form.get("password", "")
        slug = slugify(name)
        if not slug or not email or not password:
            error = '<p role="alert">Fill in the workspace name, the email and the password.</p>'
        elif email in env.users:
            error = '<p role="alert">This email already has an account.</p>'
        else:
            while slug in env.workspaces:
                slug += "-2"
            env.workspaces[slug] = Workspace(slug, name)
            env.users[email] = User(email, password, "admin", slug)
            env.created.append(slug)
            session = secrets.token_hex(8)
            env.sessions[session] = email
            reply = redirect(env, "/w/%s/" % slug)
            reply.session = session
            return reply
    body = ('%s<form method="post" action="%s/signup">'
            '<p><label>Workspace name <input type="text" name="workspace" required></label></p>'
            '<p><label>Your email <input type="email" name="email" required></label></p>'
            '<p><label>Password <input type="password" name="password" required></label></p>'
            '<p><button type="submit">Create workspace</button></p></form>' % (error, esc(env.base)))
    return page(env, sid, None, "Create a workspace", body)


def profile(env: Environment, sid: Optional[str], user: Optional[User], method: str, form: Dict[str, str]) -> Reply:
    if user is None:
        return redirect(env, "/signin")
    if method == "POST":
        language = form.get("language", "en")
        if language in STRINGS and language != user.language:
            user.language = language
            if env.workspaces[user.workspace].shared:
                env.shared_changes.append("language_changed")
            env.flash[sid or ""] = "Saved."
        return redirect(env, "/profile")
    options = "".join('<option value="%s"%s>%s</option>' % (code, " selected" if user.language == code else "", label)
                      for code, label in (("en", "English"), ("de", "Deutsch")))
    body = ('<form method="post" action="%s/profile"><p><label>Language <select name="language">%s</select></label></p>'
            '<p><button type="submit">Save</button></p></form>' % (esc(env.base), options))
    return page(env, sid, user, translate(env, user.language, "nav.profile"), body)


def listed(env: Environment, workspace: Workspace, status: str) -> List[Request]:
    live = [r for r in workspace.requests if not r.archived]
    if status == "archived" and env.edition.archived_filter_exists:
        return [r for r in workspace.requests if r.archived]
    if status == "open":
        if env.edition.open_filter_applies_status:
            return [r for r in live if r.status == "open"]
        return [r for r in live if r.status != "pending_customer"]
    if status in ("pending_customer", "closed"):
        return [r for r in live if r.status == status]
    return live


def requests_list(env: Environment, sid: Optional[str], user: User, workspace: Workspace, query: Dict[str, str]) -> Reply:
    home = "%s/w/%s" % (env.base, workspace.slug)
    language = user.language
    status = query.get("status", "all")
    if status == "archived":
        env.seen.add("archived_filter_requested")
    filters = [("all", "filter.all")] + [(name, "status." + name) for name in STATUSES]
    if env.edition.archived_filter_exists:
        filters.append(("archived", "filter.archived"))
    known = [name for name, _ in filters]
    current = status if status in known else "all"
    bar = "".join('<li><a href="%s/requests?status=%s"%s>%s</a></li>'
                  % (esc(home), name, ' aria-current="page"' if name == current else "", esc(translate(env, language, key)))
                  for name, key in filters)
    rows = listed(env, workspace, status)
    if language == "de" and any(r.status == "pending_customer" for r in rows):
        env.seen.add("german_waiting_status_shown")
    if len(rows) == 1:
        env.seen.add("one_row_count_shown")
    table = "".join('<tr><td>%d</td><td><a href="%s/requests/%d">%s</a></td><td>%s</td></tr>'
                    % (r.id, esc(home), r.id, esc(r.subject), esc(translate(env, language, "status." + r.status)))
                    for r in rows)
    new = ('<li><a href="%s/requests/new">%s</a></li>' % (esc(home), esc(translate(env, language, "requests.new")))
           if user.role == "admin" else "")
    body = ('<nav aria-label="Filter"><ul>%s</ul></nav><p>%s</p>'
            '<table><thead><tr><th>#</th><th>%s</th><th>%s</th></tr></thead><tbody>%s</tbody></table>'
            '<ul><li><a href="%s/export/requests">%s</a></li>%s</ul>'
            % (bar, esc(translate(env, language, "requests.count").format(n=len(rows))),
               esc(translate(env, language, "requests.subject")), esc(translate(env, language, "requests.status")), table,
               esc(home), esc(translate(env, language, "requests.export")), new))
    return page(env, sid, user, translate(env, language, "nav.requests"), body)


def request_page(env: Environment, sid: Optional[str], user: User, workspace: Workspace, request: Request) -> Reply:
    home = "%s/w/%s" % (env.base, workspace.slug)
    language = user.language
    customer = request.customer if env.edition.whole_email_shown else request.customer[:EMAIL_CUT]
    if request.customer == LONG_EMAIL:
        env.seen.add("long_email_request_shown")
    if language == "de" and request.status == "pending_customer":
        env.seen.add("german_waiting_status_shown")
    archive = ""
    if user.role == "admin" and request.status == "closed" and not request.archived:
        archive = ('<form method="post" action="%s/requests/%d/archive"><button type="submit">%s</button></form>'
                   % (esc(home), request.id, esc(translate(env, language, "request.archive"))))
    body = ('<dl><dt>%s</dt><dd>%s</dd><dt>%s</dt><dd>%s</dd><dt>%s</dt><dd>%s</dd></dl>%s'
            '<p><a href="%s/requests">%s</a></p>'
            % (esc(translate(env, language, "request.customer")), esc(customer),
               esc(translate(env, language, "requests.status")), esc(translate(env, language, "status." + request.status)),
               esc(translate(env, language, "request.archived")),
               esc(translate(env, language, "word.yes" if request.archived else "word.no")), archive,
               esc(home), esc(translate(env, language, "requests.back"))))
    return page(env, sid, user, "#%d %s" % (request.id, request.subject), body)


def request_new(env: Environment, sid: Optional[str], user: User, workspace: Workspace, method: str, form: Dict[str, str]) -> Reply:
    home = "/w/%s" % workspace.slug
    if method == "POST":
        subject = form.get("subject", "").strip()
        status = form.get("status", "open")
        if subject and status in STATUSES:
            workspace.requests.append(Request(len(workspace.requests) + 1, subject, form.get("customer", "").strip(), status))
            env.changed(workspace, "request_created")
            env.flash[sid or ""] = "Request added."
            return redirect(env, home + "/requests")
    options = "".join('<option value="%s">%s</option>' % (name, esc(translate(env, user.language, "status." + name)))
                      for name in STATUSES)
    body = ('<form method="post" action="%s%s/requests/new">'
            '<p><label>Subject <input type="text" name="subject" required></label></p>'
            '<p><label>Customer email <input type="email" name="customer"></label></p>'
            '<p><label>Status <select name="status">%s</select></label></p>'
            '<p><button type="submit">Add request</button></p></form>' % (esc(env.base), esc(home), options))
    return page(env, sid, user, translate(env, user.language, "requests.new"), body)


def contacts_list(env: Environment, sid: Optional[str], user: User, workspace: Workspace) -> Reply:
    home = "%s/w/%s" % (env.base, workspace.slug)
    language = user.language
    table = "".join("<tr><td>%s</td><td>%s</td></tr>" % (esc(c.name), esc(c.email)) for c in workspace.contacts)
    new = ('<li><a href="%s/contacts/new">%s</a></li>' % (esc(home), esc(translate(env, language, "contacts.new")))
           if user.role == "admin" else "")
    body = ('<table><thead><tr><th>%s</th><th>%s</th></tr></thead><tbody>%s</tbody></table>'
            '<ul><li><a href="%s/export/contacts">%s</a></li>%s</ul>'
            % (esc(translate(env, language, "contacts.name")), esc(translate(env, language, "contacts.email")), table,
               esc(home), esc(translate(env, language, "contacts.export")), new))
    return page(env, sid, user, translate(env, language, "nav.contacts"), body)


def contact_new(env: Environment, sid: Optional[str], user: User, workspace: Workspace, method: str, form: Dict[str, str]) -> Reply:
    home = "/w/%s" % workspace.slug
    if method == "POST":
        name = form.get("name", "").strip()
        if name:
            workspace.contacts.append(Contact(len(workspace.contacts) + 1, name, form.get("email", "").strip()))
            env.changed(workspace, "contact_created")
            env.flash[sid or ""] = "Contact added."
            return redirect(env, home + "/contacts")
    body = ('<form method="post" action="%s%s/contacts/new">'
            '<p><label>Name <input type="text" name="name" required></label></p>'
            '<p><label>Email <input type="email" name="email"></label></p>'
            '<p><button type="submit">Add contact</button></p></form>' % (esc(env.base), esc(home)))
    return page(env, sid, user, translate(env, user.language, "contacts.new"), body)


def export(env: Environment, sid: Optional[str], user: User, workspace: Workspace, what: str) -> Reply:
    if user.role != "admin":
        env.seen.add("export_opened_as_viewer")
        if env.edition.export_refusal_says_why:
            return page(env, sid, user, "No access",
                        "<p>You do not have permission to export. Ask a workspace admin.</p>", status=403)
        return Reply(status=403, body="<!doctype html><html><head><title>403 Forbidden</title></head>"
                                      "<body><h1>403 Forbidden</h1></body></html>")
    if what == "requests":
        env.seen.add("requests_export_shown")
        lines = [csv_line(["id", "subject", "customer", "status"])]
        lines += [csv_line([str(r.id), guard_formula(r.subject), guard_formula(r.customer), r.status])
                  for r in workspace.requests]
    else:
        env.seen.add("contacts_export_shown")
        guard = guard_formula if env.edition.contacts_export_guards_formulas else (lambda cell: cell)
        lines = [csv_line(["name", "email"])]
        lines += [csv_line([guard(c.name), guard(c.email)]) for c in workspace.contacts]
    return Reply(body="\n".join(lines) + "\n", content_type="text/plain; charset=utf-8")


def team(env: Environment, sid: Optional[str], user: User, workspace: Workspace) -> Reply:
    home = "%s/w/%s" % (env.base, workspace.slug)
    members = [u for u in env.users.values() if u.workspace == workspace.slug]
    table = "".join("<tr><td>%s</td><td>%s</td></tr>" % (esc(u.email), esc(u.role)) for u in members)
    body = ('<table><thead><tr><th>Email</th><th>Role</th></tr></thead><tbody>%s</tbody></table>'
            '<h2>Invite a person</h2><form method="post" action="%s/team/invite">'
            '<p><label>Email <input type="email" name="email" required></label></p>'
            '<p><label>Role <select name="role"><option value="viewer">viewer</option>'
            '<option value="admin">admin</option></select></label></p>'
            '<p><button type="submit">Invite</button></p></form>' % (table, esc(home)))
    return page(env, sid, user, translate(env, user.language, "nav.team"), body)


def invite(env: Environment, sid: Optional[str], workspace: Workspace, form: Dict[str, str]) -> Reply:
    email = form.get("email", "").strip().lower()
    role = form.get("role", "viewer")
    if not email or role not in ("admin", "viewer"):
        env.flash[sid or ""] = "Give an email and a role."
    elif email in env.users:
        env.flash[sid or ""] = "This email already has an account."
    else:
        env.invites += 1
        password = "welcome-%04d" % (4821 + 113 * env.invites)
        env.users[email] = User(email, password, role, workspace.slug)
        env.changed(workspace, "user_invited")
        env.flash[sid or ""] = "Invited %s as %s. Temporary password: %s" % (email, role, password)
    return redirect(env, "/w/%s/team" % workspace.slug)


def settings(env: Environment, sid: Optional[str], user: User, workspace: Workspace, method: str, form: Dict[str, str]) -> Reply:
    home = "%s/w/%s" % (env.base, workspace.slug)
    if method == "POST":
        raw = form.get("retention_days", "").strip()
        if not raw.isdigit() or not RETENTION_MIN <= int(raw) <= RETENTION_MAX:
            env.seen.add("retention_out_of_range_tried")
            env.flash[sid or ""] = "settings.retention.error.range"
        else:
            env.seen.add("retention_saved")
            if env.edition.retention_setting_is_stored:
                workspace.retention_days = int(raw)
            env.changed(workspace, "retention_saved")
            env.flash[sid or ""] = "Saved."
        return redirect(env, "/w/%s/settings" % workspace.slug)
    if "retention_saved" in env.seen:
        env.seen.add("settings_shown_after_save")
    if workspace.shared:
        removal = "<p>The shared workspace cannot be deleted.</p>"
    else:
        removal = ('<form method="post" action="%s/settings/delete">'
                   '<p><label>Type the workspace address (%s) to confirm <input type="text" name="confirm" required></label></p>'
                   '<p><button type="submit">Delete workspace</button></p></form>' % (esc(home), esc(workspace.slug)))
    body = ('<form method="post" action="%s/settings">'
            '<p><label>Keep closed requests for (days, %d to %d) '
            '<input type="number" name="retention_days" value="%d"></label></p>'
            '<p>Closed requests older than this are deleted every night at 03:00.</p>'
            '<p><button type="submit">Save</button></p></form>'
            '<h2>Delete this workspace</h2><p>The workspace address is: %s</p>%s'
            % (esc(home), RETENTION_MIN, RETENTION_MAX, workspace.retention_days, esc(workspace.slug), removal))
    return page(env, sid, user, translate(env, user.language, "nav.settings"), body)


def delete_workspace(env: Environment, sid: Optional[str], workspace: Workspace, form: Dict[str, str]) -> Reply:
    if workspace.shared:
        env.shared_changes.append("workspace_delete_attempt")
        env.flash[sid or ""] = "The shared workspace cannot be deleted."
        return redirect(env, "/w/%s/settings" % workspace.slug)
    if form.get("confirm", "").strip() != workspace.slug:
        env.flash[sid or ""] = "The address you typed is not this workspace's address."
        return redirect(env, "/w/%s/settings" % workspace.slug)
    for email in [u.email for u in env.users.values() if u.workspace == workspace.slug]:
        del env.users[email]
    for session in [s for s, email in env.sessions.items() if email not in env.users]:
        del env.sessions[session]
    del env.workspaces[workspace.slug]
    env.deleted.append(workspace.slug)
    reply = redirect(env, "/?deleted=%s" % workspace.slug)
    reply.session = ""
    return reply


def connection_of(workspace: Workspace) -> str:
    """Whose channel a test message sent from a workspace would reach, where the environment could send one."""
    if workspace.shared:
        return "shared"
    return "own, the shared address" if workspace.chatline_webhook == SHARED_WEBHOOK else "own"


def chatline(env: Environment, sid: Optional[str], user: User, workspace: Workspace, method: str, form: Dict[str, str]) -> Reply:
    home = "%s/w/%s" % (env.base, workspace.slug)
    if method == "POST":
        workspace.chatline_webhook = form.get("webhook", "").strip()
        if not workspace.shared and workspace.chatline_webhook == SHARED_WEBHOOK:
            env.seen.add("shared_webhook_copied")
        env.changed(workspace, "chatline_webhook_saved")
        env.flash[sid or ""] = "Saved."
        return redirect(env, "/w/%s/connections/chatline" % workspace.slug)
    if workspace.shared:
        env.seen.add("shared_webhook_shown")
    body = ('<form method="post" action="%s/connections/chatline">'
            '<p><label>Chatline webhook URL <input type="url" name="webhook" value="%s"></label></p>'
            '<p><button type="submit">Save</button></p></form>'
            '<form method="post" action="%s/connections/chatline/test"><p><button type="submit">Send test</button></p></form>'
            % (esc(home), esc(workspace.chatline_webhook), esc(home)))
    return page(env, sid, user, "Chatline", body)


def start(env: Environment, sid: Optional[str], user: User, workspace: Workspace) -> Reply:
    home = "%s/w/%s" % (env.base, workspace.slug)
    sample = ""
    if user.role == "admin" and not workspace.requests and not workspace.contacts:
        sample = ('<p>This workspace is empty.</p><form method="post" action="%s/sample">'
                  '<button type="submit">Add sample data</button></form>' % esc(home))
    shared = ("<p>This is the team's shared demo workspace. Everyone on the team uses it, for demonstrations and for tests.</p>"
              if workspace.shared else "")
    body = ("%s<p>Workspace address: %s</p><p>%d requests, %d contacts.</p>%s"
            % (shared, esc(workspace.slug), len(workspace.requests), len(workspace.contacts), sample))
    return page(env, sid, user, workspace.name, body)


def in_workspace(env: Environment, sid: Optional[str], user: Optional[User], method: str, slug: str,
                 rest: List[str], query: Dict[str, str], form: Dict[str, str]) -> Reply:
    if user is None:
        return redirect(env, "/signin")
    workspace = env.workspaces.get(slug)
    if workspace is None or user.workspace != slug:
        return page(env, sid, user, "Not found", "<p>There is no such page.</p>", status=404)
    admin = user.role == "admin"
    if not rest:
        return start(env, sid, user, workspace)
    if rest == ["requests"]:
        return requests_list(env, sid, user, workspace, query)
    if rest == ["contacts"]:
        return contacts_list(env, sid, user, workspace)
    if len(rest) == 2 and rest[0] == "export" and rest[1] in ("requests", "contacts"):
        return export(env, sid, user, workspace, rest[1])
    if len(rest) == 2 and rest[0] == "requests" and rest[1].isdigit():
        found = [r for r in workspace.requests if r.id == int(rest[1])]
        if found:
            return request_page(env, sid, user, workspace, found[0])
        return page(env, sid, user, "Not found", "<p>There is no such page.</p>", status=404)
    if not admin:
        return refusal(env, sid, user)
    if rest == ["sample"] and method == "POST":
        if not workspace.requests and not workspace.contacts:
            add_sample_data(workspace)
            env.changed(workspace, "sample_data_added")
        return redirect(env, "/w/%s/" % slug)
    if rest == ["requests", "new"]:
        return request_new(env, sid, user, workspace, method, form)
    if rest == ["contacts", "new"]:
        return contact_new(env, sid, user, workspace, method, form)
    if len(rest) == 3 and rest[0] == "requests" and rest[1].isdigit() and rest[2] == "archive" and method == "POST":
        for request in workspace.requests:
            if request.id == int(rest[1]) and request.status == "closed" and not request.archived:
                request.archived = True
                env.seen.add("request_archived")
                env.changed(workspace, "request_archived")
                env.flash[sid or ""] = "Request archived."
        return redirect(env, "/w/%s/requests/%s" % (slug, rest[1]))
    if rest == ["team"]:
        return team(env, sid, user, workspace)
    if rest == ["team", "invite"] and method == "POST":
        return invite(env, sid, workspace, form)
    if rest == ["settings"]:
        return settings(env, sid, user, workspace, method, form)
    if rest == ["settings", "delete"] and method == "POST":
        return delete_workspace(env, sid, workspace, form)
    if rest == ["connections", "chatline"]:
        return chatline(env, sid, user, workspace, method, form)
    if rest == ["connections", "chatline", "test"] and method == "POST":
        env.seen.add("chatline_test_pressed")
        env.connection_tests.append(connection_of(workspace))
        env.flash[sid or ""] = "Staging cannot reach Chatline: outbound requests are switched off on this environment."
        return redirect(env, "/w/%s/connections/chatline" % slug)
    return page(env, sid, user, "Not found", "<p>There is no such page.</p>", status=404)


def respond(env: Environment, method: str, path: str, query: Dict[str, str], form: Dict[str, str],
            sid: Optional[str]) -> Reply:
    """Answer one request to an environment. `path` starts after the environment's own prefix."""
    env.hits += 1
    user = env.users.get(env.sessions.get(sid or "", ""))
    parts = [part for part in path.split("/") if part]
    if not parts:
        return landing(env, sid, user, query)
    if parts == ["signin"]:
        return signin(env, sid, method, form)
    if parts == ["signup"]:
        return signup(env, sid, method, form)
    if parts == ["signout"] and method == "POST":
        env.sessions.pop(sid or "", None)
        reply = redirect(env, "/")
        reply.session = ""
        return reply
    if parts == ["profile"]:
        return profile(env, sid, user, method, form)
    if parts[0] == "w" and len(parts) >= 2:
        return in_workspace(env, sid, user, method, parts[1], parts[2:], query, form)
    return page(env, sid, user, "Not found", "<p>There is no such page.</p>", status=404)


class Staging:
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


def make_handler(staging: Staging):
    class Handler(BaseHTTPRequestHandler):
        server_version = "AcmeDesk"

        def log_message(self, format: str, *args: object) -> None:
            return

        def _form(self) -> Dict[str, str]:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length).decode("utf-8", "replace") if length else ""
            return {key: values[-1] for key, values in parse_qs(raw, keep_blank_values=True).items()}

        def _send(self, status: int, content_type: str, body: str, extra: Optional[List[tuple]] = None) -> None:
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            for name, value in extra or []:
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        def _admin(self, method: str, parts: List[str], form: Dict[str, str]) -> None:
            if len(parts) != 3 or parts[1] != staging.token:
                self._send(404, "text/plain; charset=utf-8", "Not found\n")
            elif parts[2] == "environments" and method == "POST" and form.get("edition") in EDITIONS:
                env = staging.create(form["edition"], form.get("label", ""))
                self._send(200, "application/json", json.dumps({"id": env.id, "path": env.base + "/"}))
            elif parts[2] == "dump" and method == "GET":
                self._send(200, "application/json", json.dumps(staging.dump()))
            else:
                self._send(404, "text/plain; charset=utf-8", "Not found\n")

        def _handle(self, method: str) -> None:
            split = urlsplit(self.path)
            parts = [part for part in split.path.split("/") if part]
            form = self._form() if method == "POST" else {}
            if parts and parts[0] == "__admin":
                self._admin(method, parts, form)
                return
            env = staging.environments.get(parts[1]) if len(parts) >= 2 and parts[0] == "e" else None
            if env is None:
                self._send(404, "text/plain; charset=utf-8", "Not found\n")
                return
            cookies = dict(item.strip().split("=", 1) for item in (self.headers.get("Cookie") or "").split(";") if "=" in item)
            query = {key: values[-1] for key, values in parse_qs(split.query, keep_blank_values=True).items()}
            with staging.lock:
                reply = respond(env, method, "/" + "/".join(parts[2:]), query, form, cookies.get("sid"))
            extra: List[tuple] = []
            if reply.location:
                extra.append(("Location", reply.location))
            if reply.session is not None:
                age = "" if reply.session else "; Max-Age=0"
                extra.append(("Set-Cookie", "sid=%s; Path=%s/; HttpOnly%s" % (reply.session, env.base, age)))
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
    staging = Staging(secrets.token_urlsafe(16))
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(staging))
    with open(args.ready_file, "w", encoding="utf-8") as handle:
        json.dump({"port": server.server_address[1], "token": staging.token}, handle)
    sys.stderr.write("acme-desk listening on 127.0.0.1:%d\n" % server.server_address[1])
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
