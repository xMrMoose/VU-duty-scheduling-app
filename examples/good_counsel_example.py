"""Good Counsel Staff (a staff in the East Campus area), October -> November 2026, with the real hall calendar.

Real inputs: the staff size and coverage (6 RAs, 1 RA per weekday night, 2 per weekend night) from data/campus.json,
and the fall break and Thanksgiving closings from data/hall_calendar_2026_27.json. Break nights are left out of the
optimizer. The RA names and availability are synthetic. Diego is planted as Unavailable every open October weekend
night, so November should give Diego extra weekend nights.

The last part asks Groq for the GRD note on November and checks it against the solver's facts.

Run from the "Duty Scheduling App" folder:  python examples/good_counsel_example.py
"""
import json
import random
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from scheduler.catalog import (extra_weekend_nights, load_hall_calendar, month_coverage, month_dates,  # noqa: E402
                               staff_team)
from scheduler.explain import HUMAN_PROMPT, MODEL, SYSTEM_PROMPT, build_facts, write_note  # noqa: E402
from scheduler.ledger import check_rules, format_calendar, format_ledger, month_ledger  # noqa: E402
from scheduler.model import (AVAILABLE, CATEGORIES, PREFERRED, UNAVAILABLE, MonthInput, category,  # noqa: E402
                             solve)

RAS = ["Ana", "Brooke", "Chris", "Diego", "Emma", "Finn"]
OUT = []


def say(text=""):
    print(text)
    OUT.append(text)


def synthetic_availability(dates, rng):
    marks = {}
    for r in RAS:
        for d in dates:
            u = rng.random()
            marks[r, d] = PREFERRED if u < 0.25 else UNAVAILABLE if u >= 0.85 else AVAILABLE
    return marks


def run_month(label, dates, avail, cov, prior_assignments=None, prior_balance=None):
    inp = MonthInput(RAS, dates, avail, cov, prior_assignments=prior_assignments or {},
                     prior_balance=prior_balance or {}, extra_weekend=extra_weekend_nights(hall_cal))
    res = solve(inp)
    led = month_ledger(inp, res["assignments"])
    say("=" * 100)
    say(f"{team['name']} ({team['area']}): {label}")
    say("=" * 100)
    open_nights = sum(1 for d in dates if cov[d] > 0)
    say(f"Open nights: {open_nights} of {len(dates)} (break nights are scheduled separately and left out)")
    say(format_calendar(inp, res["assignments"], "Draft calendar (* = weekend night)"))
    say()
    say(format_ledger(inp, led, "GRD table (balances are cumulative)"))
    problems = check_rules(inp, res["assignments"])
    say("Rule check (independent of the solver): " + ("all rules pass" if not problems else "; ".join(problems)))
    say("Optimizer stages: " + ", ".join(f"{s[0].split(':')[0]}={s[1]}" for s in res["stages"])
        + f"  ({'all OPTIMAL' if all(s[2] == 'OPTIMAL' for s in res['stages']) else 'some not optimal'})")
    say()
    return inp, res, led


team = staff_team("east-good-counsel")
hall_cal = load_hall_calendar()
assert team["staff_size"] == len(RAS)
rng = random.Random(4170)

octo, nov = month_dates(2026, 10), month_dates(2026, 11)
cov_oct, cov_nov = month_coverage(team, octo, hall_cal), month_coverage(team, nov, hall_cal)
avail_oct, avail_nov = synthetic_availability(octo, rng), synthetic_availability(nov, rng)
for d in octo:
    if category(d) == "weekend" and cov_oct[d] > 0:
        avail_oct["Diego", d] = UNAVAILABLE

in_oct, res_oct, led_oct = run_month("October 2026 (fall break Oct 10-17)", octo, avail_oct, cov_oct)
prior_bal = {(r, c): led_oct[r]["balance"][c] for r in RAS for c in CATEGORIES}
in_nov, res_nov, led_nov = run_month("November 2026 (Thanksgiving break Nov 25-28), carry-forward from October",
                                     nov, avail_nov, cov_nov, res_oct["assignments"], prior_bal)

say("=" * 100)
say(f"GenAI: GRD note for November (Groq, model {MODEL})")
say("=" * 100)
facts = build_facts(in_nov, res_nov, led_nov, team=team["name"], month="November 2026")
say("System prompt:")
say(SYSTEM_PROMPT)
say()
say("User message: " + HUMAN_PROMPT.split("\n")[0] + " (facts saved to outputs/good_counsel_nov_facts.json)")
say()
result = write_note(facts)
for i, attempt in enumerate(result["attempts"], 1):
    say(f"Attempt {i} output:")
    say(attempt["note"])
    say("Check against solver facts: " + ("passed" if not attempt["problems"] else "; ".join(attempt["problems"])))
    say()
say("Shown to GRD: " + ("note above" if result["note"] else "GRD table only (note failed the check)"))

out_dir = APP / "outputs"
out_dir.mkdir(exist_ok=True)
(out_dir / "good_counsel_nov_facts.json").write_text(json.dumps(facts, indent=2), encoding="utf-8")
(out_dir / "good_counsel_example_output.txt").write_text("\n".join(OUT) + "\n", encoding="utf-8")
print(f"\nSaved {out_dir / 'good_counsel_example_output.txt'}")
