# Thrasher demo: run of show

About 30 minutes. Org alias `thrasher` (sf CLI). All commands run from this folder.

## Before the call

1. `python3 scripts/py/reset_demo.py --apply` undoes any portal Pay Now from a rehearsal.
2. Open these tabs, signed in as the admin:
   - **CFO Cockpit** (app launcher → "CFO Cockpit").
   - **My Project (Customer View)**, which shows Henderson as an internal preview.
   - The Mark Henderson contact, then **Log in to Experience as User** → Billing Portal.
     That is the real customer login, at `https://trailsignup-7228fe0f137932.my.site.com/billing`.
3. A terminal, wide, in this folder, for the SolutionView simulator.

## 1. The CFO's problem (5 min): CFO Cockpit

- **Open AR, DSO, past due, carrying cost.** These are the numbers they track by hand today.
- **DSO over time.** Weekly snapshots: 82 days twelve weeks ago, about 60 now. The markers tie
  each drop to a change (milestone billing, portal Pay Now, automated completion invoices), and
  the tiles turn the drop into cash released. Hollow points are mocked history; the solid point
  is this week's real capture. Say so if asked. "Capture this week" recomputes it live.
- **Where the money is.** Past due, current, ready to bill, and *awaiting closeout*. The grey
  bar is not AR: no invoice exists until the crew closes the job, so it can't be chased
  (pain point B4: AR visibility).
- **Aging and past-due customers.** Click a customer to open the account.
- **The DSO lever.** Set company AR to $5M and their DSO. Each day cut releases cash; at 10
  days that is the headline number. This is the business case.

## 2. The quote, from their own tool (8 min): terminal

```bash
python3 scripts/py/solutionview.py
```

It pauses before each act; narrate, then press Enter. Every API request and response is on
screen, so this is what SolutionView would call.

1. **Guardrail.** Same-day 5% with special financing is refused by Revenue Cloud, not by
   SolutionView (Q1/Q2: discount stacking).
2. **Place Sales Transaction.** One call prices and saves the quote. Each line carries the
   Thrasher 20/80 milestone treatment.
3. **Sign → order → activate.** One 20/80 milestone plan per scope.
4. **Deposit invoice.** One line per work order: deposits allocated per scope (B1).
5. **Check at the table.** A field payment is recorded and applied (B6).
6. **Work orders**, one per scope.
7. **Change order: three fewer piers.** An asset amendment creates a negative milestone plan.
   Nothing is voided or rebilled (B2/B3).
8. **Pier crew closes out.** The completion milestone is released for that scope only.
9. **Completion invoice.** The revised pier completion, with the change-order credit applied.

To jump ahead if time is short, use `--from changeorder --job <job name printed at start>`.

## 3. The homeowner (7 min): Billing Portal as Mark Henderson

Henderson is the same job, already further along.

- **Stage stepper:** Signed → Deposit Paid → **Installation** → Final Invoice → Paid in Full.
- **Tiles:** project total, paid, **due now $6,887.50**, and due at completion.
- **Scope cards:**
  - Piers: work complete, the change order shown, completion invoiced net of the credit.
  - Waterproofing and concrete: "Due at completion", not yet billed.
- **Pay now** on DOC-000000003, then **Pay**. The toast confirms, the balance drops, and the
  payment appears. The CFO Cockpit's AR drops on refresh (DSO).

## 4. Close (3 min)

The quote was priced, governed and billed in Revenue Cloud through APIs from their own tool. Each
crew's closeout bills its own 80%. Change orders net automatically. The customer and the CFO
see the same numbers.

## Known limits on this org

- **Promotions:** quote-side promotions need Revenue Insights and Data Cloud, which this org
  lacks. The same-day discount is governed by validation rules instead.
- **No card gateway.** Pay Now records an externally processed card payment and applies it
  through `ConnectApi.PaymentsBilling.applyPaymentLine`; Payment Sheet with a real gateway
  replaces it.
- **The portal shows a snapshot.** Customer Community Plus licenses can't read orders, billing
  schedules or payments. The portal reads a snapshot that an internal user refreshes on every
  page load and payment, a second or two behind ("Updating…").
