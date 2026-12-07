"""Campus-wide evaluation: every staff, every scheduled month of 2026-27, three ways of building the schedule.

Real inputs: each staff's size and weekday/weekend coverage (data/campus.json) and the hall calendar with its
breaks (data/hall_calendar_2026_27.json). Synthetic inputs: RA names and availability. Each RA gets their own
weekend-unavailability rate (10% to 50%), so some RAs are persistently harder to schedule on weekends, the
situation carry-forward fairness is meant to handle.

Methods compared, each run September 2026 through April 2027 with the previous month's schedule carried in:
  optimizer          the app's model (scheduler/model.py), all six priorities
  no carry-forward   the same model with fairness only within each month (use_history=False)
  by-hand rule       a simple stand-in for a GRD filling the calendar night by night: on each night, pick an
                     available RA who isn't blocked by a rule and has the fewest nights in that category this
                     month (Preferred first, then alphabetical). No running balance across months.

Every schedule, whatever made it, goes through the independent rule checker and fairness ledger
(scheduler/ledger.py), so all three are measured the same way.

Run from the project folder:  python examples/campus_evaluation.py
Writes outputs/campus_evaluation.csv (one row per staff, month and method) and outputs/campus_evaluation.txt.
"""
import csv
import random
import sys
import time
from datetime import timedelta
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from scheduler.catalog import (extra_weekend_nights, load_campus, load_hall_calendar, month_coverage,  # noqa: E402
                               month_dates)
from scheduler.ledger import check_rules, month_ledger  # noqa: E402
from scheduler.model import (AVAILABLE, CATEGORIES, MAX_NIGHTS_PER_WEEK, PREFERRED, UNAVAILABLE,  # noqa: E402
                             MonthInput, solve, week_start)

MONTHS = [(2026, 9), (2026, 10), (2026, 11), (2026, 12), (2027, 1), (2027, 2), (2027, 3), (2027, 4)]
METHODS = ["optimizer", "no carry-forward", "by-hand rule"]
SEED = 4170
OUT = []


def say(text=""):
    print(text, flush=True)
    OUT.append(text)


def make_ras(n):
    return [f"RA{i:02d}" for i in range(1, n + 1)]


def synthetic_availability(ras, dates, cat, weekend_u, rng):
    marks = {}
    for r in ras:
        for d in dates:
            u_rate = weekend_u[r] if cat(d) == "weekend" else 0.12
            u = rng.random()
            marks[r, d] = UNAVAILABLE if u < u_rate else PREFERRED if u < u_rate + 0.25 else AVAILABLE
    return marks


def by_hand(inp: MonthInput) -> dict:
    """Night-by-night greedy fill, the way a schedule is often built by hand."""
    on_duty = {d: list(rs) for d, rs in inp.prior_assignments.items()}
    month_count = {(r, c): 0 for r in inp.ras for c in CATEGORIES}
    assignments = {}
    for d in inp.dates:
        chosen = []
        c = inp.cat(d)
        for _ in range(inp.coverage[d]):
            ok = []
            for r in inp.ras:
                if r in chosen or inp.availability.get((r, d)) not in (PREFERRED, AVAILABLE):
                    continue
                if r in on_duty.get(d - timedelta(days=1), []):
                    continue
                ws = week_start(d)
                if sum(1 for k in range(7) if r in on_duty.get(ws + timedelta(days=k), [])) >= MAX_NIGHTS_PER_WEEK:
                    continue
                ok.append(r)
            if not ok:
                break
            r = min(ok, key=lambda r: (month_count[r, c], inp.availability[r, d] != PREFERRED, r))
            chosen.append(r)
            month_count[r, c] += 1
        assignments[d] = chosen
        on_duty[d] = chosen
    return {"assignments": assignments, "stages": []}


def run_year(team, hall_cal, rng):
    ras = make_ras(team["staff_size"])
    extra = extra_weekend_nights(hall_cal)
    weekend_u = {r: rng.uniform(0.10, 0.50) for r in ras}
    # Same availability for every method, so the comparison is like for like.
    months = []
    for y, m in MONTHS:
        dates = month_dates(y, m)
        cov = month_coverage(team, dates, hall_cal)
        probe = MonthInput(ras, dates, {}, cov, extra_weekend=extra)
        months.append((f"{y}-{m:02d}", dates, cov, synthetic_availability(ras, dates, probe.cat, weekend_u, rng)))

    rows = []
    for method in METHODS:
        prior_assign, prior_bal = {}, {}
        for label, dates, cov, avail in months:
            inp = MonthInput(ras, dates, avail, cov, prior_assignments=prior_assign, prior_balance=prior_bal,
                             extra_weekend=extra, use_history=(method != "no carry-forward"))
            t0 = time.perf_counter()
            res = by_hand(inp) if method == "by-hand rule" else solve(inp)
            secs = time.perf_counter() - t0
            a = res["assignments"]
            led = month_ledger(inp, a)
            problems = check_rules(inp, a)
            uncovered = sum(max(0, cov[d] - len(a.get(d, []))) for d in dates)
            # A short night is reported by the solver as a gap, not a rule break; count real rule breaks only.
            breaks = [p for p in problems if "needed" not in p]
            prefs = [led[r]["preferred"] / led[r]["preferred_marked"] for r in ras if led[r]["preferred_marked"]]
            gap = {c: max(led[r]["balance"][c] for r in ras) - min(led[r]["balance"][c] for r in ras)
                   for c in CATEGORIES}
            mon = {c: max(led[r]["count"][c] for r in ras) - min(led[r]["count"][c] for r in ras) for c in CATEGORIES}
            rows.append({
                "staff": team["name"], "area": team["area"], "ras": len(ras),
                "weekday_need": team["weekday_coverage"], "weekend_need": team["weekend_coverage"],
                "method": method, "month": label,
                "open_nights": sum(1 for d in dates if cov[d] > 0), "ra_nights": sum(cov.values()),
                "uncovered": uncovered, "rule_breaks": len(breaks),
                "weekend_balance_gap": round(gap["weekend"], 2), "weekday_balance_gap": round(gap["weekday"], 2),
                "weekend_month_gap": mon["weekend"], "weekday_month_gap": mon["weekday"],
                "assigned": sum(len(a.get(d, [])) for d in dates),
                "preferred_granted": sum(led[r]["preferred"] for r in ras),
                "preferred_marked": sum(led[r]["preferred_marked"] for r in ras),
                "lowest_ra_preferred_pct": round(100 * min(prefs), 1) if prefs else "",
                "all_stages_optimal": all(s[2] == "OPTIMAL" for s in res["stages"]) if res["stages"] else "",
                "seconds": round(secs, 2),
                "uncovered_causes": "; ".join(f"{i['date']:%b %d}: {i['type']} ({i['reason']})"
                                              for i in res.get("diagnosis", [])),
            })
            prior_assign = {d: rs for d, rs in a.items() if rs}
            prior_bal = {(r, c): led[r]["balance"][c] for r in ras for c in CATEGORIES}
    return rows


def main():
    campus, hall_cal = load_campus(), load_hall_calendar()
    rng = random.Random(SEED)
    all_rows = []
    staffs = [t for t in campus["staff_teams"] if not t.get("demo")]   # leave out the made-up demo staff
    for team in staffs:
        t0 = time.perf_counter()
        all_rows += run_year(team, hall_cal, rng)
        print(f"  {team['name']}: {time.perf_counter() - t0:.1f}s", flush=True)

    out = APP / "outputs"
    with open(out / "campus_evaluation.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(all_rows[0]))
        w.writeheader()
        w.writerows(all_rows)

    def year(method, staff=None):
        rs = [r for r in all_rows if r["method"] == method and (staff is None or r["staff"] == staff)]
        last = [r for r in rs if r["month"] == f"{MONTHS[-1][0]}-{MONTHS[-1][1]:02d}"]
        return rs, last

    say("Campus-wide evaluation, September 2026 to April 2027 (8 months, real staff sizes, coverage and breaks;")
    say("synthetic availability with a different weekend-unavailability rate for each RA). Seed 4170.")
    say()
    say("Table 1. Optimizer, per staff, over the whole year")
    say(f"{'Staff':<52}{'RAs':>4}{'Need':>6}{'RA-nights':>10}{'Uncov':>6}{'Breaks':>7}"
        f"{'Wkend gap':>10}{'Wkday gap':>10}{'Pref %':>7}{'Max s':>7}{'Optimal':>9}")
    for team in staffs:
        rs, last = year("optimizer", team["name"])
        need = f"{team['weekday_coverage']}/{team['weekend_coverage']}"
        pref = 100 * sum(r["preferred_granted"] for r in rs) / sum(r["preferred_marked"] for r in rs)
        say(f"{team['name']:<52}{team['staff_size']:>4}{need:>6}{sum(r['ra_nights'] for r in rs):>10}"
            f"{sum(r['uncovered'] for r in rs):>6}{sum(r['rule_breaks'] for r in rs):>7}"
            f"{last[0]['weekend_balance_gap']:>10.2f}{last[0]['weekday_balance_gap']:>10.2f}{pref:>7.1f}"
            f"{max(r['seconds'] for r in rs):>7.2f}{sum(1 for r in rs if r['all_stages_optimal'] is True):>6}/8")
    say("Need = RAs per weekday/weekend night. Gaps are the highest minus the lowest cumulative balance after April.")
    say("Pref % = share of Preferred nights granted. Optimal = months where every stage was proved optimal.")
    say()
    say("Table 2. Method comparison, all 15 staffs and 8 months (120 staff-months per method)")
    say(f"{'Method':<20}{'Uncovered':>10}{'Rule breaks':>12}{'Avg wkend gap':>14}{'Max wkend gap':>14}"
        f"{'Avg wkday gap':>14}{'Pref %':>8}{'Pref/night':>11}{'Avg s/month':>12}")
    for method in METHODS:
        rs, last = year(method)
        say(f"{method:<20}{sum(r['uncovered'] for r in rs):>10}{sum(r['rule_breaks'] for r in rs):>12}"
            f"{sum(r['weekend_balance_gap'] for r in last) / len(last):>14.2f}"
            f"{max(r['weekend_balance_gap'] for r in last):>14.2f}"
            f"{sum(r['weekday_balance_gap'] for r in last) / len(last):>14.2f}"
            f"{100 * sum(r['preferred_granted'] for r in rs) / sum(r['preferred_marked'] for r in rs):>8.1f}"
            f"{100 * sum(r['preferred_granted'] for r in rs) / sum(r['assigned'] for r in rs):>11.1f}"
            f"{sum(r['seconds'] for r in rs) / len(rs):>12.2f}")
    say("Gaps are averaged over the 15 staffs after April (cumulative balances, in nights). Pref % = share of")
    say("Preferred nights granted; Pref/night = share of all duty nights that were an RA's Preferred nights.")
    say()
    say("Uncovered nights left by the optimizer (each proved unavoidable by stage 1), with the app's diagnosis:")
    for r in all_rows:
        if r["method"] == "optimizer" and r["uncovered_causes"]:
            say(f"  {r['staff']}, {r['month']}: {r['uncovered_causes']}")
    say()
    say("Table 3. Weekend balance gap month by month, averaged over the 15 staffs")
    say(f"{'Month':<10}" + "".join(f"{m:>20}" for m in METHODS))
    for y, mo in MONTHS:
        label = f"{y}-{mo:02d}"
        vals = []
        for method in METHODS:
            rs = [r for r in all_rows if r["method"] == method and r["month"] == label]
            vals.append(sum(r["weekend_balance_gap"] for r in rs) / len(rs))
        say(f"{label:<10}" + "".join(f"{v:>20.2f}" for v in vals))

    (out / "campus_evaluation.txt").write_text("\n".join(OUT) + "\n", encoding="utf-8")
    print(f"\nSaved {out / 'campus_evaluation.csv'} and {out / 'campus_evaluation.txt'}")


if __name__ == "__main__":
    main()
