"""HTML pieces for the Shiny app: the duty calendar, the availability grid, and the page CSS."""
from __future__ import annotations

from datetime import timedelta
from html import escape

from scheduler.model import MonthInput, week_start

RA_COLORS = ["#2f6db3", "#d9822b", "#2e8b57", "#8e44ad", "#c0392b", "#8c564b", "#d63384", "#7f8c8d"]
DAY_NAMES = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")

CSS = """
/* Villanova-inspired look: Signature Blue (Pantone 281, #002664) with a metallic gold accent (Pantone 871, #847248).
   Fonts are free stand-ins for the brand's Gotham (Montserrat) and Goudy (Sorts Mill Goudy). No university logos. */
:root { --line:#d5dbe5; --muted:#5f6b7a; --wkend:#eaf1fb; --brk:#f1f1f1; --nova:#002664; --nova-dark:#001a45;
        --gold:#847248; --bs-primary:#002664; --bs-link-color:#002664; --bs-font-sans-serif:'Montserrat',Arial,sans-serif; }
body { font-family:'Montserrat',Arial,sans-serif; background:#f6f8fb; color:#1d2633; }
.navbar { background-color:var(--nova) !important; border-bottom:4px solid var(--gold); }
.navbar .navbar-brand { color:#fff !important; font-family:'Sorts Mill Goudy',Georgia,serif; font-size:1.45rem; letter-spacing:.2px; }
.navbar .nav-link { color:rgba(255,255,255,.78) !important; font-weight:500; }
.navbar .nav-link.active, .navbar .nav-link:hover { color:#fff !important; }
.navbar .nav-link.active { box-shadow: inset 0 -3px 0 #c9b98f; }
.card-header, h6 { font-family:'Sorts Mill Goudy',Georgia,serif; color:var(--nova); font-size:1.08rem; }
.card-header .nav-link { font-family:'Montserrat',Arial,sans-serif; font-size:.9rem; color:var(--muted); }
.btn-primary { background-color:var(--nova); border-color:var(--nova); }
.btn-primary:hover, .btn-primary:focus { background-color:var(--nova-dark); border-color:var(--nova-dark); }
.btn-outline-secondary { color:var(--nova); border-color:var(--nova); }
.btn-outline-secondary:hover { background-color:var(--nova); color:#fff; }
.btn-success { background-color:var(--gold); border-color:var(--gold); }
.btn-success:hover, .btn-success:focus { background-color:#6b5c39; border-color:#6b5c39; }
.nav-underline .nav-link.active, .nav-underline .nav-link:hover { color:var(--nova); border-bottom-color:var(--gold); }
.bslib-sidebar-layout > .sidebar { background:#fff; }
.app-footer { font-size:.75rem; color:var(--muted); text-align:center; padding:10px 0 16px; }
.cal { width:100%; border-collapse:collapse; table-layout:fixed; }
.cal th { background:var(--nova); color:#fff; font-weight:600; padding:6px; font-size:.82rem; border:1px solid var(--line); }
.cal td { border:1px solid var(--line); vertical-align:top; height:84px; padding:4px 6px; background:#fff; }
.cal td.wkend { background:var(--wkend); }
.cal td.brk { background:repeating-linear-gradient(45deg,#f4f4f4,#f4f4f4 6px,#ebebeb 6px,#ebebeb 12px); color:var(--muted); }
.cal td.out { background:#fafafa; }
.cal .day { display:flex; justify-content:space-between; font-size:.8rem; color:#444; font-weight:600; }
.cal .need { font-weight:400; color:var(--muted); font-size:.7rem; }
.chip { display:block; margin-top:3px; padding:1px 6px; border-left:4px solid; background:#f5f6f8; border-radius:3px;
        font-size:.82rem; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.chip.miss { border-left-color:#c0392b; background:#fdecea; color:#a93226; font-weight:600; }
.chip.locked { background:#fff; outline:1.5px solid var(--nova); outline-offset:-1.5px; font-weight:600; }
.chip.locked::after { content:" locked"; font-weight:400; font-size:.68rem; color:var(--muted); }
.chip.blocked { border-left-color:#bbb; background:transparent; color:#8a8a8a; text-decoration:line-through; }
.cal.edit .chip[data-ra] { cursor:pointer; }
.cal.pick td[data-date] { cursor:pointer; }
.cal.pick td[data-date]:hover { box-shadow: inset 0 0 0 2px var(--gold); }
.cal td.changed { background:#fff8e1; box-shadow: inset 0 0 0 2px #d4a017; }
.cal.edit .chip[data-ra]:hover { background:#e6ecf5; }
.cal.edit .chip.blocked[data-ra]:hover { background:#f3f3f3; }
.brk-label { font-size:.72rem; margin-top:8px; line-height:1.2; }
.raform td { height:auto; }
.raform .form-group { margin:2px 0 0 0; }
.raform select { font-size:.8rem; padding:2px 4px; }
.avail { border-collapse:collapse; font-size:.78rem; }
.avail th, .avail td { border:1px solid var(--line); padding:2px 4px; text-align:center; min-width:22px; }
.avail th.wk { background:var(--wkend); }
.avail thead th { color:var(--nova); }
.avail td.P { font-weight:700; color:#1e7b34; }
.avail td.U { color:#b03a2e; }
.avail td.A { color:#888; }
.legend { font-size:.8rem; color:var(--muted); margin-top:6px; }
.status-pill { display:inline-block; padding:2px 10px; border-radius:999px; font-size:.8rem; font-weight:600; }
.status-pill.draft { background:#fff3cd; color:#7a5d00; }
.status-pill.published { background:#d1e7dd; color:#0f5132; }
.status-pill.none { background:#e9ecef; color:#495057; }
"""


def ra_colors(ras: list[str]) -> dict[str, str]:
    return {r: RA_COLORS[i % len(RA_COLORS)] for i, r in enumerate(ras)}


def _weeks(inp: MonthInput):
    ws = week_start(inp.dates[0])
    while ws <= inp.dates[-1]:
        yield [ws + timedelta(days=k) for k in range(7)]
        ws += timedelta(days=7)


def calendar_html(inp: MonthInput, assignments: dict, uncovered: dict | None = None, locked=(), blocked=(),
                  editable: bool = False, pickable: bool = False, changed=()) -> str:
    """The month as a Sunday-first grid. locked: (ra, date) pairs shown as locked chips; blocked: pairs shown struck
    through. editable: chips carry data-ra/data-date so a click can lock or block them (the app's JS).
    pickable: each open night carries data-date so a click picks it for editing; changed nights are highlighted."""
    changed = set(changed)
    colors = ra_colors(inp.ras)
    uncovered = uncovered or {}
    locked, blocked = set(locked), set(blocked)

    def chip(r, d, kind=""):
        data = f' data-ra="{escape(r)}" data-date="{d.isoformat()}"' if editable else ""
        color = "" if kind == "blocked" else f' style="border-left-color:{colors.get(r, "#999")}"'
        return f'<span class="chip {kind}"{data}{color}>{escape(r)}</span>'

    in_month = set(inp.dates)
    rows = []
    for week in _weeks(inp):
        cells = []
        for d in week:
            if d not in in_month:
                cells.append('<td class="out"></td>')
                continue
            need = inp.coverage[d]
            if need == 0:
                cells.append(f'<td class="brk"><div class="day">{d.day}</div>'
                             f'<div class="brk-label">Break<br>scheduled separately</div></td>')
                continue
            cls = ("wkend" if inp.cat(d) == "weekend" else "") + (" changed" if d in changed else "")
            pick = f' data-date="{d.isoformat()}"' if pickable else ""
            on = list(assignments.get(d, []))
            on += sorted(r for r, ld in locked if ld == d and r not in on)        # locked since the last run
            on += sorted(r for r, bd in blocked if bd == d and r not in on)       # blocked, shown struck through
            chips = "".join(chip(r, d, "locked" if (r, d) in locked else "blocked" if (r, d) in blocked else "")
                            for r in on)
            if uncovered.get(d):
                chips += f'<span class="chip miss">Uncovered x{uncovered[d]}</span>'
            cells.append(f'<td class="{cls}"{pick}><div class="day">{d.day}<span class="need">needs {need}</span></div>'
                         f'{chips}</td>')
        rows.append("<tr>" + "".join(cells) + "</tr>")
    head = "".join(f"<th>{n}</th>" for n in DAY_NAMES)
    return (f'<table class="cal{" edit" if editable else ""}{" pick" if pickable else ""}"><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table>'
            '<div class="legend">Shaded = weekend night (counts toward weekend fairness). '
            'Striped = break night, scheduled separately.'
            + (' Outlined = locked on duty. Struck through = blocked from that night.' if locked or blocked else '')
            + (' Click a name to lock or block it, then run the optimizer again.' if editable else '')
            + (' Click a night to change who is on duty. Highlighted = changed, not saved yet.' if pickable else '')
            + '</div>')


def availability_html(inp: MonthInput) -> str:
    """Every RA's marks for the month (GRD view only). Break nights are left out."""
    open_dates = [d for d in inp.dates if inp.coverage[d] > 0]
    head = "".join(f'<th class="{"wk" if inp.cat(d) == "weekend" else ""}">{d.day}<br>'
                   f'<span style="font-weight:400">{DAY_NAMES[(d.weekday() + 1) % 7][0]}</span></th>'
                   for d in open_dates)
    body = []
    for r in inp.ras:
        marks = [inp.availability.get((r, d), "U") for d in open_dates]
        cells = "".join(f'<td class="{m}">{m}</td>' for m in marks)
        body.append(f"<tr><th style='text-align:left'>{escape(r)}</th>{cells}"
                    f"<td>{marks.count('P')}</td><td>{marks.count('U')}</td></tr>")
    return (f'<div style="overflow-x:auto"><table class="avail"><thead><tr><th>RA</th>{head}'
            f'<th>P</th><th>U</th></tr></thead><tbody>{"".join(body)}</tbody></table></div>'
            '<div class="legend">P = Preferred, A = Available, U = Unavailable. Shaded columns are weekend nights. '
            'Break nights are not shown.</div>')
