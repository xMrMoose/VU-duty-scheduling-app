# Roadmap: finishing the app

**Final due date: Tuesday, December 8, 2026, 11:59 pm.** Written Sunday, Dec 6, which leaves about two and a half days.
The full rules are in [product_definition.md](product_definition.md). Check items off here as they're done.

## Ground rules

- **Keep a working app online at all times.** We deploy the current version first (Phase 1), so even if a later phase isn't
  finished there is something to demo. Merge to `main` only when the app still runs and `python -m pytest -q` passes.
- **Nothing identifying goes in this repo.** It is public. Real RA names, emails, rosters, schedules and anything about a
  real GRD's schedule stay in `data/private/`, which is gitignored. Staff, hall and area names are fine.
- **Keys go only in `.env` locally, in Connect Cloud secret variables, or in GitHub repository secrets.** Never
  commit a key.
- Work on a branch per phase, then open a pull request and get a quick review from one teammate before merging.

## Where things stand

Already working: the OR-Tools model with every rule and priority, the rule checker and fairness ledger with tests, the Groq
summary with its checks, the campus catalog and hall calendar, and a local Shiny app running on made-up data
(`demo_store.py`).

## Schedule

| When | Phases | Result by the end |
|---|---|---|
| Sun Dec 6 (tonight) | 0, 1, start 2 | Everyone runs the app locally; the current app is live on Connect Cloud; Supabase project exists |
| Mon Dec 7 | 2, 3, 4 (in parallel) | Data saved in Supabase; sign-in through invite links; lock and re-run working |
| Tue Dec 8, by 6 pm | 5, 6 | Edits after publishing; final deploy; full demo run on the live URL |
| Tue Dec 8, 6 pm to 11:59 pm | 7 | Report and demo finished; bug fixes only, no new features |

## Phase 0: Team setup (Sun)

- [ ] Accept the GitHub invite, clone the repo
- [ ] `pip install -r requirements.txt pytest`, then check that `python -m pytest -q` passes and `shiny run app.py` opens
- [ ] Add a `.env` file in the project folder with `GROQ_API_KEY=...` (for the AI summary)
- [ ] Ask the GRD for any remaining inputs: when regular duty starts at move-in, and which nights need extra coverage
      (if no answer by Monday, leave them out and note it in the report)
## Phase 1: Deploy the current app first (Sun) ✅ done Dec 6

Live app: https://jkarst-vu-duty-scheduling-app.share.connect.posit.cloud

- [x] Deploy this repo to Posit Connect Cloud (free plan, from the public GitHub repo)
- [x] Add `GROQ_API_KEY` as a secret variable
- [x] Confirm the live URL works: the optimizer, the Groq summary (its check passes) and the RA form all work
- [ ] Check it on a phone, and post the link in the group chat

## Phase 2: Database on Supabase (Sun to Mon morning), critical path ✅ done Dec 6

Setup and table reference: [db/README.md](../db/README.md).

- [x] Create the Supabase project. `DATABASE_URL` (Session pooler connection string) is in the local `.env`
- [x] Tables in a private `duty` schema, each with a team ID: staffs, RAs (roster), months, availability, submissions,
      published schedules, assignments, balances. Row-level security on; Supabase's web API roles have no access
      (invite tokens are added in Phase 3)
- [x] Load `data/campus.json` (`python db/setup.py`). The hall calendar stays a file in the repo (public, changes once
      a year)
- [x] Data layer in `stores/`: Postgres when `DATABASE_URL` is set, otherwise in memory; `app.py` uses it everywhere
- [x] Carry-forward balances read from published schedules in the database
- [x] `psycopg`, `psycopg-pool` and `tzdata` in `requirements.txt`
- [x] Tests: 22 pass against memory and the database, including "a failed publish saves nothing"; data survives an
      app restart
- [x] Add `DATABASE_URL` as a Connect Cloud secret variable, merge to `main`, and confirm the live app uses the database

## Phase 3: Sign-in and invite links (Mon), needs Phase 2 ✅ done Dec 6

Setup and security notes: [db/README.md](../db/README.md). Demo accounts for the report and the class:
[demo_accounts.md](demo_accounts.md) (public on purpose; made-up staffs only).

- [x] Supabase email and password sign-in, with public sign-up turned off
- [x] GRD (Team setup tab): edit the roster and make an invite link. Only a hash of the token is stored; the link
      expires after 14 days and can be turned off or replaced
- [x] RA: open `?join=<token>`, pick their name, enter email and password. The account is created already confirmed
      through the admin API, so no email is sent. Each name can be claimed once
- [x] GRD sees who claimed each name and can remove someone (with a confirmation step)
- [x] Role checks in server code: a GRD reaches only their own staffs; an RA sees only their own submission and the
      published calendar; a removed account is signed out on its next save
- [x] GRD accounts for the pilot: single-use invite links made by script (`python db/admin.py grd-invite STAFF_ID`)
- [x] The GRD's one-time password reset link (24 hours)
- [x] Tests: 47 pass (accounts and links against memory and the database, plus a real Supabase Auth round trip)
- [x] Add `SUPABASE_URL` and `SUPABASE_SECRET_KEY` as Connect Cloud secrets, merge to `main`; the live app shows the
      sign-in screen and rejects bad links

## Phase 4: Lock and re-run (Mon) ✅ done Dec 6

- [x] Model: take locked assignments (fixed on) and blocked RA-dates (fixed off), then re-optimize the rest.
      `check_locks()` explains any lock that breaks a hard rule (back-to-back, more than 3 a week, more than the night
      needs, Unavailable, locked and blocked) before solving
- [x] Tests: locks are kept, blocks are respected, and rules still hold; conflicting locks are explained; any lock set
      the check accepts always solves (randomized test). 57 pass
- [x] App: click a name on the draft calendar (or use the form under it) to lock or block, then **Run optimization**
      again. Publishing is refused until lock changes have been run
- [x] Track submissions against a target date (late and overdue are flagged; late is fine); the GRD can enter
      availability for an RA (saved as entered by the GRD); RAs see the due date
- [x] Collect the staff size (number of RAs) for the 12 staffs that didn't have one: all 15 staffs now have a size
      (151 RAs in total), plus the RA count per building. Sizes only, no RA names
- [x] Enter those sizes in `data/campus.json` (`staff_size`) and in the Supabase staffs table. Every staff solves with
      every night covered at its real size

- [x] Added Dec 6: **Fairness so far** tab. The GRD enters the weekday and weekend nights each RA has worked before the
      month (for a staff that starts using the app in January or February, or to correct the running totals). Each RA
      starts at their nights minus the staff average; this replaces carry-forward for that month. The form is prefilled
      with the running totals from published months, and previews the balances before saving

## Phase 5: Edits after publishing ✅ done Dec 6

- [x] The GRD edits or swaps assignments on the published calendar: click a night, choose who is on duty, Apply (a swap
      is two nights). Changes are held until **Save changes**, and the calendar, fairness table and rule check show the
      edited version first
- [x] Every edit is checked with `scheduler/ledger.py` (including the start of next month if it's published); the app
      warns when a rule breaks but still lets the GRD save. Each save goes in the month's edit history (who, when,
      what changed, an optional note, and any rule it broke)
- [x] Fairness balances are recalculated from the edited calendar, and so are the saved balances of later published
      months that carry forward from it (republishing a month does the same, which fixes the old carry-forward gap)
- [x] Tests: edits save and carry forward, rule breaks are recorded not refused, bad edits save nothing,
      republishing recalculates later months. 67 pass

## Phase 6: Final deploy (Mon)

- [x] Add a GitHub Actions job that queries Supabase every few days so the free project doesn't pause
      (`.github/workflows/keepalive.yml`, with the `DATABASE_URL` repository secret; first run passed Dec 6)
- [x] Redeploy, with the Supabase secrets set on Connect Cloud, and check that the live app is running the latest version
      (Connect Cloud redeploys on every push to `main`; checked Dec 6 that the live page has the Phase 5 code)
- [x] Added Dec 6: **Admin account and GRD sign-up.** The admin (made once with `python db/admin.py admin EMAIL`, which
      writes a one-time set-password link to `data/private/`) gets an Admin tab: make single-use GRD invite links, turn
      them off, see each GRD's name and staff, move a GRD to another staff, or remove a GRD. A GRD opens the link, picks
      their area and then the staff they're in charge of, and creates their account with their name, email and
      password. 73 tests pass
- [ ] Check the live URL by hand: sign in with the demo accounts in [demo_accounts.md](demo_accounts.md) and click through

## Phase 7: Live run (a separate session, by Tue 6 pm)

- [ ] Full run on the live URL, with the three of us as RAs (made-up names, not real RAs): join through the link, submit
      availability, then as GRD run, lock, re-run, write the AI summary, publish and edit
- [ ] Record the numbers for the report: every night covered, balance gaps, preferred nights granted, and how long the GRD
      steps took compared with 30 to 60 minutes by hand

## Phase 8: Report and presentation (Tue evening)

- [ ] Update the README and the product definition's build status
- [ ] Final report and demo: the problem, the model and its priorities, the GenAI check, the comparison with a hand-made
      schedule (use only the summary numbers in the report, never the private data), and the pilot results
- [ ] Final check that nothing private is in the repo before submitting

## Cut for time (future work, mention in the report)

- A live month with Good Counsel's real RAs. The Phase 7 live run stands in for it.
- Yearly reset of balances
- Bringing other staffs' GRDs and RAs onto the app (their staff data is loaded in Phase 2; this is onboarding the people)
- An admin screen
- RA-initiated swap requests and notifications

## Suggested split

| Person | Owns |
|---|---|
| A | Phases 2 and 3 (database, then sign-in): the critical path |
| B | Phase 4 (lock and re-run in the model and app, plus the staff sizes), then Phase 5 |
| C | Phases 1 and 6 (deploy, secrets, keep-alive job), Phase 7 (live run), missing inputs, and the report |

Add your names in the table when you claim a part.
