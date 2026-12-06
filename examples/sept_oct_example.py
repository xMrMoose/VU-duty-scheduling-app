"""Two-month fairness example: 5 hypothetical RAs, 1 RA on duty per night, September -> October 2026.

The availability is synthetic: seeded random marks plus two planted situations.
  - Dev is Unavailable every September weekend night, so Dev owes weekend nights in October.
  - Ben marks every October Saturday Preferred. Fairness should cap how many Ben gets.
Part 3 adds two nights that cannot be covered, to show how the diagnosis separates the two causes.

Run from the "Duty Scheduling App" folder:  python examples/sept_oct_example.py
"""
import calendar
import random
import sys
from datetime import date
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from scheduler.ledger import check_rules, format_calendar, format_ledger, month_ledger  # noqa: E402
from scheduler.model import (AVAILABLE, CATEGORIES, PREFERRED, UNAVAILABLE, MonthInput, category,  # noqa: E402
                             monthly_limit, solve)

RAS = ["Ava", "Ben", "Cara", "Dev", "Eli"]
SEED = 4170
OUT = []


def say(text=""):
    print(text)
    OUT.append(text)


def month_dates(year, month):
    return [date(year, month, d) for d in range(1, calendar.monthrange(year, month)[1] + 1)]


def synthetic_availability(dates, rng):
    marks = {}
    for r in RAS:
        for d in dates:
            u = rng.random()
            marks[r, d] = PREFERRED if u < 0.25 else UNAVAILABLE if u >= 0.88 else AVAILABLE
    return marks


def show_stages(result):
    say("Optimizer stages (each is fixed before the next):")
    for label, value, status in result["stages"]:
        say(f"  {label:<55} {value:>6}  {status}")


def show_checks(inp, result):
    problems = check_rules(inp, result["assignments"])
    say("Rule check (independent of the solver): " + ("all rules pass" if not problems else ""))
    for p in problems:
        say(f"  - {p}")


rng = random.Random(SEED)
sept, octo = month_dates(2026, 9), month_dates(2026, 10)
avail_sept = synthetic_availability(sept, rng)
avail_oct = synthetic_availability(octo, rng)
for d in sept:
    if category(d) == "weekend":
        avail_sept["Dev", d] = UNAVAILABLE
for d in octo:
    if d.weekday() == 5:
        avail_oct["Ben", d] = PREFERRED
cov_sept = {d: 1 for d in sept}
cov_oct = {d: 1 for d in octo}

say("=" * 100)
say("PART 1  SEPTEMBER 2026 (first month: no history)")
say("=" * 100)
in_sept = MonthInput(RAS, sept, avail_sept, cov_sept)
res_sept = solve(in_sept)
led_sept = month_ledger(in_sept, res_sept["assignments"])
say(format_calendar(in_sept, res_sept["assignments"], "Draft calendar (* = weekend night)"))
say()
say(format_ledger(in_sept, led_sept, "GRD table, September"))
say()
show_checks(in_sept, res_sept)
show_stages(res_sept)

prior_bal = {(r, c): led_sept[r]["balance"][c] for r in RAS for c in CATEGORIES}

say()
say("=" * 100)
say("PART 2  OCTOBER 2026 with carry-forward from September")
say("=" * 100)
in_oct = MonthInput(RAS, octo, avail_oct, cov_oct, prior_assignments=res_sept["assignments"], prior_balance=prior_bal)
res_oct = solve(in_oct)
led_oct = month_ledger(in_oct, res_oct["assignments"])
say(format_calendar(in_oct, res_oct["assignments"], "Draft calendar (* = weekend night)"))
say()
say(format_ledger(in_oct, led_oct, "GRD table, October (balances are cumulative since September)"))
say()
show_checks(in_oct, res_oct)
show_stages(res_oct)

say()
say("Month boundary: the week of Sun Sep 27 - Sat Oct 3 spans both months")
for d in [date(2026, 9, k) for k in range(27, 31)] + [date(2026, 10, k) for k in range(1, 4)]:
    rs = (res_sept if d.month == 9 else res_oct)["assignments"][d]
    say(f"  {d:%a %b %d}: {', '.join(rs)}")

sat_pref = [d for d in octo if d.weekday() == 5]
ben_sat = [d for d in sat_pref if "Ben" in res_oct["assignments"][d]]
say()
say(f"Ben marked all {len(sat_pref)} October Saturdays Preferred and got {len(ben_sat)} "
    f"({', '.join(f'{d:%b %d}' for d in ben_sat) or 'none'}).")
lo, hi = monthly_limit(res_oct["share"]["weekend"])
ben_wkend = [d for d in octo if category(d) == "weekend" and "Ben" in res_oct["assignments"][d]]
say("Ben's October weekend nights: " + ", ".join(f"{d:%a %b %d} ({avail_oct['Ben', d]})" for d in ben_wkend)
    + f"  [P = Preferred; monthly limit {lo}-{hi}; Ben started October at {prior_bal['Ben', 'weekend']:+.2f}]")

say()
say("=" * 100)
say("COMPARISON  October weekend nights with and without carry-forward")
say("=" * 100)
in_oct_flat = MonthInput(RAS, octo, avail_oct, cov_oct, prior_assignments=res_sept["assignments"],
                         prior_balance=prior_bal, use_history=False)
res_flat = solve(in_oct_flat)
led_flat = month_ledger(in_oct_flat, res_flat["assignments"])
say(f"{'RA':<6}{'Sep wkend':>10}{'Oct: this month only':>22}{'Oct: carry-forward':>20}")
for r in RAS:
    say(f"{r:<6}{led_sept[r]['count']['weekend']:>10}{led_flat[r]['count']['weekend']:>22}"
        f"{led_oct[r]['count']['weekend']:>20}")
for name, led in (("this month only", led_flat), ("carry-forward", led_oct)):
    vals = [led[r]["balance"]["weekend"] for r in RAS]
    say(f"Cumulative weekend balance gap after October, {name}: {max(vals) - min(vals):.2f}")
show_checks(in_oct_flat, res_flat)

say()
say("Two-month totals (carry-forward):")
say(f"{'RA':<6}{'Weekday':>8}{'Weekend':>8}{'Total':>6}")
for r in RAS:
    wd = led_sept[r]["count"]["weekday"] + led_oct[r]["count"]["weekday"]
    we = led_sept[r]["count"]["weekend"] + led_oct[r]["count"]["weekend"]
    say(f"{r:<6}{wd:>8}{we:>8}{wd + we:>6}")

say()
say("=" * 100)
say("PART 3  When October cannot be fully covered")
say("=" * 100)
avail_bad = dict(avail_oct)
cov_bad = dict(cov_oct)
cov_bad[date(2026, 10, 31)] = 2          # Halloween needs 2 RAs, but only Ava is available
for r in RAS:
    if r != "Ava":
        avail_bad[r, date(2026, 10, 31)] = UNAVAILABLE
avail_bad["Ava", date(2026, 10, 31)] = AVAILABLE
cov_bad[date(2026, 10, 16)] = 2          # Fri Oct 16 needs 2 and only Ben and Cara are available both nights
for d in (date(2026, 10, 16), date(2026, 10, 17)):
    for r in RAS:
        avail_bad[r, d] = AVAILABLE if r in ("Ben", "Cara") else UNAVAILABLE
say("Setup: Oct 31 needs 2 RAs (only Ava available). Oct 16 needs 2 and Oct 17 needs 1, "
    "with only Ben and Cara available on both nights.")
in_bad = MonthInput(RAS, octo, avail_bad, cov_bad, prior_assignments=res_sept["assignments"], prior_balance=prior_bal)
res_bad = solve(in_bad)
say(f"Uncovered RA-nights in the best possible draft: {sum(res_bad['uncovered'].values())}")
for issue in res_bad["diagnosis"]:
    say(f"  {issue['date']:%a %b %d}  {issue['type'].upper()}: {issue['reason']}. "
        f"Assigned: {', '.join(issue['assigned']) or 'nobody'}.")
    for r, why in issue.get("blocked_by", {}).items():
        say(f"      {r}: {'; '.join(why)}")

out_dir = APP / "outputs"
out_dir.mkdir(exist_ok=True)
(out_dir / "sept_oct_example_output.txt").write_text("\n".join(OUT) + "\n", encoding="utf-8")
print(f"\nSaved {out_dir / 'sept_oct_example_output.txt'}")
