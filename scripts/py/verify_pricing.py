#!/usr/bin/env python3
"""Check pier slab and regional pricing on real quotes, then clean up.

    python scripts/py/verify_pricing.py [--order] [--keep]

Places one quote per customer (Henderson = Omaha, Ramirez = Kansas City) with pier lines of
6, 10 and 15 and one concrete line, through the same Place Sales Transaction API SolutionView
uses, and compares the saved line prices with the expected slab and uplift maths.
--order also creates (does not activate) an order from the Kansas City quote and checks that
it reprices to the same totals. --keep leaves the records for a walkthrough.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import sfapi  # noqa: E402
from job import poll, today  # noqa: E402
from sfapi import SfError, one, query, rest  # noqa: E402

PIER_LIST = 1450
TIERS = [(6, 0), (12, 10), (None, 18)]  # upper bound, discount %
CUSTOMERS = ["Henderson Residence", "Ramirez Residence"]
LINES = [("THR-PIER", 6), ("THR-PIER", 10), ("THR-PIER", 15), ("THR-CONC", 1)]


def slab_total(qty):
    total, lower = 0.0, 0
    for upper, pct in TIERS:
        band = (qty if upper is None else min(qty, upper)) - lower
        if band <= 0:
            break
        total += band * PIER_LIST * (1 - pct / 100)
        lower = upper or qty
    return total


def place(acct, pb, pbes):
    contact = one(f"SELECT Id FROM Contact WHERE AccountId = '{acct['Id']}' LIMIT 1")
    opp = sfapi.create("Opportunity", {"AccountId": acct["Id"], "Name": f"{acct['Name']} - pricing check",
                                       "StageName": "Proposal/Quote", "CloseDate": today(),
                                       "Pricebook2Id": pb, "CurrencyIsoCode": "USD"})
    records = [{"referenceId": "refQuote", "record": {
        "attributes": {"type": "Quote", "method": "POST"}, "Name": f"{acct['Name']} - pricing check",
        "QuoteAccountId": acct["Id"], "OpportunityId": opp, "ContactId": contact["Id"],
        "Pricebook2Id": pb, "CurrencyIsoCode": "USD", "Status": "Draft", "StartDate": today()}}]
    for i, (sku, qty) in enumerate(LINES):
        e = pbes[sku]
        records.append({"referenceId": f"refLine{i}", "record": {
            "attributes": {"type": "QuoteLineItem", "method": "POST"}, "QuoteId": "@{refQuote.id}",
            "Product2Id": e["Product2Id"], "PricebookEntryId": e["Id"], "UnitPrice": e["UnitPrice"],
            "Quantity": qty, "StartDate": today()}})
    resp = rest("/connect/rev/sales-transaction/actions/place", "POST", {
        "pricingPref": "System",
        "configurationPref": {"configurationMethod": "Skip", "configurationOptions": {
            "validateProductCatalog": True, "validateAmendRenewCancel": False,
            "executeConfigurationRules": False, "addDefaultConfiguration": False}},
        "graph": {"graphId": "pricingCheck", "records": records}})
    if resp.get("errorResponse"):
        raise SfError(f"place failed: {resp['errorResponse']}")
    quote = resp.get("salesTransactionId") or one(
        f"SELECT Id FROM Quote WHERE OpportunityId = '{opp}' ORDER BY CreatedDate DESC LIMIT 1")["Id"]

    def priced():
        q = one(f"SELECT CalculationStatus FROM Quote WHERE Id = '{quote}'")
        return (q["CalculationStatus"] or "").startswith("Completed"), q
    poll(priced, "quote pricing")
    return opp, quote


def check(rows, uplift, label):
    ok = True
    for r in rows:
        sku, qty = r["Product2"]["StockKeepingUnit"], r["Quantity"]
        base = slab_total(qty) if sku == "THR-PIER" else r["ListPrice"] * qty
        want = round(base * (1 + uplift / 100), 2)
        got = round(r["TotalPrice"], 2)
        good = abs(want - got) < 0.02
        ok &= good
        print(f"  {label:<12} {sku:<9} qty {qty:>4.0f}  unit {r['UnitPrice']:>9.2f}  total {got:>10.2f}"
              f"  expected {want:>10.2f}  {'OK' if good else 'MISMATCH'}")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--order", action="store_true")
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()
    pb = one("SELECT Id FROM Pricebook2 WHERE IsStandard = true")["Id"]
    pbes = {r["Product2"]["StockKeepingUnit"]: r for r in query(
        "SELECT Id, UnitPrice, Product2Id, Product2.StockKeepingUnit FROM PricebookEntry "
        f"WHERE Pricebook2Id = '{pb}' AND CurrencyIsoCode = 'USD' AND IsActive = true "
        "AND Product2.StockKeepingUnit IN ('THR-PIER','THR-CONC')")}
    uplifts = {u["Name"]: u["Uplift_Percent__c"] for u in query(
        "SELECT Name, Uplift_Percent__c FROM Thrasher_Region_Uplift__c")}
    made, ok = [], True
    try:
        for name in CUSTOMERS:
            acct = one(f"SELECT Id, Name, Thrasher_Service_Region__c FROM Account WHERE Name = '{name}'")
            region = acct["Thrasher_Service_Region__c"]
            opp, quote = place(acct, pb, pbes)
            made.append(("Opportunity", opp))
            rows = query("SELECT Product2.StockKeepingUnit, Quantity, ListPrice, UnitPrice, TotalPrice "
                         f"FROM QuoteLineItem WHERE QuoteId = '{quote}' ORDER BY Quantity")
            print(f"\n{name} ({region}, uplift {uplifts.get(region, 0)}%) quote {quote}")
            ok &= check(rows, uplifts.get(region, 0) or 0, "quote")
            if args.order and name == CUSTOMERS[-1]:
                rest("/actions/standard/createOrdersFromQuote", "POST", {"inputs": [{"quoteId": quote}]})
                order = poll(lambda: (bool(r := query(f"SELECT Id FROM Order WHERE QuoteId = '{quote}'")),
                                      r[0]["Id"] if r else None), "order creation")
                made.insert(0, ("Order", order))
                def order_priced():
                    o = one(f"SELECT CalculationStatus FROM Order WHERE Id = '{order}'")
                    return (o["CalculationStatus"] or "").startswith("Completed"), o
                poll(order_priced, "order pricing")
                orows = query("SELECT Product2.StockKeepingUnit, Quantity, ListPrice, UnitPrice, TotalPrice "
                              f"FROM OrderItem WHERE OrderId = '{order}' ORDER BY Quantity")
                print(f"  order {order}")
                ok &= check(orows, uplifts.get(region, 0) or 0, "order")
    finally:
        if not args.keep:
            for obj, rid in made:
                sfapi.delete(obj, rid)
    print("\nALL OK" if ok else "\nMISMATCHES FOUND")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
