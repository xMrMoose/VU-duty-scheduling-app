# Demo accounts

Made 2026-12-07. Sign in at https://jkarst-vu-duty-scheduling-app.share.connect.posit.cloud/

These accounts are public on purpose, so anyone grading or trying the app can sign in. They reach only Demo Hall Staff in the Demo Campus area, which is made up, with made-up RAs. Real staffs never appear in them. Anyone using them can change the demo data; `python db/admin.py demo-accounts` resets both accounts with new passwords (then commit this file).

| Role | Email | Password | Sees |
|---|---|---|---|
| GRD | grd.demo@example.com | 2s0iv9jBE6KhsjjJ | Demo Hall Staff, Demo Campus (made-up RAs) |
| RA | ra.demo@example.com | lMErE4bux2YgWQE1 | Ana, Demo Hall Staff (made-up) |

The GRD can run the optimizer, publish, write the AI summary, and use Team setup (roster, invite link, reset links). The RA marks availability and sees the published calendar.
