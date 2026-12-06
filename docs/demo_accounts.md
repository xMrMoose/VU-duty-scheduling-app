# Demo accounts

Made 2026-12-06. Sign in at https://jkarst-vu-duty-scheduling-app.share.connect.posit.cloud/

These accounts are public on purpose, so anyone grading or trying the app can sign in. They reach only staffs with made-up RAs. Anyone using them can change the demo data; `python db/admin.py demo-accounts` resets both accounts with new passwords (then commit this file).

| Role | Email | Password | Sees |
|---|---|---|---|
| GRD | grd.demo@example.com | W8Azhk7PB2DvwJV6 | All 15 demo staffs (made-up RAs) |
| RA | ra.demo@example.com | JbWsgP5coGhrBkEg | Ana, Good Counsel Staff (made-up) |

The GRD can run the optimizer, publish, write the AI summary, and use Team setup (roster, invite link, reset links). The RA marks availability and sees the published calendar.
