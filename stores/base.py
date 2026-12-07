"""Shared logic for the app's data stores.

The app talks to one store object. MemoryStore (stores/memory.py) keeps everything in memory, and is used for the tests
and when no database is set up. PostgresStore (stores/postgres.py) keeps everything in Supabase Postgres. Both get
their behavior from BaseStore, so they act the same; they differ only in the _load and _save methods.

All RA names here are made up. Demo rosters and demo availability are generated for staffs with demo_fill on.
"""
from __future__ import annotations

import random
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from scheduler.catalog import extra_weekend_nights, load_campus, load_hall_calendar, month_coverage, month_dates
from scheduler.ledger import check_rules, month_ledger
from scheduler.model import AVAILABLE, CATEGORIES, PREFERRED, UNAVAILABLE, MonthInput, category, solve

CAMPUS = load_campus()
HALL_CAL = load_hall_calendar()
EXTRA_WEEKEND = extra_weekend_nights(HALL_CAL)
MONTHS = ["2026-09", "2026-10", "2026-11", "2026-12", "2027-01", "2027-02", "2027-03", "2027-04"]
NAME_POOL = ["Ana", "Brooke", "Chris", "Diego", "Emma", "Finn", "Gia", "Hugo", "Iris", "Jay", "Kai", "Lena",
             "Milo", "Nora", "Owen", "Pia"]
DEMO_STAFF_SIZE = 8   # demo roster size for staffs whose real size isn't provided yet
LOCAL_TZ = ZoneInfo("America/New_York")
MARKS = (PREFERRED, AVAILABLE, UNAVAILABLE)
SOURCES = ("ra", "grd", "demo")


def month_label(ym: str) -> str:
    return datetime.strptime(ym, "%Y-%m").strftime("%B %Y")


def prev_ym(ym: str) -> str:
    y, m = map(int, ym.split("-"))
    return f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"


def next_ym(ym: str) -> str:
    y, m = map(int, ym.split("-"))
    return f"{y + 1}-01" if m == 12 else f"{y}-{m + 1:02d}"


def ym_dates(ym: str) -> list[date]:
    y, m = map(int, ym.split("-"))
    return month_dates(y, m)


def fmt_time(dt: datetime) -> str:
    """A saved time as Villanova sees it, e.g. "Dec 06 03:15 PM"."""
    return dt.astimezone(LOCAL_TZ).strftime("%b %d %I:%M %p")


def demo_roster(team: dict) -> list[str]:
    size = team.get("staff_size") or DEMO_STAFF_SIZE
    if team["id"] == "east-good-counsel":
        return NAME_POOL[:size]
    return sorted(random.Random(team["id"]).sample(NAME_POOL, size))


def demo_marks(team_id: str, ym: str, ra: str, dates: list[date], cov: dict[date, int]) -> dict[date, str]:
    """Made-up availability for one RA and month: about 25% Preferred, 15% Unavailable. Same input, same output."""
    rng = random.Random(f"{team_id}:{ym}:{ra}")
    marks = {}
    for d in dates:
        if cov[d] == 0:
            continue                          # break nights are not part of the form
        u = rng.random()
        marks[d] = PREFERRED if u < 0.25 else UNAVAILABLE if u >= 0.85 else AVAILABLE
    if team_id == "east-good-counsel" and ym == "2026-10" and ra == "Diego":
        for d in marks:                       # demo story: Diego away every October weekend
            if category(d, EXTRA_WEEKEND) == "weekend":
                marks[d] = UNAVAILABLE
    return marks


START = "start"     # carried_from value when the month started from balances the GRD entered


def start_balances(counts: dict[str, dict[str, int]]) -> dict[tuple[str, str], float]:
    """Balances from nights worked so far: each RA's nights minus the staff average, per category. With the whole
    staff present all along, this equals nights worked minus fair share, the same balance carry-forward keeps."""
    out = {}
    for c in CATEGORIES:
        avg = sum(x[c] for x in counts.values()) / len(counts)
        for r, x in counts.items():
            out[r, c] = round(x[c] - avg, 4)
    return out


def balances_from_ledger(ras: list[str], ledger: dict) -> dict[tuple[str, str], float]:
    return {(r, c): ledger[r]["balance"][c] for r in ras for c in CATEGORIES}


class BaseStore:
    """The app's data operations. Subclasses provide storage through the _load and _save methods."""

    # ---- storage, provided by subclasses -----------------------------------------------------------------------
    def teams(self) -> list[dict]:
        """Every staff, in catalog order: id, area, name, buildings, staff_size, weekday_coverage, weekend_coverage,
        note, demo_fill."""
        raise NotImplementedError

    def _load_roster(self, team_id: str) -> list[str]:
        raise NotImplementedError

    def _add_ras(self, team_id: str, names: list[str]) -> None:
        """Add RAs to a roster. Names already there are left alone."""
        raise NotImplementedError

    def _load_marks(self, team_id: str, ym: str) -> dict[tuple[str, date], str]:
        raise NotImplementedError

    def _load_target(self, team_id: str, ym: str) -> date | None:
        """The month's target submission date, or None if the GRD hasn't set one."""
        raise NotImplementedError

    def _save_target(self, team_id: str, ym: str, target: date | None) -> None:
        raise NotImplementedError

    def _load_submissions(self, team_id: str, ym: str) -> dict[str, tuple[datetime, str]]:
        """{ra: (submitted_at, source)}"""
        raise NotImplementedError

    def _save_submission(self, team_id: str, ym: str, ra: str, marks: dict[date, str], source: str,
                         overwrite: bool = True) -> None:
        """Save one RA's marks for a month and record the submission, together. With overwrite=False nothing that
        already exists is changed (used for demo data, so it can never replace a real submission)."""
        raise NotImplementedError

    def _load_prior(self, team_id: str, ym: str) -> tuple[dict[date, list[str]], dict[tuple[str, str], float]] | None:
        """A published month's final assignments and end-of-month balances, or None if it isn't published."""
        raise NotImplementedError

    def _load_start(self, team_id: str, ym: str) -> dict[str, dict[str, int]]:
        """The GRD's starting point for a month: {ra: {"weekday": n, "weekend": n}} nights worked before the month.
        Empty if none was entered. Only active RAs are included."""
        raise NotImplementedError

    def _save_start(self, team_id: str, ym: str, counts: dict[str, dict[str, int]] | None) -> None:
        """Replace the month's starting point with counts (all at once), or remove it when counts is None."""
        raise NotImplementedError

    def _load_published(self, team_id: str, ym: str) -> dict | None:
        """A published month as saved: ras, coverage, availability, assignments, result (without assignments),
        balances, carried_from, published_at. None if it isn't published."""
        raise NotImplementedError

    def _save_published(self, team_id: str, ym: str, record: dict) -> None:
        """Save a published month, replacing any earlier version, all at once or not at all."""
        raise NotImplementedError

    def _save_edit(self, team_id: str, ym: str, assignments: dict[date, list[str]],
                   balances: dict[tuple[str, str], float], result: dict) -> None:
        """Replace a published month's assignments, balances and result (with its edit log), all at once. Everything
        else, including when it was first published, stays."""
        raise NotImplementedError

    def _save_balances(self, team_id: str, ym: str, balances: dict[tuple[str, str], float]) -> None:
        """Replace a published month's end-of-month balances (when an earlier month changed)."""
        raise NotImplementedError

    # ---- accounts and invites (Phase 3), provided by subclasses ------------------------------------------------
    # Accounts link a Supabase Auth user to a role. Passwords never reach the store.
    def get_account(self, user_id: str) -> dict | None:
        """{user_id, email, role} or None."""
        raise NotImplementedError

    def account_by_email(self, email: str) -> dict | None:
        raise NotImplementedError

    def grd_teams(self, user_id: str) -> list[str]:
        raise NotImplementedError

    def ra_claim(self, user_id: str) -> tuple[str, str] | None:
        """(team_id, name) of the active roster name this account claimed, or None."""
        raise NotImplementedError

    def roster_detail(self, team_id: str) -> list[dict]:
        """Every roster name, removed ones included: {name, active, user_id, email}."""
        raise NotImplementedError

    def add_ra(self, team_id: str, name: str) -> None:
        """Add a name to the roster, or bring back one that was removed."""
        raise NotImplementedError

    def deactivate_ra(self, team_id: str, name: str) -> None:
        """Take a name off the roster. Its history stays; its account can no longer sign in."""
        raise NotImplementedError

    def create_ra_account(self, user_id: str, email: str, team_id: str, name: str) -> bool:
        """Add the account and claim the name together. False (and nothing saved) if the name is taken or removed."""
        raise NotImplementedError

    def create_grd_account(self, user_id: str, email: str, team_ids: list[str], invite_id: int | None = None,
                           role: str = "grd", display_name: str | None = None) -> bool:
        """Add a GRD account and its staffs together. With invite_id, the invite is used up in the same step; False
        (and nothing saved) if it was already used, turned off or expired."""
        raise NotImplementedError

    def delete_account(self, user_id: str) -> None:
        """Remove an account. A claimed roster name becomes unclaimed again."""
        raise NotImplementedError

    def add_invite(self, kind: str, token_hash: str, expires_at: datetime, team_id: str | None = None,
                   team_ids: list[str] | None = None, user_id: str | None = None, created_by: str | None = None,
                   replace: bool = False) -> None:
        """Save a link's token hash. With replace, earlier active links of the same kind for the same staff (or
        user) are turned off in the same step."""
        raise NotImplementedError

    def find_invite(self, token_hash: str) -> dict | None:
        raise NotImplementedError

    def revoke_invites(self, kind: str, team_id: str | None = None, user_id: str | None = None) -> int:
        """Turn off active links of a kind for a staff or user. Returns how many."""
        raise NotImplementedError

    def use_invite(self, invite_id: int) -> bool:
        """Mark a single-use link used. False if it was already used, turned off or expired."""
        raise NotImplementedError

    def active_staff_invite(self, team_id: str) -> dict | None:
        """The staff's current invite link (not turned off, not expired), or None."""
        raise NotImplementedError

    def grd_accounts(self) -> list[dict]:
        """Every GRD and admin account: {user_id, email, role, team_ids, created_at}, oldest first."""
        raise NotImplementedError

    def grd_invites(self) -> list[dict]:
        """Every GRD invite link (newest first), with the same fields as find_invite()."""
        raise NotImplementedError

    def revoke_invite(self, invite_id: int, kind: str) -> bool:
        """Turn off one unused link of this kind. False if it was already used or turned off."""
        raise NotImplementedError

    def set_grd_teams(self, user_id: str, team_ids: list[str]) -> None:
        """Replace the staffs a GRD runs."""
        raise NotImplementedError

    # ---- staffs and rosters ------------------------------------------------------------------------------------
    def team(self, team_id: str) -> dict:
        for t in self.teams():
            if t["id"] == team_id:
                return t
        raise KeyError(f"no staff with id {team_id!r}")

    def roster(self, team: dict) -> list[str]:
        names = self._load_roster(team["id"])
        if not names and team.get("demo_fill"):
            self._add_ras(team["id"], demo_roster(team))
            names = self._load_roster(team["id"])
        return names

    # ---- availability ------------------------------------------------------------------------------------------
    def month_frame(self, team: dict, ym: str) -> tuple[list[date], dict[date, int]]:
        dates = ym_dates(ym)
        return dates, month_coverage(team, dates, HALL_CAL)

    def _fill_demo(self, team: dict, ym: str) -> dict[str, tuple[datetime, str]]:
        """For demo staffs, give every RA who hasn't submitted made-up availability. Returns the submissions."""
        subs = self._load_submissions(team["id"], ym)
        if not team.get("demo_fill"):
            return subs
        missing = [r for r in self.roster(team) if r not in subs]
        if missing:
            dates, cov = self.month_frame(team, ym)
            for r in missing:
                self._save_submission(team["id"], ym, r, demo_marks(team["id"], ym, r, dates, cov), "demo",
                                      overwrite=False)
            subs = self._load_submissions(team["id"], ym)
        return subs

    def marks_for(self, team: dict, ym: str) -> dict[tuple[str, date], str]:
        self._fill_demo(team, ym)
        return self._load_marks(team["id"], ym)

    def submissions(self, team: dict, ym: str) -> dict[str, str]:
        """{ra: "demo data" or the time they submitted} for everyone who has submitted."""
        subs = self._fill_demo(team, ym)
        return {r: "demo data" if src == "demo" else fmt_time(at) for r, (at, src) in subs.items()}

    def target_date(self, team: dict, ym: str) -> date | None:
        return self._load_target(team["id"], ym)

    def set_target_date(self, team: dict, ym: str, target: date | None) -> None:
        if target is not None and not isinstance(target, date):
            raise ValueError("target must be a date")
        self._save_target(team["id"], ym, target)

    def submission_status(self, team: dict, ym: str, today: date | None = None) -> dict:
        """Who has submitted for the month, against the target date. Late submissions are fine; they're only noted.
        Returns {"target", "done", "total", "rows": [{ra, submitted, when, source, late, overdue}]}."""
        target = self.target_date(team, ym)
        today = today or datetime.now(LOCAL_TZ).date()
        subs = self._fill_demo(team, ym)
        rows = []
        for r in self.roster(team):
            if r in subs:
                at, src = subs[r]
                rows.append({"ra": r, "submitted": True, "when": "demo data" if src == "demo" else fmt_time(at),
                             "source": src, "overdue": False,
                             "late": bool(target and src != "demo" and at.astimezone(LOCAL_TZ).date() > target)})
            else:
                rows.append({"ra": r, "submitted": False, "when": None, "source": None, "late": False,
                             "overdue": bool(target and today > target)})
        return {"target": target, "done": sum(x["submitted"] for x in rows), "total": len(rows), "rows": rows}

    def missing_submissions(self, team: dict, ym: str) -> list[str]:
        done = self.submissions(team, ym)
        return [r for r in self.roster(team) if r not in done]

    def submit(self, team: dict, ym: str, ra: str, marks: dict[date, str], source: str = "ra") -> None:
        """Save an RA's marks for every open night of the month."""
        if ra not in self.roster(team):
            raise ValueError(f"{ra} is not on the {team['name']} roster")
        if source not in SOURCES:
            raise ValueError(f"unknown source {source!r}")
        dates, cov = self.month_frame(team, ym)
        open_nights = {d for d in dates if cov[d] > 0}
        if set(marks) != open_nights:
            raise ValueError(f"marks must cover exactly the {len(open_nights)} open nights of {month_label(ym)}")
        if any(v not in MARKS for v in marks.values()):
            raise ValueError("each mark must be P, A or U")
        self._save_submission(team["id"], ym, ra, marks, source, overwrite=True)

    # ---- scheduling --------------------------------------------------------------------------------------------
    # ---- fairness starting point -------------------------------------------------------------------------------
    def start_counts(self, team: dict, ym: str) -> dict[str, dict[str, int]]:
        """The starting point the GRD entered for this month, or {} if none."""
        return self._load_start(team["id"], ym)

    def set_start_counts(self, team: dict, ym: str, counts: dict[str, dict[str, int]] | None) -> None:
        """Save the weekday and weekend nights each RA worked before this month (for example, when the staff starts
        using the app in January). It replaces carry-forward for this month. None removes it."""
        if counts is not None:
            roster = set(self.roster(team))
            unknown = sorted(set(counts) - roster)
            if unknown:
                raise ValueError(f"not on the {team['name']} roster: {', '.join(unknown)}")
            if not counts:
                raise ValueError("enter nights for at least one RA")
            for r, c in counts.items():
                if set(c) != set(CATEGORIES) or any(type(v) is not int or not 0 <= v <= 500 for v in c.values()):
                    raise ValueError(f"{r}: weekday and weekend nights must be whole numbers from 0 to 500")
        self._save_start(team["id"], ym, counts)

    def counts_so_far(self, team: dict, ym: str) -> dict[str, dict[str, int]]:
        """Weekday and weekend nights each RA on the roster worked before this month: the month's starting point if
        the GRD entered one, else the previous month's total plus what it published, else 0. Prefills the GRD's form."""
        start = self._load_start(team["id"], ym)
        roster = self.roster(team)
        if start:
            return {r: dict(start.get(r, {c: 0 for c in CATEGORIES})) for r in roster}
        prev = prev_ym(ym)
        prior = self._load_prior(team["id"], prev) if prev >= MONTHS[0] else None
        if prior is None:
            return {r: {c: 0 for c in CATEGORIES} for r in roster}
        out = self.counts_so_far(team, prev)
        for d, rs in prior[0].items():
            for r in rs:
                if r in out:
                    out[r][category(d, EXTRA_WEEKEND)] += 1
        return out

    def _prior(self, team: dict, ym: str):
        """(last month's assignments, starting balances, where the balances came from) for running a month.
        A starting point the GRD entered wins over carry-forward ("start"); otherwise last month's published
        balances (its "YYYY-MM"); otherwise everyone starts even (None)."""
        prior = self._load_prior(team["id"], prev_ym(ym))
        assignments = prior[0] if prior else {}
        start = self._load_start(team["id"], ym)
        if start:
            return assignments, start_balances(start), START
        if prior:
            return assignments, prior[1], prev_ym(ym)
        return assignments, {}, None

    def month_input(self, team: dict, ym: str) -> tuple[MonthInput, str | None]:
        dates, cov = self.month_frame(team, ym)
        prior_assignments, prior_balance, carried = self._prior(team, ym)
        inp = MonthInput(self.roster(team), dates, self.marks_for(team, ym), cov,
                         prior_assignments=prior_assignments,
                         prior_balance=prior_balance,
                         extra_weekend=EXTRA_WEEKEND)
        return inp, carried

    def run(self, team: dict, ym: str, locked=(), blocked=()) -> dict:
        """Solve the month. locked: (ra, date) pairs kept on duty; blocked: pairs kept off. Raises LockConflict
        (a ValueError listing the reasons) when the locks break a hard rule."""
        inp, carried = self.month_input(team, ym)
        inp.locked, inp.blocked = set(locked), set(blocked)
        result = solve(inp)
        return {"key": (team["id"], ym), "inp": inp, "result": result,
                "ledger": month_ledger(inp, result["assignments"]), "carried_from": carried}

    def publish(self, draft: dict) -> list[str]:
        """Publish a draft, replacing any earlier version. Returns the later published months whose balances were
        recalculated because they carry forward from this one."""
        team_id, ym = draft["key"]
        inp, result = draft["inp"], draft["result"]
        self._save_published(team_id, ym, {
            "ras": list(inp.ras),
            "coverage": dict(inp.coverage),
            "availability": dict(inp.availability),
            "assignments": {d: list(result["assignments"].get(d, [])) for d in inp.dates},
            "result": {k: v for k, v in result.items() if k not in ("assignments", "edits")},
            "balances": balances_from_ledger(inp.ras, draft["ledger"]),
            "carried_from": draft.get("carried_from"),
        })
        return self._carry_forward(self.team(team_id), ym)

    # ---- edits after publishing --------------------------------------------------------------------------------
    def preview_edit(self, team: dict, ym: str, changes: dict[date, list[str]]) -> dict:
        """The published month with some nights changed, shaped like published() (so the app can show it), plus:
        problems (every rule the edited calendar breaks), new_problems (the ones the edit adds, including at the
        start of next month if it's published) and changed (the nights that differ). Raises ValueError for a change
        that can't be saved at all (a name not on the month's roster, a night not in the month, a break night)."""
        pub = self.published(team, ym)
        if pub is None:
            raise ValueError(f"{month_label(ym)} isn't published")
        inp, before = pub["inp"], pub["result"]["assignments"]
        after = {d: list(rs) for d, rs in before.items()}
        for d, rs in changes.items():
            if d not in inp.coverage:
                raise ValueError(f"{d} is not in {month_label(ym)}")
            if inp.coverage[d] == 0 and rs:
                raise ValueError(f"{d:%a %b %d} is a break night, scheduled separately")
            unknown = [r for r in rs if r not in inp.ras]
            if unknown:
                raise ValueError(f"not on the {month_label(ym)} roster: {', '.join(unknown)}")
            if len(set(rs)) != len(rs):
                raise ValueError(f"{d:%a %b %d}: an RA is listed twice")
            after[d] = list(rs)
        changed = sorted(d for d in inp.dates if sorted(after.get(d, [])) != sorted(before.get(d, [])))
        uncovered = {d: inp.coverage[d] - len(after[d]) for d in inp.dates if len(after[d]) < inp.coverage[d]}
        result = {**pub["result"], "assignments": after, "uncovered": uncovered,
                  # the solver's explanations still hold for nights the edit didn't touch
                  "diagnosis": [i for i in pub["result"].get("diagnosis", []) if i["date"] not in changed]}
        problems = check_rules(inp, after)
        new = [p for p in problems if p not in set(check_rules(inp, before))]
        nxt = self.published(team, next_ym(ym))
        if nxt is not None:
            n_inp = nxt["inp"]
            then = set(check_rules(n_inp, nxt["result"]["assignments"]))
            n_inp.prior_assignments = after
            new += [f"next month: {p}" for p in check_rules(n_inp, nxt["result"]["assignments"]) if p not in then]
        return {**pub, "result": result, "ledger": month_ledger(inp, after), "problems": problems,
                "new_problems": new, "changed": changed}

    def edit_published(self, team: dict, ym: str, changes: dict[date, list[str]], by: str, note: str = "") -> dict:
        """Save edits to a published month (for example a swap between RAs). Rules may break: the problems are
        recorded in the edit log, not refused. Balances are recalculated from the edited calendar, and so are later
        published months that carry forward from it. Returns the log entry."""
        prev = self.preview_edit(team, ym, changes)
        if not prev["changed"]:
            raise ValueError("nothing changed")
        before = self.published(team, ym)["result"]["assignments"]
        entry = {
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "by": by,
            "note": note.strip()[:300],
            "changes": [{"night": d.isoformat(), "from": before.get(d, []), "to": prev["result"]["assignments"][d]}
                        for d in prev["changed"]],
            "problems": prev["new_problems"],
        }
        result = {k: v for k, v in prev["result"].items() if k != "assignments"}
        result["edits"] = list(result.get("edits", [])) + [entry]
        self._save_edit(team["id"], ym, prev["result"]["assignments"],
                        balances_from_ledger(prev["inp"].ras, prev["ledger"]), result)
        entry["recalculated"] = self._carry_forward(team, ym)
        return entry

    def _carry_forward(self, team: dict, ym: str) -> list[str]:
        """After a published month changes, recalculate the balances of the published months after it that carry
        forward from it, in order, stopping at the first that doesn't. Their calendars don't change."""
        done = []
        n = next_ym(ym)
        while n in MONTHS:
            rec = self._load_published(team["id"], n)
            if rec is None or rec["carried_from"] != prev_ym(n):
                break
            prior = self._load_prior(team["id"], prev_ym(n))
            inp = MonthInput(rec["ras"], ym_dates(n), rec["availability"], rec["coverage"],
                             prior_balance=prior[1] if prior else {}, extra_weekend=EXTRA_WEEKEND)
            self._save_balances(team["id"], n, balances_from_ledger(inp.ras, month_ledger(inp, rec["assignments"])))
            done.append(n)
            n = next_ym(n)
        return done

    def published(self, team: dict, ym: str) -> dict | None:
        """A published month, shaped like a draft from run(), plus balances and published_at."""
        rec = self._load_published(team["id"], ym)
        if rec is None:
            return None
        prior = self._load_prior(team["id"], prev_ym(ym))
        inp = MonthInput(rec["ras"], ym_dates(ym), rec["availability"], rec["coverage"],
                         prior_assignments=prior[0] if prior else {},
                         extra_weekend=EXTRA_WEEKEND)
        # The balances it started from, worked back from the balances saved at publishing (saved = start + nights -
        # share). So the published view stays as published, even if an earlier month or starting point changes later.
        share = {c: inp.share(c) for c in CATEGORIES}
        for r in inp.ras:
            for c in CATEGORIES:
                n = sum(1 for d, rs in rec["assignments"].items() if r in rs and inp.cat(d) == c)
                start = rec["balances"].get((r, c), 0.0) - n + share[c]
                if abs(start) >= 0.00005:
                    inp.prior_balance[r, c] = round(start, 4)
        result = {**rec["result"], "assignments": rec["assignments"]}
        return {"key": (team["id"], ym), "inp": inp, "result": result,
                "ledger": month_ledger(inp, rec["assignments"]), "balances": rec["balances"],
                "carried_from": rec["carried_from"], "published_at": fmt_time(rec["published_at"])}
