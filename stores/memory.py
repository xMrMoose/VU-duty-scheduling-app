"""In-memory store: used by the tests, and by the app when DATABASE_URL isn't set. Everything is lost on restart."""
from __future__ import annotations

import copy
from datetime import date, datetime, timezone

from .base import CAMPUS, BaseStore


class MemoryStore(BaseStore):
    def __init__(self):
        self._teams = [{**t, "demo_fill": True} for t in CAMPUS["staff_teams"]]
        self._rosters: dict[str, list[str]] = {}
        self._marks: dict[tuple[str, str], dict[tuple[str, date], str]] = {}      # (team, ym) -> {(ra, d): mark}
        self._subs: dict[tuple[str, str], dict[str, tuple[datetime, str]]] = {}   # (team, ym) -> {ra: (at, src)}
        self._published: dict[tuple[str, str], dict] = {}

    def teams(self) -> list[dict]:
        return [dict(t) for t in self._teams]

    def _load_roster(self, team_id):
        return list(self._rosters.get(team_id, []))

    def _add_ras(self, team_id, names):
        roster = self._rosters.setdefault(team_id, [])
        roster += [n for n in names if n not in roster]

    def _load_marks(self, team_id, ym):
        return dict(self._marks.get((team_id, ym), {}))

    def _load_submissions(self, team_id, ym):
        return dict(self._subs.get((team_id, ym), {}))

    def _save_submission(self, team_id, ym, ra, marks, source, overwrite=True):
        subs = self._subs.setdefault((team_id, ym), {})
        if not overwrite and ra in subs:
            return
        month = self._marks.setdefault((team_id, ym), {})
        for d, v in marks.items():
            if overwrite or (ra, d) not in month:
                month[ra, d] = v
        subs[ra] = (datetime.now(timezone.utc), source)

    def _load_prior(self, team_id, ym):
        rec = self._published.get((team_id, ym))
        return (copy.deepcopy(rec["assignments"]), dict(rec["balances"])) if rec else None

    def _load_published(self, team_id, ym):
        rec = self._published.get((team_id, ym))
        return copy.deepcopy(rec) if rec else None

    def _save_published(self, team_id, ym, record):
        self._published[team_id, ym] = {**copy.deepcopy(record), "published_at": datetime.now(timezone.utc)}
