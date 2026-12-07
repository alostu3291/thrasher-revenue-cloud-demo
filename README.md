# Thrasher Revenue Cloud demo (private)

Customer-specific demo content, kept out of the public `rlm-base-dev-3` repo. It is built on top
of an existing Revenue Cloud org (sf alias `thrasher`). The run of show is in
[docs/demo-script.md](docs/demo-script.md).

## Build order (already applied to the org)

1. `scripts/apex/01_billing.apex`: the 20/80 milestone treatment and billing policy.
2. `scripts/apex/02_catalog.apex`: products, prices and the Henderson Residence customer.
3. `sf project deploy start -d force-app`: fields, validation rules, Apex, LWCs, the portal
   site, permission sets, the platform event and the settings below.
4. `scripts/apex/03_portfolio_accounts.apex` and `python3 scripts/py/seed_portfolio.py`: eight
   backdated jobs for the CFO Cockpit.
5. Henderson's own job is driven through `scripts/py/job.py`: quote, order, invoice, pay,
   workorders, changeorder, closeout, invoice.
6. `scripts/apex/04_portal_user_role.apex`, then `05_portal_user.apex`, then assign
   `BillingAdvancedExpCloudUserPsl`, `BillingExperienceCloudUser` and `Thrasher_Portal` to
   the portal user.
7. `scripts/apex/06_dso_history.apex` (12 weeks of mocked DSO history, then a real capture of
   this week), then schedule the weekly capture once:
   `System.debug(ThrasherDsoSnapshotJob.scheduleWeekly());` (Mondays 6:00 AM, org time).

## Org changes outside this folder's metadata

- The admin user's time zone is America/Chicago, and its role is CEO (a portal account owner
  needs a role).
- Billing settings: payments apply at line level (`enableTransactionsApplicationToInvoices` off).
- The Billing Portal network is Live, with Customer Community Plus as a member profile.

## Scripts

| Script | Purpose |
|---|---|
| `scripts/py/console.py` | Local web console (http://localhost:8765): one step at a time, editable request, Submit, response and record links |
| `scripts/py/solutionview.py` | Guided live run as Thrasher's quoting tool, with every API call shown |
| `scripts/py/job.py` | One lifecycle step for a named job; `status` shows the balance by work order |
| `scripts/py/reset_demo.py` | Undo portal payments and refresh portal snapshots |
| `scripts/py/seed_portfolio.py` | Recreate the backdated portfolio (new orgs only) |
