#!/usr/bin/env python3
"""Thrasher job lifecycle, driven through the same Revenue Cloud APIs SolutionView would call.

    python scripts/py/job.py quote [--no-same-day] [--financing]
    python scripts/py/job.py order          # accept quote -> order -> activate
    python scripts/py/job.py invoice        # invoice whatever is Ready for Invoicing
    python scripts/py/job.py pay --amount 5225 [--method Check]
    python scripts/py/job.py status

State for the current job is kept in runs/state.json.
"""
import argparse
import html
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).parent))
import sfapi  # noqa: E402
from sfapi import SfError, one, query, rest  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / "runs" / "state-henderson.json"
TZ = ZoneInfo("America/Chicago")
ACCOUNT = "Henderson Residence"
TREATMENT = "Thrasher Project 20/80"

# One line per scope; each becomes its own order product, work order and milestone plan.
JOB = [
    {"sku": "THR-PIER", "qty": 10},
    {"sku": "THR-WTRPRF", "qty": 1},
    {"sku": "THR-CONC", "qty": 1},
]
SAME_DAY_DISCOUNT = 5


AS_OF = None  # --date: run the step as of a past day (seeding a portfolio)


def today():
    return AS_OF or datetime.now(TZ).date().isoformat()


def real_today():
    return datetime.now(TZ).date().isoformat()


def load():
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save(state):
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2))


def poll(fn, what, timeout=180, interval=4):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        ok, last = fn()
        if ok:
            return last
        time.sleep(interval)
    raise SfError(f"timed out waiting for {what} (last: {last})")


def banner(text):
    print(f"\n\033[1;33m=== {text} ===\033[0m")


# ---------------------------------------------------------------- quote
def cmd_quote(args):
    state = {}
    acct = one(f"SELECT Id, Name FROM Account WHERE Name = '{args.account or ACCOUNT}'")
    contact = one(f"SELECT Id FROM Contact WHERE AccountId = '{acct['Id']}' LIMIT 1")
    pb = one("SELECT Id FROM Pricebook2 WHERE IsStandard = true")
    treatment = one(f"SELECT Id FROM BillingTreatment WHERE Name = '{TREATMENT}' AND Status = 'Active'")
    job = JOB
    if args.scopes:
        job = [{"sku": s.split(":")[0], "qty": float(s.split(":")[1])} for s in args.scopes.split(",")]
    skus = ",".join(f"'{l['sku']}'" for l in job)
    pbes = {r["Product2"]["StockKeepingUnit"]: r for r in query(
        "SELECT Id, UnitPrice, Product2Id, Product2.StockKeepingUnit FROM PricebookEntry "
        f"WHERE Pricebook2Id = '{pb['Id']}' AND CurrencyIsoCode = 'USD' AND IsActive = true "
        f"AND Product2.StockKeepingUnit IN ({skus})")}

    banner("SolutionView: create opportunity for the inspection")
    opp_id = sfapi.create("Opportunity", {
        "AccountId": acct["Id"], "Name": f"{acct['Name']} - Foundation, Waterproofing & Concrete",
        "StageName": "Proposal/Quote", "CloseDate": today(), "Pricebook2Id": pb["Id"],
        "CurrencyIsoCode": "USD"})

    records = [{"referenceId": "refQuote", "record": {
        "attributes": {"type": "Quote", "method": "POST"},
        "Name": f"{acct['Name']} - SolutionView Proposal",
        "QuoteAccountId": acct["Id"], "OpportunityId": opp_id, "ContactId": contact["Id"],
        "Pricebook2Id": pb["Id"], "CurrencyIsoCode": "USD", "Status": "Draft", "StartDate": today(),
        "Thrasher_Same_Day_Signing__c": args.same_day,
        "Thrasher_Special_Financing__c": args.financing,
        "Thrasher_Financing_Plan__c": "12 Months Same-as-Cash" if args.financing else None,
    }}]
    for i, line in enumerate(job):
        pbe = pbes[line["sku"]]
        rec = {
            "attributes": {"type": "QuoteLineItem", "method": "POST"},
            "QuoteId": "@{refQuote.id}",
            "Product2Id": pbe["Product2Id"], "PricebookEntryId": pbe["Id"],
            "UnitPrice": pbe["UnitPrice"], "Quantity": line["qty"], "StartDate": today(),
            "BillingFrequency": "MilestonePlan", "BillingTreatmentId": treatment["Id"],
        }
        if args.same_day:
            rec["Discount"] = SAME_DAY_DISCOUNT
        records.append({"referenceId": f"refLine{i}", "record": rec})

    banner("SolutionView -> Revenue Cloud: Place Sales Transaction (price + save quote)")
    resp = rest("/connect/rev/sales-transaction/actions/place", "POST", {
        "pricingPref": "System",
        "configurationPref": {"configurationMethod": "Skip", "configurationOptions": {
            "validateProductCatalog": True, "validateAmendRenewCancel": False,
            "executeConfigurationRules": False, "addDefaultConfiguration": False}},
        "graph": {"graphId": "thrasherProposal", "records": records},
    })
    if resp.get("isSuccess") is False or resp.get("errorResponse"):
        # A refused header leaves nothing; a refused line leaves an empty quote header.
        for q in query(f"SELECT Id FROM Quote WHERE OpportunityId = '{opp_id}'"):
            rest(f"/sobjects/Quote/{q['Id']}", "DELETE", quiet=True)
        rest(f"/sobjects/Opportunity/{opp_id}", "DELETE", quiet=True)
        msgs = "; ".join(html.unescape(e.get("message", "")) for e in resp.get("errorResponse") or [])
        raise SfError(f"Revenue Cloud refused the proposal: {msgs or json.dumps(resp)[:400]}")
    quote_id = resp.get("salesTransactionId")
    if not quote_id:
        quote_id = one(f"SELECT Id FROM Quote WHERE OpportunityId = '{opp_id}' ORDER BY CreatedDate DESC LIMIT 1")["Id"]

    def priced():
        q = one(f"SELECT CalculationStatus, TotalPrice, GrandTotal FROM Quote WHERE Id = '{quote_id}'")
        return (q["CalculationStatus"] or "Completed").startswith("Completed"), q
    q = poll(priced, "quote pricing")
    lines = query("SELECT Product2.Name, Quantity, UnitPrice, Discount, NetUnitPrice, TotalPrice, "
                  f"BillingFrequency, BillingTreatment.Name FROM QuoteLineItem WHERE QuoteId = '{quote_id}' "
                  "ORDER BY LineNumber")
    banner("Priced proposal")
    for l in lines:
        print(f"  {l['Product2']['Name']:<32} qty {l['Quantity']:>4}  list {l['UnitPrice']:>9,.2f}  "
              f"net {l['TotalPrice']:>10,.2f}  billing {l['BillingFrequency']} / "
              f"{(l.get('BillingTreatment') or {}).get('Name')}")
    print(f"  {'TOTAL':<32} {q['TotalPrice']:>45,.2f}")
    bad = [l for l in lines if l["BillingFrequency"] != "MilestonePlan"]
    if bad:
        raise SfError(f"{len(bad)} line(s) lost BillingFrequency MilestonePlan")
    state.update(account_id=acct["Id"], contact_id=contact["Id"], opportunity_id=opp_id, quote_id=quote_id,
                 scopes=len(job))
    save(state)
    print(f"\nquote {quote_id}")


# ---------------------------------------------------------------- order
def cmd_order(args):
    state = load()
    quote_id = state["quote_id"]
    banner("Customer signs: quote accepted, order created")
    order_id = place_order(state, quote_id)
    state["order_id"] = order_id
    save(state)

    def planned():
        n = len(query("SELECT Id FROM BillingSchedule WHERE ReferenceEntityId = "
                      f"'{order_id}' AND BillingMilestonePlanId != null"))
        return n >= state.get("scopes", len(JOB)), n
    poll(planned, "milestone plans", timeout=240)
    cmd_status(args)


def place_order(state, quote_id):
    """Accept the quote, create its order, set bill-to, activate. Returns the order id."""
    sfapi.update("Quote", quote_id, {"Status": "Accepted"}, quiet=True)
    resp = rest("/actions/standard/createOrdersFromQuote", "POST", {"inputs": [{"quoteId": quote_id}]})
    if isinstance(resp, list) and resp and resp[0].get("isSuccess") is False:
        raise SfError(f"createOrdersFromQuote: {resp[0].get('errors')}")

    def made():
        rows = query(f"SELECT Id FROM Order WHERE QuoteId = '{quote_id}' ORDER BY CreatedDate DESC LIMIT 1")
        return bool(rows), rows[0]["Id"] if rows else None
    order_id = poll(made, "order creation")

    def calculated():
        o = one(f"SELECT CalculationStatus, Status FROM Order WHERE Id = '{order_id}'")
        return (o["CalculationStatus"] or "").startswith("Completed"), o
    poll(calculated, "order pricing")

    acct = one("SELECT BillingStreet, BillingCity, BillingState, BillingPostalCode, BillingCountry "
               f"FROM Account WHERE Id = '{state['account_id']}'")
    sfapi.update("Order", order_id, {
        "BillToContactId": state["contact_id"],
        "BillingStreet": acct["BillingStreet"], "BillingCity": acct["BillingCity"],
        "BillingState": acct["BillingState"], "BillingPostalCode": acct["BillingPostalCode"],
        "BillingCountry": acct["BillingCountry"],
        "ShippingStreet": acct["BillingStreet"], "ShippingCity": acct["BillingCity"],
        "ShippingState": acct["BillingState"], "ShippingPostalCode": acct["BillingPostalCode"],
        "ShippingCountry": acct["BillingCountry"],
    }, quiet=True)

    banner("Order activated: billing schedules and milestone plans are created")
    sfapi.update("Order", order_id, {"Status": "Activated"})
    return order_id


# ---------------------------------------------------------------- work orders
def cmd_workorders(args):
    state = load()
    banner("Field Service: one work order per sold scope")
    rest("/actions/custom/apex/ThrasherJobService", "POST", {"inputs": [{"orderIds": state["order_id"]}]})
    show_work_orders(state)


def show_work_orders(state):
    for wo in query("SELECT WorkOrderNumber, Subject, Status, Thrasher_Billing_Status__c FROM WorkOrder "
                    f"WHERE Thrasher_Order_Product__r.OrderId = '{state['order_id']}' ORDER BY WorkOrderNumber"):
        print(f"  WO {wo['WorkOrderNumber']}  {wo['Subject']:<32} {wo['Status']:<10} "
              f"{wo.get('Thrasher_Billing_Status__c') or ''}")


def cmd_closeout(args):
    state = load()
    wo = one("SELECT Id, WorkOrderNumber, Subject FROM WorkOrder WHERE Thrasher_Order_Product__r.OrderId = "
             f"'{state['order_id']}' AND Thrasher_Order_Product__r.Product2.StockKeepingUnit = '{args.sku}'")
    banner(f"ProductionView: foreman closes WO {wo['WorkOrderNumber']} ({wo['Subject']})")
    sfapi.update("WorkOrder", wo["Id"], {"Status": "In Progress", "Thrasher_Billing_Status__c": None}, quiet=True)
    sfapi.update("WorkOrder", wo["Id"], {"Status": "Completed"})

    def released():
        w = one(f"SELECT Thrasher_Billing_Status__c FROM WorkOrder WHERE Id = '{wo['Id']}'")
        return bool(w.get("Thrasher_Billing_Status__c")), w
    poll(released, "completion milestone release", timeout=120, interval=3)
    show_work_orders(state)


# ---------------------------------------------------------------- change order
def cmd_changeorder(args):
    state = load()
    asset = one(f"SELECT Id, Name FROM Asset WHERE AccountId = '{state['account_id']}' "
                f"AND Product2.StockKeepingUnit = '{args.sku}' ORDER BY CreatedDate DESC LIMIT 1")
    banner(f"Field change order: {asset['Name']} {args.qty:+g}")
    if args.quote:
        quote_id = args.quote
    else:
        resp = rest("/connect/revenue-management/assets/actions/amend", "POST", {
            "assetIds": [asset["Id"]], "amendmentStartDate": f"{today()}T00:00:00.000Z",
            "outputRecordType": "Quote", "quantityChange": args.qty})
        quote_id = resp.get("amendmentRecordId")
    if not quote_id:
        raise SfError(f"amend returned no quote: {resp}")

    def priced():
        q = one(f"SELECT CalculationStatus, TotalPrice FROM Quote WHERE Id = '{quote_id}'")
        return (q["CalculationStatus"] or "").startswith("Completed"), q
    q = poll(priced, "change order pricing")
    print(f"  change order quote {quote_id}: {q['TotalPrice']:,.2f}")
    order_id = place_order(state, quote_id)
    state.setdefault("change_orders", []).append({"quote_id": quote_id, "order_id": order_id})
    save(state)

    def planned():
        n = len(query("SELECT Id FROM BillingSchedule WHERE ReferenceEntityId = "
                      f"'{order_id}' AND BillingMilestonePlanId != null"))
        return n >= 1, n
    poll(planned, "change order milestone plan", timeout=240)
    cmd_status(args)


# ---------------------------------------------------------------- invoice
def cmd_invoice(args):
    state = load()
    banner("Revenue Cloud Billing: invoice what is ready")
    before = {r["Id"] for r in query(f"SELECT Id FROM Invoice WHERE BillingAccountId = '{state['account_id']}'")}
    rest("/commerce/invoicing/invoices/collection/actions/generate", "POST", {
        "accountId": state["account_id"], "action": "Posted",
        "invoiceDate": today(), "targetDate": real_today()})

    def appeared():
        rows = query("SELECT Id, DocumentNumber, Status, TotalAmountWithTax, Balance FROM Invoice "
                     f"WHERE BillingAccountId = '{state['account_id']}' ORDER BY CreatedDate DESC")
        new = [r for r in rows if r["Id"] not in before]
        return bool(new) and all(r["Status"] == "Posted" for r in new), new
    new = poll(appeared, "posted invoice")
    for inv in new:
        print(f"  invoice {inv['DocumentNumber']}  {inv['Status']}  total {inv['TotalAmountWithTax']:,.2f}")
        for l in query("SELECT Name, ChargeAmount, Balance, ReferenceEntityItem.Name FROM InvoiceLine "
                       f"WHERE InvoiceId = '{inv['Id']}' ORDER BY Name"):
            print(f"     {l['Name']:<50} {l['ChargeAmount']:>10,.2f}")
    state.setdefault("invoices", []).extend(i["Id"] for i in new)
    save(state)


# ---------------------------------------------------------------- pay
def cmd_pay(args):
    state = load()
    inv_ids = ",".join(f"'{i}'" for i in state.get("invoices", []))
    lines = query("SELECT Id, Name, Balance, InvoiceId FROM InvoiceLine "
                  f"WHERE InvoiceId IN ({inv_ids}) AND Balance > 0 ORDER BY CreatedDate, Name")
    open_balance = sum(l["Balance"] for l in lines)
    amount = args.amount if args.amount is not None else open_balance * args.fraction
    remaining = round(amount, 2)
    if remaining <= 0:
        print("nothing open to pay")
        return
    banner(f"Field payment: {args.method} for {remaining:,.2f}")
    pay_id = args.payment or sfapi.create("Payment", {
        "AccountId": state["account_id"], "Amount": remaining, "Status": "Processed", "Type": "Sale",
        "ProcessingMode": "External",
        "GatewayRefNumber": f"THR-{args.method.upper()}-{int(time.time())}",
        "Comments": f"{args.method} collected in the field",
        "EffectiveDate": f"{today()}T12:00:00.000Z"})
    for l in lines:
        if remaining <= 0:
            break
        amt = round(min(remaining, l["Balance"]), 2)
        rest(f"/commerce/billing/payments/{pay_id}/actions/apply", "POST", {
            "appliedToId": l["Id"], "amount": amt, "effectiveDate": f"{today()}T12:00:00.000Z",
            "comments": f"Applied to {l['Name']}"})
        remaining = round(remaining - amt, 2)
    state.setdefault("payments", []).append(pay_id)
    save(state)
    cmd_status(args)


# ---------------------------------------------------------------- status
def cmd_status(args):
    state = load()
    order_id = state.get("order_id")
    if not order_id:
        print("no order yet")
        return
    banner("Balance by work order")
    order_ids = [order_id] + [c["order_id"] for c in state.get("change_orders", [])]
    oids = ",".join(f"'{o}'" for o in order_ids)
    items = query("SELECT Id, Product2Id, Product2.Name, Quantity, TotalPrice, OrderId FROM OrderItem "
                  f"WHERE OrderId IN ({oids}) ORDER BY Order.CreatedDate, OrderItemNumber")
    by_product = {}
    for it in items:
        by_product.setdefault(it["Product2Id"], []).append(it)
    total_contract = total_paid = 0.0
    for lines in by_product.values():
        item_ids = [i["Id"] for i in lines]
        in_items = ",".join(f"'{i}'" for i in item_ids)
        # A reduction prices on OrderItemDetail rows, and its billing schedule references the detail row.
        item_ids += [d["Id"] for d in query(f"SELECT Id FROM OrderItemDetail WHERE OrderItemId IN ({in_items})")]
        ids = ",".join(f"'{i}'" for i in item_ids)
        contract = sum(i["TotalPrice"] or 0 for i in lines)
        qty = sum(i["Quantity"] or 0 for i in lines)
        sched = query("SELECT Id, BilledAmount, BillingMilestonePlanId, BillingScheduleGroupId FROM BillingSchedule "
                      f"WHERE ReferenceEntityItemId IN ({ids})")
        billed = sum(s.get("BilledAmount") or 0 for s in sched)
        # Applying a credit memo can clear InvoiceLine.BillingScheduleId; the group survives.
        group_ids = ",".join({f"'{s['BillingScheduleGroupId']}'" for s in sched if s.get("BillingScheduleGroupId")})
        paid = 0.0
        if group_ids:
            for a in query("SELECT Amount, Type FROM PaymentLineInvoiceLine WHERE "
                           f"InvoiceLine.BillingScheduleGroupId IN ({group_ids})"):
                paid += (a["Amount"] or 0) * (-1 if a["Type"] == "Unapplied" else 1)
        plan_ids = ",".join(f"'{s['BillingMilestonePlanId']}'" for s in sched if s.get("BillingMilestonePlanId"))
        miles = query("SELECT Name, MilestoneType, MilestoneAmount, Status, BillingMilestonePlan.Name FROM "
                      f"BillingMilestonePlanItem WHERE BillingMilestonePlanId IN ({plan_ids}) "
                      "ORDER BY CreatedDate, CommencementDate NULLS LAST, Name") if plan_ids else []
        total_contract += contract
        total_paid += paid
        print(f"  {lines[0]['Product2']['Name']:<30} qty {qty:>3g}  contract {contract:>10,.2f}  "
              f"billed {billed:>10,.2f}  paid {paid:>10,.2f}  owes {contract - paid:>10,.2f}")
        for m in miles:
            print(f"      - {m['Name']:<20} {m['MilestoneType']:<6} {m.get('MilestoneAmount') or 0:>10,.2f}  {m['Status']}")
    print(f"  {'JOB TOTAL':<38} contract {total_contract:>10,.2f}  {'':>18}paid {total_paid:>10,.2f}  "
          f"owes {total_contract - total_paid:>10,.2f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", default="henderson", help="name of the job state file under runs/")
    ap.add_argument("--date", default=None, help="run as of YYYY-MM-DD (seeding)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("quote")
    q.add_argument("--no-same-day", dest="same_day", action="store_false")
    q.add_argument("--financing", action="store_true", help="customer takes special financing")
    q.add_argument("--account", default=None, help="customer account name")
    q.add_argument("--scopes", default=None, help="SKU:qty,... (default: the Henderson job)")
    sub.add_parser("order")
    sub.add_parser("invoice")
    p = sub.add_parser("pay")
    p.add_argument("--amount", type=float, default=None, help="default: the open balance")
    p.add_argument("--fraction", type=float, default=1.0, help="with no --amount, pay this share of the open balance")
    p.add_argument("--method", default="Check")
    p.add_argument("--payment", help="apply an existing Processed payment instead of creating one")
    c = sub.add_parser("changeorder")
    c.add_argument("--sku", default="THR-PIER")
    c.add_argument("--qty", type=float, default=-3)
    c.add_argument("--quote", help="order an amendment quote that already exists")
    sub.add_parser("workorders")
    w = sub.add_parser("closeout")
    w.add_argument("--sku", default="THR-PIER")
    sub.add_parser("status")
    args = ap.parse_args()
    global STATE, AS_OF
    STATE = ROOT / "runs" / f"state-{args.job}.json"
    AS_OF = args.date
    try:
        globals()[f"cmd_{args.cmd}"](args)
    except SfError as e:
        print(f"\n\033[31mFAILED: {e}\033[0m")
        sys.exit(1)


if __name__ == "__main__":
    main()
