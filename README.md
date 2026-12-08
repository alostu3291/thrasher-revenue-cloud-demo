# Thrasher Revenue Cloud demo

## Notes

- This was built for a Thrasher Foundation Repair (Omaha) Salesforce Revenue Cloud demo:
  project quoting, 20/80 milestone billing, change orders, a homeowner billing portal and a CFO
  cockpit with DSO over time.
- It adds a custom, Postman-like experience for pushing the demo remotely.
  `scripts/py/console.py` is a local web page (http://localhost:8765) that walks one job through
  the Revenue Cloud APIs step by step. Each step shows the request Thrasher's own systems would
  send, which you can edit, then Submit sends it and shows the response with links to the
  records. `scripts/py/solutionview.py` is the same story as a guided terminal run.
- It is a demo, not a product. It was built against one specific org, so record IDs, the org
  alias (`thrasher`), usernames and URLs in this repo are that org's. Market uplifts, pier tiers
  and customers are placeholders.
- It sits on top of an org built with the Revenue Cloud Base Foundations project
  (`rlm-base-dev-3`), and some steps call that project's helper scripts.

## About

This is the customer-specific demo content, kept out of the `rlm-base-dev-3` repo. It is built on
top of an existing Revenue Cloud org (sf alias `thrasher`). The run of show is in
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
8. Pier slab and regional pricing, one price book (public-repo tools under
   `rlm-base-dev-3/scripts/`):
   1. `scripts/apex/07_regional_pricing.apex`: the region uplift rows and the Ramirez
      Residence (Kansas City) customer. The Service Region formula on Account maps the job's
      ZIP to a market; Quote and Order read it from the account.
   2. `context_service/definition/apply_context_plan.py` with `pricing/context_plan.json`:
      the `ThrasherServiceRegion__c` tag on the sales transaction, for both quotes and orders.
   3. `decision_tables/create_decision_table.py` with `pricing/regional_uplift_table.json`,
      then activate and refresh it, and map it in `NGPDefaultRecipe` as a
      `PriceAdjustmentMatrix` (a `PricingRecipeTableMapping` record).
   4. `scripts/apex/08_pier_slab.apex`: the "Thrasher Pier Slab Pricing" schedule and its
      Helical Pier tiers, then refresh `Tiered_Adjustment_Tier_Decision_Table`.
   5. `python3 pricing/build_procedure.py pricing/RLM_DefaultPricingProcedure.export.json
      pricing/Thrasher_Pricing_Procedure.json`, then `expression_sets/import_expression_set.py`
      with it. The input is an export of `RLM_DefaultPricingProcedure` (`--for-import --with-labels`).
      Org ids the builder needs are in `pricing/org_ids.json`.
   6. Revenue Settings → Set Up Salesforce Pricing → `Thrasher Pricing Procedure` (Setup UI
      only). To roll back, set it to `RLM Revenue Management Default Pricing Procedure`.
   7. `python3 scripts/py/verify_pricing.py --order` checks the saved prices on real quotes
      and an order, and deletes them.
9. `scripts/apex/09_catalog_categories.apex`: the "Thrasher Home Services" sales catalog, with
   one category per product Family (Foundation Repair, Basement Waterproofing, Concrete
   Lifting, Care Club), and each Thrasher product assigned to its family's category. Then
   rebuild the catalog search index: `POST connect/pcm/index/deploy` with
   `{"snapshot":{"activationType":"IMMEDIATE"},"buildType":"FULL"}`, the same call as the Build
   Catalog Index component. Quotes can't browse the catalog until the build finishes.

## Org changes outside this folder's metadata

- The admin user's time zone is America/Chicago, and its role is CEO (a portal account owner
  needs a role).
- Billing settings: payments apply at line level (`enableTransactionsApplicationToInvoices` off).
- The Billing Portal network is Live, with Customer Community Plus as a member profile.
- Revenue Settings prices quotes and orders with `Thrasher Pricing Procedure`, a copy of
  `RLM_DefaultPricingProcedure` with two groups added. The original is unchanged.
  - **Regional uplift**, after list price: a Price Adjustment Matrix on the
    `Thrasher_Regional_Uplift` table, keyed on the record's Service Region.
  - **Pier slab pricing**, after the standard volume discount and before manual discounts: a
    Tier Discount on Helical Pier lines.
- `Price_Book_Entry_Decision_Table_v2` was refreshed after the Thrasher price book entries were
  added. Refresh it again whenever a price book entry changes.

## Scripts

| Script | Purpose |
|---|---|
| `scripts/py/console.py` | Local web console (http://localhost:8765): one step at a time, editable request, Submit, response and record links |
| `scripts/py/solutionview.py` | Guided live run as Thrasher's quoting tool, with every API call shown |
| `scripts/py/job.py` | One lifecycle step for a named job; `status` shows the balance by work order |
| `scripts/py/reset_demo.py` | Undo portal payments and refresh portal snapshots |
| `scripts/py/seed_portfolio.py` | Recreate the backdated portfolio (new orgs only) |
| `scripts/py/verify_pricing.py` | Price Omaha and Kansas City quotes at 6, 10 and 15 piers and check them against the slab and uplift maths (`--keep` to leave them for a walkthrough) |
| `scripts/py/build_template_metadata.py` | Write the DocGen template metadata (`documentTemplates/`, with token lists) from `docgen/*.docx`. Deploy that metadata; templates created through the REST API have no token list and can't generate |
| `scripts/py/generate_all_pdfs.py` | Generate a Thrasher PDF for every quote and every posted invoice, attached to the record (`--download` saves copies to `docgen/out/all/`) |
| `pricing/build_procedure.py` | Generate the Thrasher pricing procedure from an export of the default one |
