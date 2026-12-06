"""RA Duty Scheduler: Shiny for Python app.

Everyone signs in. What a person sees depends on their account:
- GRD: build schedule (pick staff and month, track submissions, run the OR-Tools optimizer, review the calendar,
  fairness table and rule checks, ask Groq for a summary, publish) and team setup (roster, invite link, reset links).
- RA: mark their own availability for a month and see the published calendar.
- Invite links (?join=...) and reset links (?reset=...) open a join or set-password form instead of sign-in.

Data lives in Supabase Postgres and sign-in in Supabase Auth when configured (see db/README.md). With neither, the
app runs in local demo mode: data in memory, and two buttons sign in as a demo GRD or demo RA. All RA names in the
demo are made up. Every permission check happens on the server, not in the page.

Run locally from this folder:  shiny run app.py --reload
"""
from __future__ import annotations

import secrets
from urllib.parse import parse_qs

import pandas as pd
from shiny import App, reactive, render, req, ui

from accounts import AccountService, AuthError, FakeAuth, make_auth
from scheduler.catalog import missing_setup
from scheduler.explain import build_facts, write_note
from scheduler.ledger import check_rules
from scheduler.model import AVAILABLE, PREFERRED, UNAVAILABLE, category
from stores import CAMPUS, DEMO_STAFF_SIZE, EXTRA_WEEKEND, MONTHS, make_store, month_label
from ui_helpers import CSS, DAY_NAMES, availability_html, calendar_html

STORE = make_store()
AUTH = make_auth()                      # Supabase Auth, or None in local demo mode
LOCAL_MODE = AUTH is None
ACCOUNTS = AccountService(STORE, AUTH or FakeAuth())

AREA_ORDER = [a["name"] for a in CAMPUS["areas"]]
# Only staffs with both coverage counts can be scheduled; the rest are listed as not ready on the GRD tab.
READY_TEAMS = [t for t in STORE.teams() if not missing_setup(t)]
MONTH_CHOICES = {ym: month_label(ym) for ym in MONTHS}
MARK_CHOICES = {PREFERRED: "Preferred", AVAILABLE: "Available", UNAVAILABLE: "Unavailable"}
DEMO_TEAM = "east-good-counsel"
REFRESH_SECONDS = 10    # GRD views re-read rosters, links and submissions, to show what RAs did in their own sessions

LOCAL_USERS: dict[str, str] = {}
if LOCAL_MODE:                          # demo accounts that exist only in this process, for local testing
    STORE.roster(STORE.team(DEMO_TEAM))
    _gid = ACCOUNTS.auth.create_user("grd@local.test", secrets.token_urlsafe(16))
    STORE.create_grd_account(_gid, "grd@local.test", [t["id"] for t in STORE.teams()])
    _rid = ACCOUNTS.auth.create_user("ana@local.test", secrets.token_urlsafe(16))
    STORE.create_ra_account(_rid, "ana@local.test", DEMO_TEAM, "Ana")
    LOCAL_USERS = {"grd": _gid, "ra": _rid}

FONTS = ("https://fonts.googleapis.com/css2?family=Montserrat:wght@400;500;600;700"
         "&family=Sorts+Mill+Goudy&display=swap")
APP_CSS = """
.app-bar { display:flex; justify-content:space-between; align-items:center; margin:0 -12px 14px; padding:8px 18px; }
.app-bar .who { color:rgba(255,255,255,.85); font-size:.85rem; margin-left:auto; }
.app-bar .who a { color:#fff; margin-left:12px; }
.auth-card { max-width:460px; margin:28px auto; }
.link-box { display:flex; gap:6px; }
.roster td, .roster th { font-size:.85rem; padding:4px 8px; }
"""
APP_JS = """
Shiny.addCustomMessageHandler('clean_url', function(m) { history.replaceState(null, '', location.pathname); });
function copyField(id) {
  var el = document.getElementById(id); el.select();
  if (navigator.clipboard) { navigator.clipboard.writeText(el.value); }
}
"""

app_ui = ui.page_fluid(
    ui.head_content(ui.tags.link(rel="stylesheet", href=FONTS), ui.tags.style(CSS + APP_CSS),
                    ui.tags.title("RA Duty Scheduler")),
    ui.tags.nav(ui.span("RA Duty Scheduler", class_="navbar-brand"), ui.output_ui("whoami"),
                class_="navbar app-bar"),
    ui.output_ui("page"),
    ui.div("MGT 4170 student project. Not an official Villanova University application.", class_="app-footer"),
    ui.tags.script(APP_JS),
)


# ---------------- page layouts ----------------
def signin_ui(note=None):
    parts = [
        ui.h4("Sign in"),
        *([note] if note else []),
        ui.input_text("si_email", "Email", autocomplete="username", width="100%"),
        ui.input_password("si_pw", "Password", width="100%"),
        ui.input_action_button("si_btn", "Sign in", class_="btn-primary w-100"),
        ui.output_ui("auth_msg"),
        ui.p(ui.tags.small("New here? Open the invite link your GRD shared. Forgot your password? Ask your GRD for a "
                           "reset link."), class_="text-muted mt-3 mb-0"),
    ]
    if LOCAL_MODE:
        parts += [ui.hr(), ui.p(ui.tags.small("Local demo mode: no database, data is lost on restart."),
                                class_="text-muted mb-2"),
                  ui.div(ui.input_action_button("local_grd", "Demo GRD", class_="btn-outline-secondary"),
                         ui.input_action_button("local_ra", "Demo RA (Ana)", class_="btn-outline-secondary"),
                         class_="d-flex gap-2")]
    return ui.card(ui.card_body(*parts), class_="auth-card")


def join_staff_ui(link):
    return ui.card(ui.card_body(
        ui.h4(f"Join {link['team']['name']}"),
        ui.p("Pick your own name, then choose the email and password you'll sign in with. Your GRD can see who "
             "claimed each name.", class_="text-muted small"),
        ui.input_select("j_name", "Your name", ["", *link["open_names"]], width="100%"),
        ui.input_text("j_email", "Email", autocomplete="username", width="100%"),
        ui.input_password("j_pw", "Password (at least 8 characters)", width="100%"),
        ui.input_password("j_pw2", "Password again", width="100%"),
        ui.input_action_button("j_btn", "Join", class_="btn-primary w-100"),
        ui.output_ui("auth_msg"),
    ), class_="auth-card")


def join_grd_ui(link):
    names = ", ".join(STORE.team(t)["name"] for t in link["team_ids"])
    return ui.card(ui.card_body(
        ui.h4("Create your GRD account"),
        ui.p(f"You'll run: {names}. This link works once.", class_="text-muted small"),
        ui.input_text("g_email", "Email", autocomplete="username", width="100%"),
        ui.input_password("g_pw", "Password (at least 8 characters)", width="100%"),
        ui.input_password("g_pw2", "Password again", width="100%"),
        ui.input_action_button("g_btn", "Create account", class_="btn-primary w-100"),
        ui.output_ui("auth_msg"),
    ), class_="auth-card")


def reset_ui():
    return ui.card(ui.card_body(
        ui.h4("Set a new password"),
        ui.input_password("r_pw", "New password (at least 8 characters)", width="100%"),
        ui.input_password("r_pw2", "New password again", width="100%"),
        ui.input_action_button("r_btn", "Save password", class_="btn-primary w-100"),
        ui.output_ui("auth_msg"),
    ), class_="auth-card")


def grd_ui(w):
    teams = [t for t in READY_TEAMS if t["id"] in w.team_ids]
    areas = [a for a in AREA_ORDER if any(t["area"] == a for t in teams)]
    build = ui.layout_sidebar(
        ui.sidebar(
            ui.input_select("area", "Area", areas,
                            selected="East Campus" if "East Campus" in areas else (areas[0] if areas else None)),
            ui.input_select("staff", "Staff", {}),
            ui.input_select("month", "Month", MONTH_CHOICES, selected="2026-11"),
            ui.output_ui("staff_card"),
            ui.h6("Availability submissions", class_="mt-2"),
            ui.output_ui("submissions"),
            width=320,
        ),
        ui.div(
            ui.input_action_button("run", "Run optimization", class_="btn-primary"),
            ui.input_action_button("explain", "Write AI summary (Groq)", class_="btn-outline-secondary"),
            ui.input_action_button("publish", "Publish", class_="btn-success"),
            class_="d-flex gap-2 mb-2",
        ),
        ui.output_ui("status"),
        ui.navset_card_underline(
            ui.nav_panel("Schedule", ui.output_ui("calendar"), ui.output_ui("fairness_head"),
                         ui.output_data_frame("fairness"), ui.output_ui("checks")),
            ui.nav_panel("AI summary", ui.output_ui("note")),
            ui.nav_panel("Availability (all RAs)", ui.output_ui("availability")),
        ),
    )
    setup_choices = {t["id"]: t["name"] for t in STORE.teams() if t["id"] in w.team_ids}
    setup = ui.div(
        ui.input_select("setup_staff", "Staff", setup_choices, width="360px"),
        ui.layout_columns(
            ui.card(ui.card_header("Invite link for your RAs"), ui.output_ui("invite_box")),
            ui.card(
                ui.card_header("Roster"),
                ui.output_ui("roster_box"),
                ui.div(ui.input_text("new_ra", "", placeholder="Add an RA's name"),
                       ui.input_action_button("add_ra_btn", "Add", class_="btn-outline-primary"),
                       class_="d-flex gap-2 align-items-start mt-2"),
                ui.hr(),
                ui.input_select("pick_ra", "Manage an RA", {}, width="100%"),
                ui.div(ui.input_action_button("reset_btn", "Make password reset link", class_="btn-outline-secondary"),
                       ui.input_action_button("unclaim_btn", "Remove sign-in", class_="btn-outline-danger"),
                       ui.input_action_button("remove_btn", "Remove from roster", class_="btn-outline-danger"),
                       class_="d-flex flex-wrap gap-2"),
                ui.output_ui("reset_box"),
            ),
            col_widths=(5, 7),
        ),
    )
    return ui.navset_underline(ui.nav_panel("Build schedule", build), ui.nav_panel("Team setup", setup), id="grd_nav")


def ra_ui(w):
    t = STORE.team(w.ra_team)
    return ui.layout_sidebar(
        ui.sidebar(
            ui.p(ui.strong(w.ra_name), ui.br(), ui.tags.small(t["name"])),
            ui.input_select("ra_month", "Month", MONTH_CHOICES, selected="2026-12"),
            ui.input_action_button("ra_all_available", "Mark every night Available", class_="btn-outline-secondary"),
            ui.input_action_button("ra_submit", "Submit availability", class_="btn-primary mt-2"),
            width=300,
        ),
        ui.card(ui.card_header("Mark each night"), ui.output_ui("ra_form")),
        ui.card(ui.card_header("Published calendar"), ui.output_ui("ra_published")),
    )


def link_field(field_id, url, note):
    return ui.div(
        ui.div(ui.tags.input(type="text", id=field_id, value=url, readonly=True, class_="form-control form-control-sm"),
               ui.tags.button("Copy", type="button", class_="btn btn-sm btn-outline-primary",
                              onclick=f"copyField('{field_id}')"),
               class_="link-box"),
        ui.p(ui.tags.small(note), class_="text-muted mt-1 mb-0"),
        class_="mt-2",
    )


def server(input, output, session):
    who = reactive.value(None)        # the signed-in Identity, or None
    auth_error = reactive.value(None)  # message shown on the sign-in, join and reset forms
    changed = reactive.value(0)       # bumped whenever data changes
    draft = reactive.value(None)      # latest optimizer run for the selected staff and month
    ai_note = reactive.value(None)    # latest AI summary
    new_invite = reactive.value(None)  # {"team": id, "url": ...}, shown once after making it
    new_reset = reactive.value(None)   # {"team": id, "name": ..., "url": ...}
    pending = reactive.value(None)     # ("unclaim" or "remove", team_id, name) waiting for confirmation
    link_done = reactive.value(False)  # True once someone signed in this visit: the address-bar link is spent

    def bump():
        changed.set(changed.get() + 1)

    def fail(msg):
        ui.notification_show(msg, type="error", duration=8)

    async def signed_in(ident):
        auth_error.set(None)
        draft.set(None)
        ai_note.set(None)
        who.set(ident)
        link_done.set(True)
        await session.send_custom_message("clean_url", {})    # take the token out of the address bar

    def fresh():
        """Re-check the signed-in account before an action that changes data (it may have been removed)."""
        w = who()
        if w is None:
            return None
        f = ACCOUNTS.identity(w.user_id)
        if f is None:
            who.set(None)
            fail("Your account can no longer sign in. Ask your GRD.")
        elif f != w:
            who.set(f)
        return f

    def app_url(**params):
        cd = session.clientdata
        port = cd.url_port()
        host = cd.url_hostname() + (f":{port}" if port and port not in ("80", "443") else "")
        query = "&".join(f"{k}={v}" for k, v in params.items())
        return f"{cd.url_protocol()}//{host}{cd.url_pathname()}?{query}"

    @reactive.calc
    def link():
        """The invite or reset link in the address bar, if any: (kind, token, details or None)."""
        if link_done():
            return None
        q = parse_qs((session.clientdata.url_search() or "").lstrip("?"))
        for kind in ("join", "reset"):
            if q.get(kind):
                token = q[kind][0]
                return kind, token, ACCOUNTS.read_link(token)
        return None

    # ---------------- header and page ----------------
    @render.ui
    def whoami():
        w = who()
        if w is None:
            return None
        role = {"admin": "Admin", "grd": "GRD", "ra": f"RA · {w.ra_name}"}[w.role]
        return ui.span(f"{w.email} · {role}", ui.input_action_link("sign_out", "Sign out"), class_="who")

    @render.ui
    def page():
        w = who()
        if w is not None:
            return grd_ui(w) if w.is_grd else ra_ui(w)
        lk = link()
        if lk is None:
            return signin_ui()
        kind, _, details = lk
        if details is None:
            return signin_ui(ui.div("This link has expired, was turned off, or was already used. Ask your GRD for a "
                                    "new one, or sign in below.", class_="alert alert-warning py-2"))
        if kind == "reset" and details["kind"] == "reset":
            return reset_ui()
        if kind == "join" and details["kind"] == "staff":
            return join_staff_ui(details)
        if kind == "join" and details["kind"] == "grd":
            return join_grd_ui(details)
        return signin_ui()

    @render.ui
    def auth_msg():
        m = auth_error()
        return ui.div(m, class_="alert alert-danger py-2 mt-3 mb-0") if m else None

    async def attempt(fn):
        try:
            ident = fn()
        except AuthError as e:
            auth_error.set(str(e))
            return
        except Exception:
            auth_error.set("Something went wrong on our side. Try again in a minute.")
            return
        await signed_in(ident)

    @reactive.effect
    @reactive.event(input.si_btn)
    async def _sign_in():
        await attempt(lambda: ACCOUNTS.sign_in(input.si_email(), input.si_pw()))

    @reactive.effect
    @reactive.event(input.j_btn)
    async def _join_staff():
        lk = link()
        req(lk)
        if not input.j_name():
            auth_error.set("Pick your name.")
            return
        await attempt(lambda: ACCOUNTS.join_staff(lk[1], input.j_name(), input.j_email(), input.j_pw(),
                                                  input.j_pw2()))

    @reactive.effect
    @reactive.event(input.g_btn)
    async def _join_grd():
        lk = link()
        req(lk)
        await attempt(lambda: ACCOUNTS.join_grd(lk[1], input.g_email(), input.g_pw(), input.g_pw2()))

    @reactive.effect
    @reactive.event(input.r_btn)
    async def _reset():
        lk = link()
        req(lk)
        await attempt(lambda: ACCOUNTS.reset_password(lk[1], input.r_pw(), input.r_pw2()))

    if LOCAL_MODE:
        @reactive.effect
        @reactive.event(input.local_grd)
        async def _local_grd():
            await signed_in(ACCOUNTS.identity(LOCAL_USERS["grd"]))

        @reactive.effect
        @reactive.event(input.local_ra)
        async def _local_ra():
            await signed_in(ACCOUNTS.identity(LOCAL_USERS["ra"]))

    @reactive.effect
    @reactive.event(input.sign_out)
    async def _sign_out():
        who.set(None)
        draft.set(None)
        ai_note.set(None)
        new_invite.set(None)
        new_reset.set(None)
        await session.send_custom_message("clean_url", {})

    # ---------------- GRD: build schedule ----------------
    def grd():
        w = who()
        req(w is not None and w.is_grd)
        return w

    @reactive.effect
    @reactive.event(input.area)
    def _staff_choices():
        w = grd()
        teams = {t["id"]: t["name"] for t in READY_TEAMS if t["area"] == input.area() and t["id"] in w.team_ids}
        ui.update_select("staff", choices=teams, selected=next(iter(teams), None))

    @reactive.calc
    def team():
        w = grd()
        req(input.staff() in w.team_ids)       # the server decides, whatever the page sends
        return STORE.team(input.staff())

    @reactive.calc
    def key():
        return team()["id"], input.month()

    @reactive.calc
    def shown():
        changed()
        d = draft()
        if d and d["key"] == key():
            return {**d, "status": "draft"}
        pub = STORE.published(team(), input.month())
        return {**pub, "status": "published"} if pub else None

    @render.ui
    def staff_card():
        w = grd()
        not_ready = [ui.tags.small(f"Not ready: {t['name']} (missing {' and '.join(missing_setup(t))})",
                                   class_="d-block text-muted mt-1")
                     for t in STORE.teams() if t["area"] == input.area() and missing_setup(t) and t["id"] in w.team_ids]
        if not input.staff():
            return ui.div(ui.p("No staff to show for this area.", class_="text-muted"), *not_ready)
        t = team()
        size = (f"{t['staff_size']} RAs" if t["staff_size"]
                else f"Staff size not entered yet (demo uses {DEMO_STAFF_SIZE} made-up RAs)")
        return ui.div(
            ui.tags.small(
                ui.strong(t["name"]), ui.br(),
                f"Buildings: {', '.join(t['buildings'])}", ui.br(),
                f"{size}, {t['weekday_coverage']} on duty weekday nights, "
                f"{t['weekend_coverage']} on weekend nights",
                *([ui.br(), ui.em(t["note"])] if t.get("note") else []),
            ),
            *not_ready,
            class_="p-2 bg-light rounded",
        )

    @render.ui
    def submissions():
        changed()
        reactive.invalidate_later(REFRESH_SECONDS)
        t, ym = team(), input.month()
        done = STORE.submissions(t, ym)
        items = [ui.tags.li(f"{r}: " + (f"submitted {done[r]}" if done.get(r) not in (None, "demo data")
                                        else "submitted (demo data)" if r in done else "not yet"))
                 for r in STORE.roster(t)]
        return ui.tags.ul(*items, class_="small ps-3 mb-0")

    def grd_may_act():
        f = fresh()
        return f is not None and f.is_grd and input.staff() in f.team_ids

    @reactive.effect
    @reactive.event(input.run)
    def _run():
        if not grd_may_act():
            return
        t, ym = team(), input.month()
        missing = STORE.missing_submissions(t, ym)
        if missing:
            ui.notification_show(f"Still waiting on: {', '.join(missing)}", type="warning")
            return
        draft.set(STORE.run(t, ym))
        ai_note.set(None)

    @reactive.effect
    @reactive.event(input.publish)
    def _publish():
        if not grd_may_act():
            return
        d = draft()
        if not d or d["key"] != key():
            ui.notification_show("Run the optimizer for this staff and month first.", type="warning")
            return
        try:
            STORE.publish(d)
        except Exception as e:      # database unreachable or a save failed: nothing was published
            fail(f"Publishing failed, nothing was saved: {e}")
            return
        draft.set(None)
        bump()
        ui.notification_show(f"Published {month_label(input.month())}. Next month will carry these balances forward.",
                             type="message")

    @reactive.effect
    @reactive.event(input.explain)
    def _explain():
        s = shown()
        if not s:
            ui.notification_show("Run the optimizer first.", type="warning")
            return
        facts = build_facts(s["inp"], s["result"], s["ledger"], team=team()["name"], month=month_label(input.month()))
        try:
            out = write_note(facts)
            ai_note.set({"key": key(), **out})
        except Exception as e:      # missing key, network, rate limit
            ai_note.set({"key": key(), "error": str(e)})

    @render.ui
    def status():
        s = shown()
        if not s:
            return ui.p(ui.span("No schedule yet", class_="status-pill none"), " Press Run optimization.")
        pill = ui.span("Draft, not published" if s["status"] == "draft" else f"Published {s.get('published_at', '')}",
                       class_=f"status-pill {s['status']}")
        carried = s.get("carried_from")
        carry = (f"Carry-forward from {month_label(carried)}" if carried
                 else "No carry-forward (previous month not published)")
        unc = sum(s["result"]["uncovered"].values())
        cover = "every night covered" if not unc else f"{unc} RA-nights uncovered"
        return ui.p(pill, f" {month_label(input.month())} · {cover} · {carry}")

    @render.ui
    def calendar():
        s = shown()
        if not s:
            return ui.p("The draft calendar appears here.", class_="text-muted")
        return ui.HTML(calendar_html(s["inp"], s["result"]["assignments"], s["result"]["uncovered"]))

    @render.ui
    def fairness_head():
        return ui.h6("Fairness by RA", class_="mt-3") if shown() else None

    @render.data_frame
    def fairness():
        s = shown()
        req(s)
        rows = []
        for r in s["inp"].ras:
            row = s["ledger"][r]
            rows.append({
                "RA": r,
                "Weekday": row["count"]["weekday"],
                "Weekend": row["count"]["weekend"],
                "Weekday balance": f"{row['balance']['weekday']:+.2f}",
                "Weekend balance": f"{row['balance']['weekend']:+.2f}",
                "Preferred granted": f"{row['preferred']} of {row['assigned']}",
                "Flags": "; ".join(row["flags"]),
            })
        return render.DataGrid(pd.DataFrame(rows), width="100%")

    @render.ui
    def checks():
        s = shown()
        req(s)
        share = {c: s["inp"].share(c) for c in ("weekday", "weekend")}
        problems = check_rules(s["inp"], s["result"]["assignments"])
        parts = [ui.p(ui.tags.small(
            f"Even share this month: {share['weekday']:.2f} weekday and {share['weekend']:.2f} weekend nights per RA. "
            "Balance = nights worked minus fair share, summed across months."), class_="text-muted mt-2")]
        parts.append(ui.p("Rule check: all rules pass." if not problems
                          else "Rule check problems: " + "; ".join(problems)))
        for issue in s["result"]["diagnosis"]:
            blocked = "; ".join(f"{r}: {', '.join(w)}" for r, w in issue.get("blocked_by", {}).items())
            parts.append(ui.div(
                ui.strong(f"{issue['date']:%a %b %d}: {issue['type']}"), f" - {issue['reason']}.",
                ui.br() if blocked else None, ui.tags.small(blocked) if blocked else None,
                class_="alert alert-danger py-2",
            ))
        return ui.div(*parts)

    @render.ui
    def note():
        n = ai_note()
        if not n or n["key"] != key():
            return ui.p("Press 'Write AI summary' after running the optimizer. The LLM explains the draft; "
                        "it never assigns nights. Code checks every name and number before the note is shown.",
                        class_="text-muted")
        if n.get("error"):
            return ui.div(f"Groq call failed: {n['error']}", class_="alert alert-warning")
        if n["note"]:
            return ui.div(ui.markdown(n["note"]),
                          ui.p(ui.tags.small(f"Model: {n['model']}. Check against the solver's facts: passed"
                                             f"{' after a retry' if len(n['attempts']) > 1 else ''}."),
                               class_="text-muted"))
        return ui.div("The summary failed the fact check, so it isn't shown: " + "; ".join(n["problems"]),
                      class_="alert alert-warning")

    @render.ui
    def availability():
        changed()
        inp, _ = STORE.month_input(team(), input.month())
        return ui.HTML(availability_html(inp))

    # ---------------- GRD: team setup ----------------
    @reactive.calc
    def setup_team():
        w = grd()
        req(input.setup_staff() in w.team_ids)
        return input.setup_staff()

    @reactive.calc
    def roster_rows():
        changed()
        reactive.invalidate_later(REFRESH_SECONDS)
        return ACCOUNTS.roster_detail(grd(), setup_team())

    last_pick_names = {"names": None}

    @reactive.effect
    def _pick_choices():
        names = [r["name"] for r in roster_rows() if r["active"]]
        if names == last_pick_names["names"]:
            return                                    # unchanged: keep the GRD's current choice
        last_pick_names["names"] = names
        with reactive.isolate():
            current = input.pick_ra()
        ui.update_select("pick_ra", choices=names, selected=current if current in names else (names[0] if names else None))

    @render.ui
    def roster_box():
        rows = [r for r in roster_rows() if r["active"]]
        if not rows:
            return ui.p("No RAs yet. Add their names below.", class_="text-muted")
        body = [ui.tags.tr(ui.tags.td(r["name"]),
                           ui.tags.td(r["email"] if r["user_id"] else ui.span("not joined yet", class_="text-muted")))
                for r in rows]
        return ui.div(ui.tags.table(ui.tags.thead(ui.tags.tr(ui.tags.th("Name"), ui.tags.th("Signed up as"))),
                                    ui.tags.tbody(*body), class_="table table-sm roster mb-1"),
                      ui.p(ui.tags.small(f"{sum(1 for r in rows if r['user_id'])} of {len(rows)} joined."),
                           class_="text-muted mb-0"))

    @render.ui
    def invite_box():
        changed()
        reactive.invalidate_later(REFRESH_SECONDS)
        tid = setup_team()
        inv = ACCOUNTS.staff_invite(grd(), tid)
        shown_link = new_invite()
        parts = [ui.p("Share this link with your RAs, for example in the staff group chat. Each RA opens it, picks "
                      "their name and sets a password. The app never sends email.", class_="small")]
        if inv:
            parts.append(ui.p(ui.span("Active", class_="status-pill published"),
                              f" until {inv['expires_at']:%b %d}. ", class_="small mb-2"))
        else:
            parts.append(ui.p(ui.span("No active link", class_="status-pill none"), class_="small mb-2"))
        if shown_link and shown_link["team"] == tid:
            parts.append(link_field("invite_url", shown_link["url"],
                                    "Copy it now: for security it is shown only once. Making a new link turns this one "
                                    "off."))
        elif inv:
            parts.append(ui.p(ui.tags.small("The link was shown when it was made. Lost it? Make a new one; the old "
                                            "one stops working."), class_="text-muted"))
        parts.append(ui.div(
            ui.input_action_button("invite_btn", "Make a new link" if inv else "Make invite link",
                                   class_="btn-primary btn-sm"),
            *([ui.input_action_button("invite_off_btn", "Turn off", class_="btn-outline-danger btn-sm")] if inv else []),
            class_="d-flex gap-2 mt-2"))
        return ui.div(*parts)

    def setup_action(fn, done_msg=None):
        f = fresh()
        if f is None or not f.is_grd:
            return False
        try:
            fn(f)
        except (AuthError, PermissionError) as e:
            fail(str(e))
            return False
        except Exception:
            fail("That didn't work, nothing was changed. Try again in a minute.")
            return False
        bump()
        if done_msg:
            ui.notification_show(done_msg, type="message")
        return True

    @reactive.effect
    @reactive.event(input.invite_btn)
    def _make_invite():
        tid = setup_team()
        out = {}
        if setup_action(lambda f: out.update(token=ACCOUNTS.create_staff_invite(f, tid))):
            new_invite.set({"team": tid, "url": app_url(join=out["token"])})

    @reactive.effect
    @reactive.event(input.invite_off_btn)
    def _invite_off():
        tid = setup_team()
        if setup_action(lambda f: ACCOUNTS.turn_off_staff_invite(f, tid), "Invite link turned off."):
            new_invite.set(None)

    @reactive.effect
    @reactive.event(input.add_ra_btn)
    def _add_ra():
        tid = setup_team()
        name = input.new_ra()
        if setup_action(lambda f: ACCOUNTS.add_ra(f, tid, name), f"Added {name.strip()}."):
            ui.update_text("new_ra", value="")

    @reactive.effect
    @reactive.event(input.reset_btn)
    def _make_reset():
        tid, name = setup_team(), input.pick_ra()
        req(name)
        out = {}
        if setup_action(lambda f: out.update(token=ACCOUNTS.create_reset_link(f, tid, name))):
            new_reset.set({"team": tid, "name": name, "url": app_url(reset=out["token"])})

    @render.ui
    def reset_box():
        r = new_reset()
        if not r or r["team"] != setup_team():
            return None
        return ui.div(ui.p(ui.strong(f"Password reset link for {r['name']}"), class_="small mt-3 mb-0"),
                      link_field("reset_url", r["url"], "Send it to them yourself. It works once, for 24 hours, and "
                                                        "is shown only now."))

    def confirm(kind, text, button):
        tid, name = setup_team(), input.pick_ra()
        req(name)
        pending.set((kind, tid, name))
        ui.modal_show(ui.modal(text.format(name=name), title="Are you sure?", easy_close=True, footer=ui.div(
            ui.modal_button("Cancel"),
            ui.input_action_button("confirm_btn", button.format(name=name), class_="btn-danger"),
            class_="d-flex gap-2")))

    @reactive.effect
    @reactive.event(input.unclaim_btn)
    def _ask_unclaim():
        confirm("unclaim", "{name}'s account will be deleted and they won't be able to sign in. The name becomes "
                           "free again, so they (or whoever it really is) can rejoin through the invite link.",
                "Remove {name}'s sign-in")

    @reactive.effect
    @reactive.event(input.remove_btn)
    def _ask_remove():
        confirm("remove", "{name} will be taken off the roster and their account, if any, deleted. Their past "
                          "schedules stay. You can add the name again later.",
                "Remove {name}")

    @reactive.effect
    @reactive.event(input.confirm_btn)
    def _confirmed():
        p = pending()
        ui.modal_remove()
        pending.set(None)
        if not p:
            return
        kind, tid, name = p
        if kind == "unclaim":
            setup_action(lambda f: ACCOUNTS.remove_claim(f, tid, name), f"{name}'s sign-in removed.")
        else:
            setup_action(lambda f: ACCOUNTS.remove_ra(f, tid, name), f"{name} removed from the roster.")
        new_reset.set(None)

    # ---------------- RA ----------------
    @reactive.calc
    def ra_frame():
        w = who()
        req(w is not None and w.role == "ra")
        t = STORE.team(w.ra_team)
        dates, cov = STORE.month_frame(t, input.ra_month())
        return t, dates, cov, w.ra_name

    def field_id(d):
        return f"av_{d:%Y%m%d}"

    @render.ui
    def ra_form():
        changed()
        t, dates, cov, me = ra_frame()
        marks = STORE.marks_for(t, input.ra_month())
        first = dates[0]
        lead = (first.weekday() + 1) % 7
        cells = [ui.tags.td(class_="out") for _ in range(lead)]
        rows = []
        for d in dates:
            if cov[d] == 0:
                cells.append(ui.tags.td(ui.div(str(d.day), class_="day"),
                                        ui.div("Break, scheduled separately", class_="brk-label"), class_="brk"))
            else:
                wk = category(d, EXTRA_WEEKEND) == "weekend"
                cells.append(ui.tags.td(
                    ui.div(str(d.day), class_="day"),
                    ui.input_select(field_id(d), "", MARK_CHOICES, selected=marks.get((me, d), AVAILABLE)),
                    class_="wkend" if wk else "",
                ))
            if len(cells) == 7:
                rows.append(ui.tags.tr(*cells))
                cells = []
        if cells:
            rows.append(ui.tags.tr(*cells, *[ui.tags.td(class_="out") for _ in range(7 - len(cells))]))
        head = ui.tags.tr(*[ui.tags.th(n) for n in DAY_NAMES])
        done = STORE.submissions(t, input.ra_month()).get(me)
        return ui.div(
            ui.p(ui.tags.small(f"{month_label(input.ra_month())}. Last submitted: {done or 'not yet'}."),
                 class_="text-muted"),
            ui.tags.table(ui.tags.thead(head), ui.tags.tbody(*rows), class_="cal raform"),
        )

    @reactive.effect
    @reactive.event(input.ra_all_available)
    def _all_available():
        _, dates, cov, _ = ra_frame()
        for d in dates:
            if cov[d] > 0:
                ui.update_select(field_id(d), selected=AVAILABLE)

    @reactive.effect
    @reactive.event(input.ra_submit)
    def _submit():
        f = fresh()
        if f is None or f.role != "ra":
            return
        t, dates, cov, _ = ra_frame()
        ra_marks = {d: input[field_id(d)]() for d in dates if cov[d] > 0}
        try:
            STORE.submit(t, input.ra_month(), f.ra_name, ra_marks)     # always the signed-in RA's own name
        except Exception as e:      # database unreachable or a save failed: nothing was saved
            fail(f"Submitting failed, nothing was saved: {e}")
            return
        bump()
        p = sum(v == PREFERRED for v in ra_marks.values())
        u = sum(v == UNAVAILABLE for v in ra_marks.values())
        ui.notification_show(f"Submitted: {p} Preferred, {u} Unavailable, the rest Available.", type="message")

    @render.ui
    def ra_published():
        changed()
        t, _, _, _ = ra_frame()
        pub = STORE.published(t, input.ra_month())
        if not pub:
            return ui.p("Not published yet. Your GRD publishes the calendar after running the optimizer.",
                        class_="text-muted")
        return ui.HTML(calendar_html(pub["inp"], pub["result"]["assignments"]))


app = App(app_ui, server)
