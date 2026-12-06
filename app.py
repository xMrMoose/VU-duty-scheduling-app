"""RA Duty Scheduler: Shiny for Python skeleton (proof of concept).

GRD tab: pick area, staff and month; track submissions; run the OR-Tools optimizer; review the calendar, fairness
table and rule checks; ask Groq for a summary; publish.
RA tab: mark availability for a month and see the published calendar.

Data lives in Supabase Postgres when DATABASE_URL is set (see db/README.md), otherwise in memory (lost on restart).
Sign-in, lock/re-run and edits after publishing come next. All RA names in the demo are made up.

Run locally from this folder:  shiny run app.py --reload
"""
from __future__ import annotations

import pandas as pd
from shiny import App, reactive, render, req, ui

from scheduler.catalog import missing_setup
from scheduler.explain import build_facts, write_note
from scheduler.ledger import check_rules
from scheduler.model import AVAILABLE, PREFERRED, UNAVAILABLE, category
from stores import CAMPUS, DEMO_STAFF_SIZE, EXTRA_WEEKEND, MONTHS, make_store, month_label
from ui_helpers import CSS, DAY_NAMES, availability_html, calendar_html

STORE = make_store()

AREAS = [a["name"] for a in CAMPUS["areas"]]
# Only staffs with both coverage counts can be scheduled; the rest are listed as not ready on the GRD tab.
READY_TEAMS = [t for t in STORE.teams() if not missing_setup(t)]
STAFF_CHOICES = {t["id"]: f"{t['name']} ({t['area']})" for t in READY_TEAMS}
MONTH_CHOICES = {ym: month_label(ym) for ym in MONTHS}
MARK_CHOICES = {PREFERRED: "Preferred", AVAILABLE: "Available", UNAVAILABLE: "Unavailable"}

grd_panel = ui.nav_panel(
    "GRD: build schedule",
    ui.layout_sidebar(
        ui.sidebar(
            ui.input_select("area", "Area", AREAS, selected="East Campus"),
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
            ui.nav_panel(
                "Schedule",
                ui.output_ui("calendar"),
                ui.output_ui("fairness_head"),
                ui.output_data_frame("fairness"),
                ui.output_ui("checks"),
            ),
            ui.nav_panel("AI summary", ui.output_ui("note")),
            ui.nav_panel("Availability (all RAs)", ui.output_ui("availability")),
        ),
    ),
)

ra_panel = ui.nav_panel(
    "RA: my availability",
    ui.layout_sidebar(
        ui.sidebar(
            ui.input_select("ra_staff", "Staff", STAFF_CHOICES, selected="east-good-counsel"),
            ui.input_select("ra_name", "Signed in as (sign-in comes later)", {}),
            ui.input_select("ra_month", "Month", MONTH_CHOICES, selected="2026-12"),
            ui.input_action_button("ra_all_available", "Mark every night Available", class_="btn-outline-secondary"),
            ui.input_action_button("ra_submit", "Submit availability", class_="btn-primary mt-2"),
            width=300,
        ),
        ui.card(ui.card_header("Mark each night"), ui.output_ui("ra_form")),
        ui.card(ui.card_header("Published calendar"), ui.output_ui("ra_published")),
    ),
)

FONTS = ("https://fonts.googleapis.com/css2?family=Montserrat:wght@400;500;600;700"
         "&family=Sorts+Mill+Goudy&display=swap")

app_ui = ui.page_navbar(
    grd_panel,
    ra_panel,
    title="RA Duty Scheduler",
    id="nav",
    header=ui.TagList(ui.head_content(ui.tags.link(rel="stylesheet", href=FONTS)), ui.tags.style(CSS)),
    footer=ui.div("MGT 4170 student project. Not an official Villanova University application.", class_="app-footer"),
)


def server(input, output, session):
    changed = reactive.value(0)      # bumped whenever the store changes
    draft = reactive.value(None)     # latest optimizer run for the selected staff and month
    ai_note = reactive.value(None)  # latest AI summary

    def bump():
        changed.set(changed.get() + 1)

    # ---------------- GRD ----------------
    @reactive.effect
    @reactive.event(input.area)
    def _staff_choices():
        teams = {t["id"]: t["name"] for t in READY_TEAMS if t["area"] == input.area()}
        ui.update_select("staff", choices=teams, selected=next(iter(teams), None))

    @reactive.calc
    def team():
        req(input.staff())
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
        not_ready = [ui.tags.small(f"Not ready: {t['name']} (missing {' and '.join(missing_setup(t))})",
                                   class_="d-block text-muted mt-1")
                     for t in STORE.teams() if t["area"] == input.area() and missing_setup(t)]
        if not input.staff():
            return ui.div(ui.p("This area's staff breakdown hasn't been loaded yet.", class_="text-muted"), *not_ready)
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
        t, ym = team(), input.month()
        done = STORE.submissions(t, ym)
        items = [ui.tags.li(f"{r}: " + (f"submitted {done[r]}" if done.get(r) not in (None, "demo data")
                                        else "submitted (demo data)" if r in done else "not yet"))
                 for r in STORE.roster(t)]
        return ui.tags.ul(*items, class_="small ps-3 mb-0")

    @reactive.effect
    @reactive.event(input.run)
    def _run():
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
        d = draft()
        if not d or d["key"] != key():
            ui.notification_show("Run the optimizer for this staff and month first.", type="warning")
            return
        try:
            STORE.publish(d)
        except Exception as e:      # database unreachable or a save failed: nothing was published
            ui.notification_show(f"Publishing failed, nothing was saved: {e}", type="error", duration=None)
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

    # ---------------- RA ----------------
    @reactive.effect
    @reactive.event(input.ra_staff)
    def _ra_names():
        names = STORE.roster(STORE.team(input.ra_staff()))
        ui.update_select("ra_name", choices=names, selected=names[0])

    @reactive.calc
    def ra_frame():
        req(input.ra_name())
        t = STORE.team(input.ra_staff())
        req(input.ra_name() in STORE.roster(t))
        dates, cov = STORE.month_frame(t, input.ra_month())
        return t, dates, cov

    def field_id(d):
        return f"av_{d:%Y%m%d}"

    @render.ui
    def ra_form():
        changed()
        t, dates, cov = ra_frame()
        marks = STORE.marks_for(t, input.ra_month())
        me = input.ra_name()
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
        _, dates, cov = ra_frame()
        for d in dates:
            if cov[d] > 0:
                ui.update_select(field_id(d), selected=AVAILABLE)

    @reactive.effect
    @reactive.event(input.ra_submit)
    def _submit():
        t, dates, cov = ra_frame()
        ra_marks = {d: input[field_id(d)]() for d in dates if cov[d] > 0}
        try:
            STORE.submit(t, input.ra_month(), input.ra_name(), ra_marks)
        except Exception as e:      # database unreachable or a save failed: nothing was saved
            ui.notification_show(f"Submitting failed, nothing was saved: {e}", type="error", duration=None)
            return
        bump()
        p = sum(v == PREFERRED for v in ra_marks.values())
        u = sum(v == UNAVAILABLE for v in ra_marks.values())
        ui.notification_show(f"Submitted: {p} Preferred, {u} Unavailable, the rest Available.", type="message")

    @render.ui
    def ra_published():
        changed()
        t, _, _ = ra_frame()
        pub = STORE.published(t, input.ra_month())
        if not pub:
            return ui.p("Not published yet. Your GRD publishes the calendar after running the optimizer.",
                        class_="text-muted")
        return ui.HTML(calendar_html(pub["inp"], pub["result"]["assignments"]))


app = App(app_ui, server)
