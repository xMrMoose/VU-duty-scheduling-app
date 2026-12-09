# Duty Scheduling App

Monthly RA duty scheduling for Villanova staff teams. RAs mark each date Preferred, Available or Unavailable. A GRD runs an
OR-Tools model that covers every night, splits weekday and weekend duty fairly within the month and across months, and grants
preferred dates where it can. See [docs/product_definition.md](docs/product_definition.md) for the full rules.

**Next steps and due date:** see [docs/roadmap.md](docs/roadmap.md).

MGT 4170 final project.

## Try it

Live app: https://jkarst-vu-duty-scheduling-app.share.connect.posit.cloud/ . Sign in with the demo GRD or demo RA
in [docs/demo_accounts.md](docs/demo_accounts.md) (made-up RAs only).

### Run it on your own computer (local demo mode, no account needed)

Needs Python 3.11 to 3.13 and git.

1. Get the code:
   ```
   git clone https://github.com/xMrMoose/VU-duty-scheduling-app.git
   cd VU-duty-scheduling-app
   ```
2. Make a virtual environment and install the packages:
   ```
   python -m venv .venv
   .venv\Scripts\activate          # Windows
   source .venv/bin/activate       # macOS or Linux
   pip install -r requirements.txt
   ```
3. Start the app, then open http://localhost:8765 in a browser:
   ```
   shiny run app.py --port 8765
   ```
4. On the sign-in page, under "Local demo mode", click **Demo GRD**, **Demo RA (Ana)** or **Demo admin**. No email
   or password is needed. Sign out to switch roles.
   - **Demo RA (Ana):** mark nights Preferred, Available or Unavailable and submit, then see the published calendar.
   - **Demo GRD:** on Build schedule, pick an area, staff and month on the left, click **Run optimization**, then **Publish**. The
     Fairness so far tab holds the starting point (nights each RA served before the month); Team setup holds the
     roster and invite links.
   - **Demo admin:** makes GRD invite links and manages GRD and RA accounts across staffs.

Local demo mode starts on its own when there is no `.env` file with database or Supabase settings, which a fresh
clone never has. Everything is kept in memory with made-up RAs and is lost when the app stops. The one feature that
doesn't work is **Write AI summary**, which needs a Groq key: put `GROQ_API_KEY=...` in a `.env` file in this
folder to turn it on (that key alone keeps demo mode on).

## Layout

```
app.py                  Shiny for Python app: sign-in, GRD views (build schedule, team setup), RA view
accounts/               sign-in (Supabase Auth), invite and reset links, who may see what
stores/                 data layer: Supabase Postgres (postgres.py) or in memory (memory.py), same behavior
db/                     database tables (schema.sql) and setup script (setup.py); see db/README.md
ui_helpers.py           calendar and availability-grid HTML, page CSS
scheduler/model.py      CP-SAT model: hard rules, staged fairness priorities, uncovered-night diagnosis
scheduler/ledger.py     independent rule checker, fairness ledger, calendar and GRD-table printouts
scheduler/catalog.py    campus catalog and hall calendar -> nightly coverage (break nights left out)
scheduler/explain.py    Groq LLM note for the GRD, plus the check of its numbers, names and pronouns
data/campus.json        areas, buildings, staffs (only the East Campus area's staffs are confirmed so far)
data/hall_calendar_2026_27.json   Residence Life closings (break duty is scheduled outside the optimizer)
examples/               runnable cases (synthetic RA names and availability)
tests/                  verification tests (python -m pytest -q)
outputs/                saved example output
data/private/           real data, ignored by git
```

## Run

```
shiny run app.py --port 8765            # the app, at http://localhost:8765
python examples/sept_oct_example.py      # two-month fairness example, 5 RAs
python examples/good_counsel_example.py  # Good Counsel Staff, Oct -> Nov 2026, real calendar, Groq note
python -m pytest -q                      # also tests the database when DATABASE_URL is set
python db/setup.py                       # one-time database setup (needs DATABASE_URL)
python db/admin.py demo-accounts         # (re)make the demo GRD and RA; writes docs/demo_accounts.md
```

The Groq note needs `GROQ_API_KEY`: a secret on Connect Cloud, or locally a `.env` file in this folder containing
`GROQ_API_KEY=...` (the file is gitignored and never committed).
