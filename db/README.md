# Database (Supabase Postgres)

The app keeps staffs, rosters, availability and published schedules in a free Supabase Postgres database, so data
survives restarts and every app instance sees the same data. Without a database it falls back to an in-memory store
(lost on restart), which the tests also use.

## Connection string

The app reads one secret, `DATABASE_URL`: the **Session pooler** connection string from Supabase (project page →
**Connect** → Session pooler). It looks like
`postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres`.

- **Locally:** one line in the `.env` file in the app folder (gitignored): `DATABASE_URL=...`
- **Connect Cloud:** a secret variable named `DATABASE_URL`.

Never commit it, paste it into chat, or print it. Use the Session pooler, not "Direct connection": the direct one is
IPv6-only on the free plan and doesn't work from Connect Cloud.

## Set up (once, or after changing schema.sql or data/campus.json)

```
python db/setup.py
```

It creates the `duty` schema and its tables (`db/schema.sql`), loads the 15 staffs from `data/campus.json`, and
publishes September and October 2026 for Good Counsel Staff's made-up demo RAs. It is safe to run again: it never
deletes or replaces RAs, availability or published months.

## Tables

| Table | Holds |
|---|---|
| `staffs` | The 15 staffs from `data/campus.json`, plus `demo_fill` (fill missing availability with made-up data) |
| `ras` | Each staff's roster. `user_id` is for Phase 3, when an RA claims a name |
| `months` | A staff's month and its target submission date |
| `availability` | Each RA's P / A / U mark for each night |
| `submissions` | Who submitted, when, and the source: `ra`, `grd` or `demo` |
| `schedules` | A published month: roster, coverage and availability as published, uncovered-night diagnosis |
| `assignments` | The published nights, one row per RA per night |
| `balances` | Each RA's cumulative weekday and weekend balance after each published month (carry-forward) |

## Security

- The tables are in their own `duty` schema, which Supabase's web API doesn't serve. Supabase's browser roles (`anon`,
  `authenticated`) have no access to it, and row-level security is on with no policies as a second lock.
- Only the app's server connects, with `DATABASE_URL`. Nothing in the browser talks to the database.
- **No real RA names until Phase 3 adds sign-in.** Until then anyone with the app's URL can see the GRD tab.

## Tests

`python -m pytest -q` runs the store tests in memory, and also against the database when `DATABASE_URL` is set. The
database tests create a throwaway schema (`duty_test_<random>`) and drop it afterwards; they never touch `duty`.
