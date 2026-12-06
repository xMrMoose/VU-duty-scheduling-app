"""In-memory stand-in for the database while the app is a skeleton (Supabase replaces this).

Holds synthetic rosters, RA availability submissions, and published schedules. All names and availability here are
made up. On startup it publishes September and October 2026 for Good Counsel Staff, so November shows carry-forward.
"""
from __future__ import annotations

import random
from datetime import datetime

from scheduler.catalog import (extra_weekend_nights, load_campus, load_hall_calendar, month_coverage, month_dates,
                               staff_team)
from scheduler.ledger import month_ledger
from scheduler.model import AVAILABLE, CATEGORIES, PREFERRED, UNAVAILABLE, MonthInput, category, solve

CAMPUS = load_campus()
HALL_CAL = load_hall_calendar()
EXTRA_WEEKEND = extra_weekend_nights(HALL_CAL)
MONTHS = ["2026-09", "2026-10", "2026-11", "2026-12", "2027-01", "2027-02", "2027-03", "2027-04"]
NAME_POOL = ["Ana", "Brooke", "Chris", "Diego", "Emma", "Finn", "Gia", "Hugo", "Iris", "Jay", "Kai", "Lena",
             "Milo", "Nora", "Owen", "Pia"]


def month_label(ym: str) -> str:
    return datetime.strptime(ym, "%Y-%m").strftime("%B %Y")


def prev_ym(ym: str) -> str:
    y, m = map(int, ym.split("-"))
    return f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"


DEMO_STAFF_SIZE = 8   # demo roster size for staffs whose real size isn't provided yet


def roster(team: dict) -> list[str]:
    size = team["staff_size"] or DEMO_STAFF_SIZE
    if team["id"] == "east-good-counsel":
        return NAME_POOL[:size]
    return sorted(random.Random(team["id"]).sample(NAME_POOL, size))


class DemoStore:
    def __init__(self):
        self.marks: dict[tuple[str, str], dict] = {}        # (team_id, ym) -> {(ra, date): P/A/U}
        self.submitted: dict[tuple[str, str], dict] = {}    # (team_id, ym) -> {ra: "demo data" or timestamp}
        self.published: dict[tuple[str, str], dict] = {}    # (team_id, ym) -> schedule, ledger, balances

    # -- availability -------------------------------------------------------------------------------------------
    def month_frame(self, team: dict, ym: str):
        y, m = map(int, ym.split("-"))
        dates = month_dates(y, m)
        return dates, month_coverage(team, dates, HALL_CAL)

    def marks_for(self, team: dict, ym: str) -> dict:
        key = (team["id"], ym)
        if key not in self.marks:
            dates, cov = self.month_frame(team, ym)
            rng = random.Random(f"{team['id']}:{ym}")
            marks = {}
            for r in roster(team):
                for d in dates:
                    if cov[d] == 0:
                        continue                      # break nights are not part of the form
                    u = rng.random()
                    marks[r, d] = PREFERRED if u < 0.25 else UNAVAILABLE if u >= 0.85 else AVAILABLE
            if team["id"] == "east-good-counsel" and ym == "2026-10":
                for d in dates:                       # demo story: Diego away every October weekend
                    if cov[d] > 0 and category(d, EXTRA_WEEKEND) == "weekend":
                        marks["Diego", d] = UNAVAILABLE
            self.marks[key] = marks
            self.submitted[key] = {r: "demo data" for r in roster(team)}
        return self.marks[key]

    def submit(self, team: dict, ym: str, ra: str, ra_marks: dict) -> None:
        marks = self.marks_for(team, ym)
        marks.update({(ra, d): v for d, v in ra_marks.items()})
        self.submitted[(team["id"], ym)][ra] = datetime.now().strftime("%b %d %I:%M %p")

    def missing_submissions(self, team: dict, ym: str) -> list[str]:
        self.marks_for(team, ym)
        done = self.submitted[(team["id"], ym)]
        return [r for r in roster(team) if r not in done]

    # -- scheduling ---------------------------------------------------------------------------------------------
    def month_input(self, team: dict, ym: str) -> tuple[MonthInput, str | None]:
        dates, cov = self.month_frame(team, ym)
        prior = self.published.get((team["id"], prev_ym(ym)))
        inp = MonthInput(roster(team), dates, self.marks_for(team, ym), cov,
                         prior_assignments=prior["result"]["assignments"] if prior else {},
                         prior_balance=prior["balances"] if prior else {},
                         extra_weekend=EXTRA_WEEKEND)
        return inp, (prev_ym(ym) if prior else None)

    def run(self, team: dict, ym: str) -> dict:
        inp, carried = self.month_input(team, ym)
        result = solve(inp)
        return {"key": (team["id"], ym), "inp": inp, "result": result,
                "ledger": month_ledger(inp, result["assignments"]), "carried_from": carried}

    def publish(self, draft: dict) -> None:
        led = draft["ledger"]
        self.published[draft["key"]] = {
            **draft,
            "balances": {(r, c): led[r]["balance"][c] for r in draft["inp"].ras for c in CATEGORIES},
            "published_at": datetime.now().strftime("%b %d %I:%M %p"),
        }


STORE = DemoStore()
_gc = staff_team("east-good-counsel")
for _ym in ("2026-09", "2026-10"):
    STORE.publish(STORE.run(_gc, _ym))
