"""Put the demo back where the script starts: undo payments taken through the portal's Pay Now
and refresh every customer's portal snapshot.

    python3 scripts/py/reset_demo.py            # show what would change
    python3 scripts/py/reset_demo.py --apply

Portal payments are unapplied (the invoices reopen) and marked Canceled, so rule-based
application can't pick them up again. Jobs run live in the SolutionView simulator are left
alone: each run uses a new customer.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import sfapi  # noqa: E402
from sfapi import SfError, apex, query, rest  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    payments = query("SELECT Id, PaymentNumber, Amount, Account.Name, AccountId FROM Payment "
                     "WHERE GatewayRefNumber LIKE 'PORTAL-%' AND Status = 'Processed'")
    if not payments:
        print("No portal payments to undo.")
    for p in payments:
        rows = query("SELECT Id, Amount FROM PaymentLineInvoiceLine "
                     f"WHERE PaymentId = '{p['Id']}' AND Type = 'Applied'")
        print(f"{p['PaymentNumber']}  {p['Account']['Name']:<22} {p['Amount']:>10,.2f}  "
              f"{len(rows)} application(s)")
        if not args.apply:
            continue
        for r in rows:
            try:
                rest(f"/commerce/billing/payments/{p['Id']}/paymentlines/{r['Id']}/actions/unapply", "POST",
                     {"comments": "Demo reset"}, quiet=True)
            except SfError as e:
                # A row unapplied earlier answers 400 and writes nothing.
                if "INVALID_FIELD_FOR_INSERT_UPDATE" not in str(e):
                    raise
        sfapi.update("Payment", p["Id"], {"Status": "Canceled", "Comments": "Demo reset: portal payment undone"},
                     quiet=True)

    if not args.apply:
        print("\nDry run. Rerun with --apply.")
        return
    apex("""
for (Thrasher_Project_Snapshot__c s : [SELECT Account__c FROM Thrasher_Project_Snapshot__c]) {
    EventBus.publish(new Thrasher_Portal_Request__e(Account_Id__c = s.Account__c, Action__c = 'Refresh',
        Request_Id__c = 'reset-' + String.valueOf(System.now().getTime())));
}
Id hend = [SELECT Id FROM Account WHERE Name = 'Henderson Residence'].Id;
EventBus.publish(new Thrasher_Portal_Request__e(Account_Id__c = hend, Action__c = 'Refresh', Request_Id__c = 'reset-h'));
""")
    henderson = query("SELECT DocumentNumber, Balance FROM Invoice WHERE BillingAccount.Name = 'Henderson Residence' "
                      "AND Status = 'Posted' AND Balance > 0")
    print("\nHenderson open invoices: " + ", ".join(f"{i['DocumentNumber']} {i['Balance']:,.2f}" for i in henderson))
    print("Portal snapshots refresh within a few seconds.")


if __name__ == "__main__":
    main()
