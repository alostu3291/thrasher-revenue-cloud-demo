"""SolutionView simulator: a homeowner's job from inspection to final invoice, through the APIs
Thrasher's own quoting tool would call. Every request and response is printed.

    python3 scripts/py/solutionview.py                      # new customer, pause between acts
    python3 scripts/py/solutionview.py --customer "Walker Residence" --no-pause
    python3 scripts/py/solutionview.py --from changeorder --job walker   # resume at an act
"""
import argparse
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import sfapi  # noqa: E402
from sfapi import query  # noqa: E402

JOB_PY = str(Path(__file__).parent / "job.py")
SCOPES = "THR-PIER:10,THR-WTRPRF:1,THR-CONC:1"


def act(title, narration, pause):
    print(f"\n\033[1;35m{'━' * 78}\n  {title}\n{'━' * 78}\033[0m")
    print(f"\033[2m{narration}\033[0m")
    if pause:
        input("\033[2m  [Enter] to run…\033[0m")


def job(name, *args, expect_failure=False):
    p = subprocess.run([sys.executable, JOB_PY, "--job", name, *args])
    if p.returncode != 0 and not expect_failure:
        sys.exit(f"step failed: job.py {' '.join(args)}")
    if p.returncode == 0 and expect_failure:
        sys.exit(f"expected Revenue Cloud to refuse: job.py {' '.join(args)}")


def ensure_customer(name):
    rows = query(f"SELECT Id FROM Account WHERE Name = '{name}'")
    if rows:
        return rows[0]["Id"]
    print("\n\033[1;33m=== SolutionView: new homeowner from the inspection ===\033[0m")
    last = name.split()[0]
    acct = sfapi.create("Account", {
        "Name": name, "BillingStreet": "2210 S 52nd St", "BillingCity": "Omaha", "BillingState": "NE",
        "BillingPostalCode": "68106", "BillingCountry": "United States",
        "ShippingStreet": "2210 S 52nd St", "ShippingCity": "Omaha", "ShippingState": "NE",
        "ShippingPostalCode": "68106", "ShippingCountry": "United States"})
    sfapi.create("Contact", {"AccountId": acct, "FirstName": "Dana", "LastName": last,
                             "Email": f"dana.{last.lower()}@example.com"})
    return acct


ACTS = ["quote", "sign", "deposit", "pay", "workorders", "changeorder", "closeout", "final", "status"]


def main():
    sys.stdout.reconfigure(line_buffering=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--customer", default=None, help="homeowner account name (created if missing)")
    ap.add_argument("--job", default=None, help="job state name (default: derived from the customer)")
    ap.add_argument("--no-pause", dest="pause", action="store_false")
    ap.add_argument("--from", dest="start", choices=ACTS, default="quote")
    args = ap.parse_args()

    customer = args.customer or f"Walker Residence {datetime.now():%m%d-%H%M}"
    name = args.job or re.sub(r"[^a-z0-9]+", "-", customer.lower()).strip("-")
    todo = ACTS[ACTS.index(args.start):]
    print(f"\033[1mSolutionView simulator\033[0m  customer: {customer}  job: {name}  org: {sfapi.ORG}")

    if "quote" in todo:
        ensure_customer(customer)
        act("1. Kitchen-table proposal",
            "The design specialist builds the proposal in SolutionView. One call to Place Sales\n"
            "Transaction prices it in Revenue Cloud and saves the quote. Every line carries the\n"
            "Thrasher 20/80 milestone treatment.\n"
            "First, the guardrail: same-day 5% plus special financing is refused by Revenue Cloud.", args.pause)
        job(name, "quote", "--account", customer, "--scopes", SCOPES, "--financing", expect_failure=True)
        print("\n\033[32m✓ Refused as expected: discounts can't be stacked with special financing.\033[0m")
        job(name, "quote", "--account", customer, "--scopes", SCOPES)
    if "sign" in todo:
        act("2. Customer signs",
            "Signature in SolutionView: the quote is accepted, an order is created and activated.\n"
            "Activation creates one billing schedule and one 20/80 milestone plan per scope.", args.pause)
        job(name, "order")
    if "deposit" in todo:
        act("3. Deposit invoice, same day",
            "The 20% deposit milestones are due on activation, so the deposit invoice goes out now,\n"
            "with one line per work order: deposits are allocated by scope, not lumped.", args.pause)
        job(name, "invoice")
    if "pay" in todo:
        act("4. Deposit collected in the field",
            "The specialist takes a check at the table. The payment is recorded and applied to the\n"
            "deposit lines.", args.pause)
        job(name, "pay", "--method", "Check")
    if "workorders" in todo:
        act("5. Production scheduled",
            "One work order per scope, each tied to its order product, so each crew's closeout\n"
            "can release only its own 80%.", args.pause)
        job(name, "workorders")
    if "changeorder" in todo:
        act("6. Change order on site",
            "The crew needs 3 fewer piers. SolutionView amends the pier asset: a new quote, order\n"
            "and negative milestone plan. Nothing is invoiced yet; the credit nets against the\n"
            "pier completion invoice.", args.pause)
        job(name, "changeorder", "--sku", "THR-PIER", "--qty", "-3")
    if "closeout" in todo:
        act("7. Pier crew closes out",
            "The foreman completes the pier work order. That marks the pier completion milestone\n"
            "accomplished. Waterproofing and concrete stay unbilled until their crews finish.", args.pause)
        job(name, "closeout", "--sku", "THR-PIER")
    if "final" in todo:
        act("8. Completion invoice",
            "Billing invoices what is ready: the revised pier completion, with the change-order\n"
            "credit applied. No stale invoice to void and rebill.", args.pause)
        job(name, "invoice")
    if "status" in todo:
        act("9. Where the job stands", "Balance by work order, as the portal and CFO cockpit see it.", args.pause)
        job(name, "status")
    print(f"\n\033[1;32mDone.\033[0m Open the CFO Cockpit tab or the customer view for {customer}.")


if __name__ == "__main__":
    main()
