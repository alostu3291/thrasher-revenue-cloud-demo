"""SolutionView console: a plain local web page that walks one job through the Revenue Cloud
APIs step by step. Each step shows the request(s) Thrasher's systems would send (editable),
sends them on Submit, and shows the response with links to the records in Salesforce.

    python3 scripts/py/console.py          # then open http://localhost:8765
"""
import os

os.environ.setdefault("THRASHER_VERBOSE", "0")

import html  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import sys  # noqa: E402
import traceback  # noqa: E402
from datetime import datetime  # noqa: E402
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402
from pathlib import Path  # noqa: E402
from urllib.parse import parse_qs, urlparse  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
import job as J  # noqa: E402
import sfapi  # noqa: E402
from sfapi import SfError, one, query, rest  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "runs"
API = f"/services/data/{sfapi.API}"
PORT = int(os.environ.get("CONSOLE_PORT", "8765"))
SCOPES = [("THR-PIER", 10), ("THR-WTRPRF", 1), ("THR-CONC", 1)]
_instance = None


class StepError(Exception):
    pass


def instance_url():
    global _instance
    if _instance is None:
        rc, out, err = sfapi._run(["sf", "org", "display", "--target-org", sfapi.ORG, "--json"])
        _instance = json.loads(out)["result"]["instanceUrl"].rstrip("/")
    return _instance


def link(label, obj, rec_id):
    return {"label": f"{label} ({rec_id})", "url": f"{instance_url()}/lightning/r/{obj}/{rec_id}/view"}


def req(method, path, body=None):
    return {"method": method, "path": API + path, "body": body}


def ids(rows):
    return ",".join(f"'{r}'" for r in rows) or "''"


# ---------------------------------------------------------------- state

def state_path(job):
    return RUNS / f"console-{job}.json"


def load(job):
    p = state_path(job)
    if not p.exists():
        raise StepError(f"no job named {job}")
    return json.loads(p.read_text())


def save(job, s):
    RUNS.mkdir(exist_ok=True)
    state_path(job).write_text(json.dumps(s, indent=2))


def new_job(customer):
    customer = customer.strip() or f"Console Residence {datetime.now():%m%d-%H%M}"
    job = re.sub(r"[^a-z0-9]+", "-", customer.lower()).strip("-")
    if state_path(job).exists():
        return job
    save(job, {"customer": customer, "done": [], "results": {}})
    return job


# ---------------------------------------------------------------- shared lookups

def account_address(s):
    a = one("SELECT BillingStreet, BillingCity, BillingState, BillingPostalCode, BillingCountry "
            f"FROM Account WHERE Id = '{s['account_id']}'")
    out = {}
    for kind in ("Billing", "Shipping"):
        for part in ("Street", "City", "State", "PostalCode", "Country"):
            out[kind + part] = a["Billing" + part]
    return out


def proposal_body(s, same_day, financing):
    pb = one("SELECT Id FROM Pricebook2 WHERE IsStandard = true")
    treatment = one(f"SELECT Id FROM BillingTreatment WHERE Name = '{J.TREATMENT}' AND Status = 'Active'")
    skus = ",".join(f"'{sku}'" for sku, _ in SCOPES)
    pbes = {r["Product2"]["StockKeepingUnit"]: r for r in query(
        "SELECT Id, UnitPrice, Product2Id, Product2.StockKeepingUnit FROM PricebookEntry "
        f"WHERE Pricebook2Id = '{pb['Id']}' AND CurrencyIsoCode = 'USD' AND IsActive = true "
        f"AND Product2.StockKeepingUnit IN ({skus})")}
    records = [{"referenceId": "refQuote", "record": {
        "attributes": {"type": "Quote", "method": "POST"},
        "Name": f"{s['customer']} - SolutionView Proposal",
        "QuoteAccountId": s["account_id"], "OpportunityId": s["opportunity_id"], "ContactId": s["contact_id"],
        "Pricebook2Id": pb["Id"], "CurrencyIsoCode": "USD", "Status": "Draft", "StartDate": J.today(),
        "Thrasher_Same_Day_Signing__c": same_day,
        "Thrasher_Special_Financing__c": financing,
        "Thrasher_Financing_Plan__c": "12 Months Same-as-Cash" if financing else None}}]
    for i, (sku, qty) in enumerate(SCOPES):
        pbe = pbes[sku]
        line = {"attributes": {"type": "QuoteLineItem", "method": "POST"}, "QuoteId": "@{refQuote.id}",
                "Product2Id": pbe["Product2Id"], "PricebookEntryId": pbe["Id"], "UnitPrice": pbe["UnitPrice"],
                "Quantity": qty, "StartDate": J.today(),
                "BillingFrequency": "MilestonePlan", "BillingTreatmentId": treatment["Id"]}
        if same_day:
            line["Discount"] = J.SAME_DAY_DISCOUNT
        records.append({"referenceId": f"refLine{i}", "record": line})
    return {"pricingPref": "System",
            "configurationPref": {"configurationMethod": "Skip", "configurationOptions": {
                "validateProductCatalog": True, "validateAmendRenewCancel": False,
                "executeConfigurationRules": False, "addDefaultConfiguration": False}},
            "graph": {"graphId": "thrasherProposal", "records": records}}


def wait_priced(quote_id):
    def priced():
        q = one(f"SELECT CalculationStatus, TotalPrice FROM Quote WHERE Id = '{quote_id}'")
        return (q["CalculationStatus"] or "Completed").startswith("Completed"), q
    return J.poll(priced, "quote pricing")


def wait_order(quote_id):
    def made():
        rows = query(f"SELECT Id FROM Order WHERE QuoteId = '{quote_id}' ORDER BY CreatedDate DESC LIMIT 1")
        return bool(rows), rows[0]["Id"] if rows else None
    order_id = J.poll(made, "order creation")

    def calculated():
        o = one(f"SELECT CalculationStatus FROM Order WHERE Id = '{order_id}'")
        return (o["CalculationStatus"] or "").startswith("Completed"), o
    J.poll(calculated, "order pricing")
    return order_id


def check_actions(resps):
    for r in resps:
        if isinstance(r, list) and r and r[0].get("isSuccess") is False:
            raise StepError(json.dumps(r[0].get("errors"))[:500])


def milestones(order_id, minimum):
    def planned():
        rows = query("SELECT Id, BillingMilestonePlanId, ReferenceEntityItemId FROM BillingSchedule "
                     f"WHERE ReferenceEntityId = '{order_id}' AND BillingMilestonePlanId != null")
        return len(rows) >= minimum, rows
    scheds = J.poll(planned, "milestone plans", timeout=240)
    names = {r["Id"]: r["Product2"]["Name"] for r in query(
        f"SELECT Id, Product2.Name FROM OrderItem WHERE OrderId = '{order_id}'")}
    for d in query(f"SELECT Id, OrderItem.Product2.Name FROM OrderItemDetail WHERE OrderItem.OrderId = '{order_id}'"):
        names[d["Id"]] = d["OrderItem"]["Product2"]["Name"]
    plan_product = {s["BillingMilestonePlanId"]: names.get(s["ReferenceEntityItemId"], "?") for s in scheds}
    notes, links = [], []
    for m in query("SELECT Name, MilestoneType, MilestoneAmount, Status, BillingMilestonePlanId FROM "
                   f"BillingMilestonePlanItem WHERE BillingMilestonePlanId IN ({ids(plan_product)}) "
                   "ORDER BY BillingMilestonePlanId, CommencementDate NULLS LAST"):
        notes.append(f"{plan_product[m['BillingMilestonePlanId']]}: {m['Name']} ({m['MilestoneType']}) "
                     f"{m['MilestoneAmount']:,.2f}, {m['Status']}")
    for plan_id, product in plan_product.items():
        links.append(link(f"Milestone plan: {product}", "BillingMilestonePlan", plan_id))
    return notes, links


def invoices_before(s):
    s["_invoices_before"] = [r["Id"] for r in query(f"SELECT Id FROM Invoice WHERE BillingAccountId = '{s['account_id']}'")]


def invoices_after(s, resps):
    before = set(s.pop("_invoices_before", []))

    def appeared():
        rows = query("SELECT Id, DocumentNumber, Status, TotalAmountWithTax, Balance FROM Invoice "
                     f"WHERE BillingAccountId = '{s['account_id']}' ORDER BY CreatedDate")
        new = [r for r in rows if r["Id"] not in before]
        return bool(new) and all(r["Status"] == "Posted" for r in new), new
    new = J.poll(appeared, "posted invoice", timeout=240)
    notes, links = [], []
    for inv in new:
        notes.append(f"{inv['DocumentNumber']}: total {inv['TotalAmountWithTax']:,.2f}, balance {inv['Balance']:,.2f}")
        for l in query(f"SELECT Name, ChargeAmount FROM InvoiceLine WHERE InvoiceId = '{inv['Id']}' ORDER BY Name"):
            notes.append(f"    line {l['Name']}: {l['ChargeAmount']:,.2f}")
        links.append(link(f"Invoice {inv['DocumentNumber']}", "Invoice", inv["Id"]))
    return notes, links


def open_lines(s):
    return query("SELECT Id, Name, Balance, Invoice.DocumentNumber FROM InvoiceLine WHERE "
                 f"Invoice.BillingAccountId = '{s['account_id']}' AND Invoice.Status = 'Posted' AND Balance > 0 "
                 "ORDER BY CreatedDate, Name")


# ---------------------------------------------------------------- steps
# build(s) -> requests;  after(s, responses) -> (notes, links);  pre(s) runs just before sending.

def b_account(s):
    return [req("POST", "/sobjects/Account", {
        "Name": s["customer"], "BillingStreet": "2210 S 52nd St", "BillingCity": "Omaha", "BillingState": "NE",
        "BillingPostalCode": "68106", "BillingCountry": "United States",
        "ShippingStreet": "2210 S 52nd St", "ShippingCity": "Omaha", "ShippingState": "NE",
        "ShippingPostalCode": "68106", "ShippingCountry": "United States"})]


def a_account(s, r):
    s["account_id"] = r[0]["id"]
    return [], [link("Account", "Account", s["account_id"])]


def b_contact(s):
    last = s["customer"].split()[0]
    return [req("POST", "/sobjects/Contact", {"AccountId": s["account_id"], "FirstName": "Dana",
                                              "LastName": last, "Email": f"dana.{last.lower()}@example.com"})]


def a_contact(s, r):
    s["contact_id"] = r[0]["id"]
    return [], [link("Contact", "Contact", s["contact_id"])]


def b_opportunity(s):
    pb = one("SELECT Id FROM Pricebook2 WHERE IsStandard = true")
    return [req("POST", "/sobjects/Opportunity", {
        "AccountId": s["account_id"], "Name": f"{s['customer']} - Foundation, Waterproofing & Concrete",
        "StageName": "Proposal/Quote", "CloseDate": J.today(), "Pricebook2Id": pb["Id"], "CurrencyIsoCode": "USD"})]


def a_opportunity(s, r):
    s["opportunity_id"] = r[0]["id"]
    return [], [link("Opportunity", "Opportunity", s["opportunity_id"])]


def b_guardrail(s):
    return [req("POST", "/connect/rev/sales-transaction/actions/place", proposal_body(s, True, True))]


def a_guardrail(s, r):
    resp = r[0]
    for q in query(f"SELECT Id FROM Quote WHERE OpportunityId = '{s['opportunity_id']}'"):
        sfapi.delete("Quote", q["Id"])
    if resp.get("isSuccess") is False or resp.get("errorResponse"):
        msgs = "; ".join(html.unescape(e.get("message", "")) for e in resp.get("errorResponse") or [])
        return [f"Refused by Revenue Cloud, as intended: {msgs}"], []
    return ["Not refused. Check the Quote.Thrasher_No_Discount_Stacking validation rule "
            "(the quote it created was deleted)."], []


def b_proposal(s):
    return [req("POST", "/connect/rev/sales-transaction/actions/place", proposal_body(s, True, False))]


def a_proposal(s, r):
    resp = r[0]
    if resp.get("isSuccess") is False or resp.get("errorResponse"):
        raise StepError("; ".join(html.unescape(e.get("message", "")) for e in resp.get("errorResponse") or [])
                        or json.dumps(resp))
    s["quote_id"] = resp.get("salesTransactionId")
    q = wait_priced(s["quote_id"])
    notes = [f"Quote total {q['TotalPrice']:,.2f}"]
    for l in query("SELECT Product2.Name, Quantity, TotalPrice, BillingFrequency, BillingTreatment.Name "
                   f"FROM QuoteLineItem WHERE QuoteId = '{s['quote_id']}' ORDER BY LineNumber"):
        notes.append(f"{l['Product2']['Name']} x{l['Quantity']:g}: {l['TotalPrice']:,.2f}, billing "
                     f"{l['BillingFrequency']} / {(l.get('BillingTreatment') or {}).get('Name')}")
    s["scopes"] = len(SCOPES)
    return notes, [link("Quote", "Quote", s["quote_id"])]


def b_accept(key):
    return lambda s: [req("PATCH", f"/sobjects/Quote/{s[key]}", {"Status": "Accepted"})]


def a_accept(key):
    return lambda s, r: ([], [link("Quote", "Quote", s[key])])


def b_create_order(key):
    return lambda s: [req("POST", "/actions/standard/createOrdersFromQuote", {"inputs": [{"quoteId": s[key]}]})]


def a_create_order(quote_key, order_key):
    def after(s, r):
        check_actions(r)
        s[order_key] = wait_order(s[quote_key])
        return ["Order created and priced (Draft)."], [link("Order", "Order", s[order_key])]
    return after


def b_billto(s):
    return [req("PATCH", f"/sobjects/Order/{s['order_id']}", {"BillToContactId": s["contact_id"], **account_address(s)})]


def a_billto(s, r):
    return [], [link("Order", "Order", s["order_id"])]


def b_activate(s):
    return [req("PATCH", f"/sobjects/Order/{s['order_id']}", {"Status": "Activated"})]


def a_activate(s, r):
    notes, links = milestones(s["order_id"], s.get("scopes", len(SCOPES)))
    return ["Activation created one billing schedule and one 20/80 milestone plan per scope:"] + notes, \
        [link("Order", "Order", s["order_id"])] + links


def b_invoice(s):
    return [req("POST", "/commerce/invoicing/invoices/collection/actions/generate", {
        "accountId": s["account_id"], "action": "Posted", "invoiceDate": J.today(), "targetDate": J.real_today()})]


def b_payment(s):
    amount = round(sum(l["Balance"] for l in open_lines(s)), 2)
    return [req("POST", "/sobjects/Payment", {
        "AccountId": s["account_id"], "Amount": amount, "Status": "Processed", "Type": "Sale",
        "ProcessingMode": "External", "GatewayRefNumber": f"THR-CHECK-{int(datetime.now().timestamp())}",
        "Comments": "Check collected in the field", "EffectiveDate": f"{J.today()}T12:00:00.000Z"})]


def a_payment(s, r):
    s["payment_id"] = r[0]["id"]
    return [], [link("Payment", "Payment", s["payment_id"])]


def b_apply(s):
    pay = one(f"SELECT Balance FROM Payment WHERE Id = '{s['payment_id']}'")
    remaining = round(pay["Balance"] or 0, 2)
    out = []
    for l in open_lines(s):
        if remaining <= 0:
            break
        amt = round(min(remaining, l["Balance"]), 2)
        out.append(req("POST", f"/commerce/billing/payments/{s['payment_id']}/actions/apply", {
            "appliedToId": l["Id"], "amount": amt, "effectiveDate": f"{J.today()}T12:00:00.000Z",
            "comments": f"Applied to {l['Invoice']['DocumentNumber']} / {l['Name']}"}))
        remaining = round(remaining - amt, 2)
    return out


def a_apply(s, r):
    inv = query(f"SELECT Id, DocumentNumber, Balance FROM Invoice WHERE BillingAccountId = '{s['account_id']}' "
                "AND Status = 'Posted' ORDER BY CreatedDate")
    return [f"{i['DocumentNumber']}: balance now {i['Balance']:,.2f}" for i in inv], \
        [link("Payment", "Payment", s["payment_id"])] + [link(f"Invoice {i['DocumentNumber']}", "Invoice", i["Id"]) for i in inv]


def b_workorders(s):
    return [req("POST", "/actions/custom/apex/ThrasherJobService", {"inputs": [{"orderIds": s["order_id"]}]})]


def a_workorders(s, r):
    check_actions(r)
    wos = query("SELECT Id, WorkOrderNumber, Subject, Status FROM WorkOrder "
                f"WHERE Thrasher_Order_Product__r.OrderId = '{s['order_id']}' ORDER BY WorkOrderNumber")
    return [f"WO {w['WorkOrderNumber']}: {w['Subject']} ({w['Status']})" for w in wos], \
        [link(f"Work order {w['WorkOrderNumber']}", "WorkOrder", w["Id"]) for w in wos]


def b_amend(s):
    asset = one(f"SELECT Id FROM Asset WHERE AccountId = '{s['account_id']}' "
                "AND Product2.StockKeepingUnit = 'THR-PIER' ORDER BY CreatedDate DESC LIMIT 1")
    return [req("POST", "/connect/revenue-management/assets/actions/amend", {
        "assetIds": [asset["Id"]], "amendmentStartDate": f"{J.today()}T00:00:00.000Z",
        "outputRecordType": "Quote", "quantityChange": -3})]


def a_amend(s, r):
    s["co_quote_id"] = r[0].get("amendmentRecordId")
    if not s["co_quote_id"]:
        raise StepError(f"amend returned no quote: {json.dumps(r[0])[:400]}")
    q = wait_priced(s["co_quote_id"])
    return [f"Change order quote priced at {q['TotalPrice']:,.2f}"], [link("Change order quote", "Quote", s["co_quote_id"])]


def b_co_activate(s):
    o = f"/sobjects/Order/{s['co_order_id']}"
    return [req("PATCH", o, {"BillToContactId": s["contact_id"], **account_address(s)}),
            req("PATCH", o, {"Status": "Activated"})]


def a_co_activate(s, r):
    notes, links = milestones(s["co_order_id"], 1)
    return ["The change order got its own (negative) milestone plan:"] + notes, \
        [link("Change order", "Order", s["co_order_id"])] + links


def pier_wo(s):
    return one("SELECT Id, WorkOrderNumber FROM WorkOrder WHERE Thrasher_Order_Product__r.OrderId = "
               f"'{s['order_id']}' AND Thrasher_Order_Product__r.Product2.StockKeepingUnit = 'THR-PIER'")


def b_closeout(s):
    wo = pier_wo(s)
    return [req("PATCH", f"/sobjects/WorkOrder/{wo['Id']}", {"Status": "In Progress"}),
            req("PATCH", f"/sobjects/WorkOrder/{wo['Id']}", {"Status": "Completed"})]


def a_closeout(s, r):
    wo = pier_wo(s)

    def released():
        w = one(f"SELECT Thrasher_Billing_Status__c FROM WorkOrder WHERE Id = '{wo['Id']}'")
        return bool(w.get("Thrasher_Billing_Status__c")), w
    w = J.poll(released, "completion milestone release", timeout=120, interval=3)
    return [f"WO {wo['WorkOrderNumber']}: {w['Thrasher_Billing_Status__c']}"], \
        [link(f"Work order {wo['WorkOrderNumber']}", "WorkOrder", wo["Id"])]


def a_review(s, r):
    base = instance_url()
    return ["Open the customer view and the CFO Cockpit to see this job reflected."], [
        link("Account", "Account", s["account_id"]),
        {"label": "CFO Cockpit", "url": f"{base}/lightning/n/Thrasher_CFO_Cockpit"},
        {"label": "Customer view (Henderson preview tab; the portal shows the logged-in customer)",
         "url": f"{base}/lightning/n/Thrasher_My_Project"}]


STEPS = [
    ("account", "SolutionView", "Create the homeowner account",
     "The design specialist starts a new customer at the kitchen table.", b_account, a_account, None),
    ("contact", "SolutionView", "Create the homeowner contact",
     "Bill-to contact for invoices and the portal.", b_contact, a_contact, None),
    ("opportunity", "SolutionView", "Open the opportunity",
     "The deal the proposal belongs to.", b_opportunity, a_opportunity, None),
    ("guardrail", "SolutionView", "Try: same-day 5% AND special financing",
     "Revenue Cloud refuses stacked discounts with financing (validation rule). Expect an error response.",
     b_guardrail, a_guardrail, None),
    ("proposal", "SolutionView", "Price and save the proposal (Place Sales Transaction)",
     "One call creates the quote and its lines, prices them, and stamps every line with the 20/80 milestone treatment.",
     b_proposal, a_proposal, None),
    ("accept", "SolutionView", "Customer signs: accept the quote",
     "Signature captured in SolutionView.", b_accept("quote_id"), a_accept("quote_id"), None),
    ("order", "SolutionView", "Create the order from the quote",
     "Standard invocable action createOrdersFromQuote.", b_create_order("quote_id"),
     a_create_order("quote_id", "order_id"), None),
    ("billto", "SolutionView", "Set bill-to on the order",
     "Bill-to contact and addresses before activation.", b_billto, a_billto, None),
    ("activate", "SolutionView", "Activate the order",
     "Activation creates billing schedules and a 20/80 milestone plan per scope.", b_activate, a_activate, None),
    ("deposit", "Revenue Cloud Billing", "Invoice the deposits",
     "The 20% milestones are due on activation. One invoice line per scope.", b_invoice, invoices_after, invoices_before),
    ("payment", "Field app", "Record the check taken at the table",
     "An externally processed payment for the open balance.", b_payment, a_payment, None),
    ("apply", "Field app", "Apply the payment to the deposit lines",
     "One apply call per invoice line.", b_apply, a_apply, None),
    ("workorders", "ProductionView", "Create work orders",
     "One work order per scope, each tied to its order product.", b_workorders, a_workorders, None),
    ("amend", "SolutionView", "Change order: 3 fewer piers",
     "Amend the pier asset; Revenue Cloud prices a change-order quote.", b_amend, a_amend, None),
    ("co_accept", "SolutionView", "Accept the change order",
     "", b_accept("co_quote_id"), a_accept("co_quote_id"), None),
    ("co_order", "SolutionView", "Create the change order",
     "", b_create_order("co_quote_id"), a_create_order("co_quote_id", "co_order_id"), None),
    ("co_activate", "SolutionView", "Bill-to and activate the change order",
     "Two calls: set bill-to, then activate. Creates a negative milestone plan.", b_co_activate, a_co_activate, None),
    ("closeout", "ProductionView", "Pier crew closes the work order",
     "Completing the work order releases that scope's 80% for billing (Apex trigger).", b_closeout, a_closeout, None),
    ("completion", "Revenue Cloud Billing", "Invoice the pier completion",
     "Bills the revised pier completion with the change-order credit netted.", b_invoice, invoices_after, invoices_before),
    ("review", "Salesforce", "Review the results",
     "No request. Links to where this job now shows up.", lambda s: [], a_review, None),
]
STEP_BY_ID = {st[0]: st for st in STEPS}


# ---------------------------------------------------------------- API

def api_state(job):
    s = load(job)
    done = set(s["done"])
    current = next((st[0] for st in STEPS if st[0] not in done), None)
    return {"job": job, "customer": s["customer"], "current": current,
            "steps": [{"id": st[0], "system": st[1], "title": st[2], "done": st[0] in done} for st in STEPS],
            "results": s["results"]}


def api_prepare(job, step):
    s = load(job)
    st = STEP_BY_ID[step]
    return {"id": st[0], "system": st[1], "title": st[2], "narrative": st[3], "requests": st[4](s),
            "last": s["results"].get(step)}


def api_submit(job, step, requests):
    s = load(job)
    st = STEP_BY_ID[step]
    result = {"responses": [], "notes": [], "links": [], "error": None}
    try:
        if st[6]:
            st[6](s)
        for r in requests:
            body = r.get("body")
            if isinstance(body, str):
                body = json.loads(body) if body.strip() else None
            result["responses"].append({"method": r["method"], "path": r["path"],
                                        "response": rest(r["path"], r["method"].upper(), body, quiet=True)})
        notes, links = st[5](s, [x["response"] for x in result["responses"]])
        result["notes"], result["links"] = notes, links
        if step not in s["done"]:
            s["done"].append(step)
    except (SfError, StepError, json.JSONDecodeError, KeyError) as e:
        result["error"] = str(e)
    except Exception as e:  # keep the console alive; show the trace
        result["error"] = f"{type(e).__name__}: {e}\n{traceback.format_exc()[-1500:]}"
    s["results"][step] = result
    save(job, s)
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys.stderr.write("  %s\n" % (fmt % args))

    def send(self, code, payload, ctype="application/json"):
        data = payload.encode() if isinstance(payload, str) else json.dumps(payload, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path == "/":
                return self.send(200, PAGE, "text/html; charset=utf-8")
            if u.path == "/api/jobs":
                return self.send(200, sorted(p.stem[len("console-"):] for p in RUNS.glob("console-*.json")))
            if u.path == "/api/state":
                return self.send(200, api_state(q["job"]))
            if u.path == "/api/prepare":
                return self.send(200, api_prepare(q["job"], q["step"]))
        except Exception as e:
            return self.send(400, {"error": f"{type(e).__name__}: {e}"})
        self.send(404, {"error": "not found"})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        try:
            if self.path == "/api/new":
                return self.send(200, {"job": new_job(body.get("customer", ""))})
            if self.path == "/api/submit":
                return self.send(200, api_submit(body["job"], body["step"], body["requests"]))
        except Exception as e:
            return self.send(400, {"error": f"{type(e).__name__}: {e}"})
        self.send(404, {"error": "not found"})


PAGE = r"""<!doctype html>
<html><head><meta charset="utf-8"><title>SolutionView console</title>
<style>
 body { font-family: -apple-system, Helvetica, Arial, sans-serif; margin: 0; font-size: 14px; color: #222; }
 header { padding: 8px 12px; border-bottom: 1px solid #ccc; background: #f4f4f4; }
 header input { width: 260px; }
 main { display: flex; }
 nav { width: 330px; border-right: 1px solid #ccc; padding: 8px 0; min-height: 90vh; }
 nav div { padding: 5px 12px; cursor: pointer; }
 nav div:hover { background: #eee; }
 nav .sel { background: #dde8f5; }
 nav .sys { color: #777; font-size: 11px; display: block; }
 section { flex: 1; padding: 12px 16px; }
 textarea { width: 100%; font-family: Menlo, monospace; font-size: 12px; }
 pre { background: #f6f6f6; border: 1px solid #ddd; padding: 8px; overflow: auto; font-size: 12px; max-height: 420px; }
 .path { width: 85%; font-family: Menlo, monospace; font-size: 12px; }
 .err { color: #b00; white-space: pre-wrap; }
 .req { border: 1px solid #ccc; padding: 8px; margin: 8px 0; }
 button { font-size: 14px; padding: 4px 12px; }
 h3 { margin: 16px 0 6px; }
</style></head><body>
<header>
 Job: <select id="jobs"></select> <button onclick="loadJob(jobs.value)">Load</button>
 &nbsp;|&nbsp; New customer: <input id="cust" placeholder="e.g. Parker Residence"> <button onclick="newJob()">New job</button>
 &nbsp; <span id="who"></span>
</header>
<main><nav id="steps"></nav><section id="panel">Pick or create a job.</section></main>
<script>
let JOB = null, STEP = null;
const $ = (id) => document.getElementById(id);
const esc = (t) => String(t).replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
async function api(path, body) {
  const r = await fetch(path, body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {});
  return r.json();
}
async function listJobs(sel) {
  const jobs = await api('/api/jobs');
  $('jobs').innerHTML = jobs.map(j => `<option ${j === sel ? 'selected' : ''}>${j}</option>`).join('');
}
async function newJob() {
  const r = await api('/api/new', {customer: $('cust').value});
  await listJobs(r.job); loadJob(r.job);
}
async function loadJob(job, step) {
  JOB = job;
  const st = await api('/api/state?job=' + encodeURIComponent(job));
  if (st.error) { $('panel').innerHTML = `<p class="err">${esc(st.error)}</p>`; return; }
  $('who').textContent = 'Customer: ' + st.customer;
  STEP = step || st.current || st.steps[st.steps.length - 1].id;
  $('steps').innerHTML = st.steps.map((s, i) =>
    `<div class="${s.id === STEP ? 'sel' : ''}" onclick="loadJob(JOB,'${s.id}')">${s.done ? '&#10003;' : '&nbsp;&nbsp;'} ${i + 1}. ${esc(s.title)}<span class="sys">${esc(s.system)}</span></div>`).join('');
  showStep(STEP, st.steps.findIndex(s => s.id === STEP) + 1, st.steps.length);
}
async function showStep(step, n, total) {
  $('panel').innerHTML = 'Preparing request…';
  const p = await api(`/api/prepare?job=${encodeURIComponent(JOB)}&step=${step}`);
  if (p.error) { $('panel').innerHTML = `<h2>Step ${n} of ${total}</h2><p class="err">Can't prepare this step yet: ${esc(p.error)}</p><p>Earlier steps probably haven't run.</p>`; return; }
  const reqs = p.requests.map((r, i) => `
    <div class="req"><b>Request ${i + 1}</b><br>
     <select id="m${i}">${['GET','POST','PATCH','DELETE'].map(m => `<option ${m === r.method ? 'selected' : ''}>${m}</option>`).join('')}</select>
     <input class="path" id="p${i}" value="${esc(r.path)}">
     <textarea id="b${i}" rows="${Math.min(30, (JSON.stringify(r.body, null, 2) || '').split('\n').length + 1)}">${r.body == null ? '' : esc(JSON.stringify(r.body, null, 2))}</textarea></div>`).join('');
  $('panel').innerHTML = `
    <h2>Step ${n} of ${total}: ${esc(p.title)}</h2>
    <p><b>System:</b> ${esc(p.system)}<br>${esc(p.narrative)}</p>
    <h3>What will be sent</h3>${reqs || '<p>(no request)</p>'}
    <button id="go" onclick="submitStep(${p.requests.length}, ${n}, ${total})">Submit</button>
    <span id="busy"></span>
    <div id="result">${p.last ? renderResult(p.last, '(last run)') : ''}</div>`;
}
function renderResult(r, label) {
  let h = `<h3>Result ${label || ''}</h3>`;
  if (r.error) h += `<p class="err">Error: ${esc(r.error)}</p>`;
  if (r.links && r.links.length) h += '<b>Records in Salesforce</b><ul>' + r.links.map(l => `<li><a href="${l.url}" target="_blank">${esc(l.label)}</a></li>`).join('') + '</ul>';
  if (r.notes && r.notes.length) h += '<b>What changed</b><ul>' + r.notes.map(t => `<li><pre style="margin:0;border:0;background:none;padding:0">${esc(t)}</pre></li>`).join('') + '</ul>';
  (r.responses || []).forEach((x, i) => { h += `<b>Response ${i + 1}</b> <code>${esc(x.method)} ${esc(x.path)}</code><pre>${esc(JSON.stringify(x.response, null, 2))}</pre>`; });
  return h;
}
async function submitStep(count, n, total) {
  const requests = [];
  for (let i = 0; i < count; i++) requests.push({method: $('m' + i).value, path: $('p' + i).value, body: $('b' + i).value});
  $('go').disabled = true; $('busy').textContent = ' Sending… (waits for Salesforce to finish pricing, orders or invoices)';
  const r = await api('/api/submit', {job: JOB, step: STEP, requests});
  $('busy').textContent = '';
  $('go').disabled = false;
  $('result').innerHTML = renderResult(r) + (r.error ? '' : '<p><button onclick="loadJob(JOB)">Next step &rarr;</button></p>');
  const st = await api('/api/state?job=' + encodeURIComponent(JOB));
  $('steps').innerHTML = st.steps.map((s, i) =>
    `<div class="${s.id === STEP ? 'sel' : ''}" onclick="loadJob(JOB,'${s.id}')">${s.done ? '&#10003;' : '&nbsp;&nbsp;'} ${i + 1}. ${esc(s.title)}<span class="sys">${esc(s.system)}</span></div>`).join('');
}
listJobs();
</script></body></html>
"""


def main():
    RUNS.mkdir(exist_ok=True)
    print(f"SolutionView console on http://localhost:{PORT}  (org: {sfapi.ORG}, {instance_url()})")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
