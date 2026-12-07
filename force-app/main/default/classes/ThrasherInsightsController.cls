/**
 * Read models for the Thrasher demo: the customer's "My Project" view and the CFO cockpit.
 *
 * External (portal) users always see their own account, whatever id the page passes;
 * the billing records they need aren't shared to Experience Cloud users, so reads for
 * them run in the without-sharing Reader, bounded to that one account.
 */
public with sharing class ThrasherInsightsController {

    static final String WAITING = 'Waiting for Milestone Accomplishment';
    static final String READY = 'Ready for Invoicing';

    // ------------------------------------------------------------------ My Project

    public class Milestone {
        @AuraEnabled public String name;
        @AuraEnabled public String kind;
        @AuraEnabled public Decimal amount;
        @AuraEnabled public String status;
        @AuraEnabled public Boolean isChangeOrder;
    }

    public class Scope {
        @AuraEnabled public String productId;
        @AuraEnabled public String name;
        @AuraEnabled public Decimal soldQuantity;
        @AuraEnabled public Decimal quantity;
        @AuraEnabled public Decimal contract;
        @AuraEnabled public Decimal changeOrders;
        @AuraEnabled public Decimal invoiced;
        @AuraEnabled public Decimal paid;
        @AuraEnabled public Decimal owes;
        @AuraEnabled public Decimal dueNow;
        @AuraEnabled public String workOrderNumber;
        @AuraEnabled public String workOrderStatus;
        @AuraEnabled public List<Milestone> milestones = new List<Milestone>();
    }

    public class InvoiceRow {
        @AuraEnabled public String id;
        @AuraEnabled public String documentNumber;
        @AuraEnabled public Date invoiceDate;
        @AuraEnabled public Date dueDate;
        @AuraEnabled public Decimal total;
        @AuraEnabled public Decimal balance;
        @AuraEnabled public String label;
        @AuraEnabled public Boolean isPastDue;
    }

    public class PaymentRow {
        @AuraEnabled public String paymentNumber;
        @AuraEnabled public Date paymentDate;
        @AuraEnabled public Decimal amount;
        @AuraEnabled public String method;
    }

    public class JobSummary {
        @AuraEnabled public Boolean hasJob = false;
        @AuraEnabled public String accountId;
        @AuraEnabled public String accountName;
        @AuraEnabled public String address;
        @AuraEnabled public String quoteNumber;
        @AuraEnabled public Date signedDate;
        @AuraEnabled public Boolean sameDaySigning = false;
        @AuraEnabled public Boolean specialFinancing = false;
        @AuraEnabled public String financingPlan;
        @AuraEnabled public String stage;
        @AuraEnabled public Integer stageIndex;
        @AuraEnabled public Decimal contract = 0;
        @AuraEnabled public Decimal invoiced = 0;
        @AuraEnabled public Decimal paid = 0;
        @AuraEnabled public Decimal owes = 0;
        @AuraEnabled public Decimal dueNow = 0;
        @AuraEnabled public Decimal notYetBilled = 0;
        @AuraEnabled public List<Scope> scopes = new List<Scope>();
        @AuraEnabled public List<InvoiceRow> invoices = new List<InvoiceRow>();
        @AuraEnabled public List<PaymentRow> payments = new List<PaymentRow>();
        @AuraEnabled public Datetime refreshedAt;
        @AuraEnabled public String pendingRequestId;
        @AuraEnabled public String lastRequestId;
        @AuraEnabled public String lastMessage;
    }

    public static final List<String> STAGES = new List<String>{
        'Signed', 'Deposit Paid', 'Installation', 'Final Invoice', 'Paid in Full'
    };
    public static final String PAID_PREFIX = 'Payment received';

    /**
     * Internal users get the live view. Portal licenses can't read orders, billing schedules
     * or payments, so a portal user gets the last snapshot plus a pending refresh request;
     * poll getPortalUpdate with pendingRequestId for the fresh view.
     */
    @AuraEnabled
    public static JobSummary getJobSummary(Id accountId) {
        Id target = resolveAccount(accountId);
        if (target == null) { return new JobSummary(); }
        if (isInternal()) {
            JobSummary live = new Reader().job(target);
            live.refreshedAt = System.now();
            return live;
        }
        JobSummary js = new Reader().snapshot(target);
        js.pendingRequestId = publish(target, 'Refresh', null, null);
        return js;
    }

    @AuraEnabled
    public static JobSummary getPortalUpdate(String requestId) {
        Id target = resolveAccount(null);
        if (target == null || String.isBlank(requestId)) { return null; }
        JobSummary js = new Reader().snapshot(target);
        return js.lastRequestId == requestId ? js : null;
    }

    /**
     * Pay an open invoice. The org has no card gateway, so this records an externally
     * processed card payment and applies it to the invoice's open lines, the same records a
     * gateway-backed Payment Sheet would leave. From the portal it is queued as a request.
     */
    @AuraEnabled
    public static JobSummary payInvoice(Id accountId, Id invoiceId, Decimal amount) {
        Id target = resolveAccount(accountId);
        if (target == null) { throw new AuraHandledException('No customer account for this user.'); }
        if (isInternal()) {
            new Reader().pay(target, invoiceId, amount);
            JobSummary live = new Reader().job(target);
            live.refreshedAt = System.now();
            live.lastMessage = PAID_PREFIX;
            return live;
        }
        new Reader().openBalance(target, invoiceId);
        JobSummary js = new Reader().snapshot(target);
        js.pendingRequestId = publish(target, 'Pay', invoiceId, amount);
        return js;
    }

    /** Subscriber for Thrasher_Portal_Request__e; runs as the internal user in its subscriber config. */
    public static void handleRequests(List<Thrasher_Portal_Request__e> requests) {
        Reader r = new Reader();
        Map<Id, Thrasher_Portal_Request__e> lastByAccount = new Map<Id, Thrasher_Portal_Request__e>();
        Map<Id, String> messageByAccount = new Map<Id, String>();
        for (Thrasher_Portal_Request__e req : requests) {
            Id accountId = req.Account_Id__c;
            if (req.Action__c == 'Pay') {
                try {
                    Decimal paid = r.pay(accountId, req.Invoice_Id__c, req.Amount__c);
                    messageByAccount.put(accountId, PAID_PREFIX + ': $' + String.valueOf(paid.setScale(2)) + ' applied. Thank you!');
                } catch (Exception e) {
                    messageByAccount.put(accountId, ('Payment not taken: ' + e.getMessage()).left(255));
                }
            }
            lastByAccount.put(accountId, req);
            EventBus.TriggerContext.currentContext().setResumeCheckpoint(req.ReplayId);
        }
        for (Id accountId : lastByAccount.keySet()) {
            r.saveSnapshot(accountId, lastByAccount.get(accountId).Request_Id__c, messageByAccount.get(accountId));
        }
    }

    static String publish(Id accountId, String action, Id invoiceId, Decimal amount) {
        String requestId = UserInfo.getUserId() + '-' + String.valueOf(Crypto.getRandomLong()).replace('-', '');
        Database.SaveResult sr = EventBus.publish(new Thrasher_Portal_Request__e(
            Account_Id__c = accountId, Action__c = action, Invoice_Id__c = invoiceId,
            Amount__c = amount, Request_Id__c = requestId.left(40)));
        if (!sr.isSuccess()) { throw new AuraHandledException('Could not reach billing. Try again.'); }
        return requestId.left(40);
    }

    static Boolean isInternal() {
        return UserInfo.getUserType() == 'Standard';
    }

    static Id resolveAccount(Id requested) {
        if (isInternal()) {
            if (requested != null) { return requested; }
            List<Account> demo = [SELECT Id FROM Account WHERE Name = 'Henderson Residence' LIMIT 1];
            return demo.isEmpty() ? null : demo[0].Id;
        }
        List<User> me = [SELECT Contact.AccountId FROM User WHERE Id = :UserInfo.getUserId()];
        return me.isEmpty() || me[0].Contact == null ? null : me[0].Contact.AccountId;
    }

    without sharing class Reader {

        JobSummary job(Id accountId) {
            JobSummary js = new JobSummary();
            Account acct = [SELECT Id, Name, BillingStreet, BillingCity, BillingState, BillingPostalCode
                            FROM Account WHERE Id = :accountId];
            js.accountId = acct.Id;
            js.accountName = acct.Name;
            js.address = acct.BillingStreet + ', ' + acct.BillingCity + ', ' + acct.BillingState + ' ' + acct.BillingPostalCode;

            List<OrderItem> items = [
                SELECT Id, OrderId, Order.QuoteId, Order.EffectiveDate, Order.CreatedDate, Product2Id, Product2.Name,
                       Quantity, TotalPrice
                FROM OrderItem
                WHERE Order.AccountId = :accountId AND Order.Status = 'Activated'
                  AND Product2.StockKeepingUnit LIKE 'THR-%' AND Product2.StockKeepingUnit != 'THR-CARE'
                ORDER BY Order.CreatedDate, OrderItemNumber
                LIMIT 200
            ];
            if (items.isEmpty()) { return js; }
            js.hasJob = true;

            Id originalQuoteId;
            Set<Id> itemIds = new Set<Id>();
            Map<Id, Scope> scopeByProduct = new Map<Id, Scope>();
            Map<Id, Id> productByRef = new Map<Id, Id>();
            Set<Id> amendmentRefs = new Set<Id>();
            for (OrderItem oi : items) {
                itemIds.add(oi.Id);
                productByRef.put(oi.Id, oi.Product2Id);
                if (originalQuoteId == null) {
                    originalQuoteId = oi.Order.QuoteId;
                    js.signedDate = oi.Order.EffectiveDate;
                }
                Scope s = scopeByProduct.get(oi.Product2Id);
                if (s == null) {
                    s = new Scope();
                    s.productId = oi.Product2Id;
                    s.name = oi.Product2.Name;
                    s.soldQuantity = oi.Quantity;
                    s.quantity = 0; s.contract = 0; s.changeOrders = 0; s.invoiced = 0; s.paid = 0; s.dueNow = 0;
                    scopeByProduct.put(oi.Product2Id, s);
                } else {
                    s.changeOrders += oi.TotalPrice == null ? 0 : oi.TotalPrice;
                    amendmentRefs.add(oi.Id);
                }
                s.quantity += oi.Quantity == null ? 0 : oi.Quantity;
                s.contract += oi.TotalPrice == null ? 0 : oi.TotalPrice;
            }
            for (OrderItemDetail d : [SELECT Id, OrderItemId FROM OrderItemDetail WHERE OrderItemId IN :itemIds]) {
                productByRef.put(d.Id, productByRef.get(d.OrderItemId));
                if (amendmentRefs.contains(d.OrderItemId)) { amendmentRefs.add(d.Id); }
            }

            if (originalQuoteId != null) {
                for (Quote q : [SELECT QuoteNumber, Thrasher_Same_Day_Signing__c, Thrasher_Special_Financing__c,
                                       Thrasher_Financing_Plan__c FROM Quote WHERE Id = :originalQuoteId]) {
                    js.quoteNumber = q.QuoteNumber;
                    js.sameDaySigning = q.Thrasher_Same_Day_Signing__c;
                    js.specialFinancing = q.Thrasher_Special_Financing__c;
                    js.financingPlan = q.Thrasher_Financing_Plan__c;
                }
            }

            Set<Id> refIds = productByRef.keySet();
            Map<Id, Id> productByGroup = new Map<Id, Id>();
            Map<Id, Id> productByPlan = new Map<Id, Id>();
            Set<Id> changeOrderPlans = new Set<Id>();
            for (BillingSchedule bs : [SELECT Id, ReferenceEntityItemId, BillingScheduleGroupId, BillingMilestonePlanId
                                       FROM BillingSchedule WHERE ReferenceEntityItemId IN :refIds]) {
                Id productId = productByRef.get(bs.ReferenceEntityItemId);
                if (bs.BillingScheduleGroupId != null) { productByGroup.put(bs.BillingScheduleGroupId, productId); }
                if (bs.BillingMilestonePlanId != null) {
                    productByPlan.put(bs.BillingMilestonePlanId, productId);
                    if (amendmentRefs.contains(bs.ReferenceEntityItemId)) { changeOrderPlans.add(bs.BillingMilestonePlanId); }
                }
            }
            Set<Id> planIds = productByPlan.keySet();
            for (BillingMilestonePlanItem m : [SELECT Name, MilestoneType, MilestoneAmount, Status, BillingMilestonePlanId
                                               FROM BillingMilestonePlanItem WHERE BillingMilestonePlanId IN :planIds
                                               ORDER BY CreatedDate, CommencementDate NULLS LAST]) {
                Milestone ms = new Milestone();
                ms.name = m.Name;
                ms.kind = m.MilestoneType;
                ms.amount = m.MilestoneAmount;
                ms.status = m.Status;
                ms.isChangeOrder = changeOrderPlans.contains(m.BillingMilestonePlanId);
                scopeByProduct.get(productByPlan.get(m.BillingMilestonePlanId)).milestones.add(ms);
                if (m.Status == WAITING || m.Status == READY) {
                    js.notYetBilled += m.MilestoneAmount == null ? 0 : m.MilestoneAmount;
                }
            }

            // Lines are joined on the schedule group: applying a credit memo can clear a line's
            // BillingScheduleId. Change-order credits are counted where they land (as credit
            // memo applications), not as the negative line that produced the credit memo.
            Set<Id> groupIds = productByGroup.keySet();
            Map<Id, Invoice> invoices = new Map<Id, Invoice>();
            Map<Id, Id> productByInvoiceLine = new Map<Id, Id>();
            Map<Id, Set<String>> scopesByInvoice = new Map<Id, Set<String>>();
            for (InvoiceLine il : [SELECT Id, InvoiceId, ChargeAmount, Balance, BillingScheduleGroupId, Invoice.DocumentNumber,
                                          Invoice.InvoiceDate, Invoice.DueDate, Invoice.TotalAmountWithTax, Invoice.Balance
                                   FROM InvoiceLine WHERE BillingScheduleGroupId IN :groupIds AND Invoice.Status = 'Posted'
                                     AND ChargeAmount > 0]) {
                Id productId = productByGroup.get(il.BillingScheduleGroupId);
                productByInvoiceLine.put(il.Id, productId);
                Scope s = scopeByProduct.get(productId);
                s.invoiced += il.ChargeAmount == null ? 0 : il.ChargeAmount;
                invoices.put(il.InvoiceId, il.Invoice);
                if (!scopesByInvoice.containsKey(il.InvoiceId)) { scopesByInvoice.put(il.InvoiceId, new Set<String>()); }
                scopesByInvoice.get(il.InvoiceId).add(s.name);
            }
            Set<Id> invoiceLineIds = productByInvoiceLine.keySet();
            for (PaymentLineInvoiceLine a : [SELECT Amount, Type, InvoiceLineId FROM PaymentLineInvoiceLine
                                             WHERE InvoiceLineId IN :invoiceLineIds]) {
                Decimal amt = a.Amount == null ? 0 : a.Amount;
                scopeByProduct.get(productByInvoiceLine.get(a.InvoiceLineId)).paid += a.Type == 'Unapplied' ? -amt : amt;
            }
            for (CreditMemoLineInvoiceLine c : [SELECT Amount, Type, InvoiceLineId FROM CreditMemoLineInvoiceLine
                                                WHERE InvoiceLineId IN :invoiceLineIds]) {
                Decimal amt = c.Amount == null ? 0 : c.Amount;
                scopeByProduct.get(productByInvoiceLine.get(c.InvoiceLineId)).invoiced -= c.Type == 'Unapplied' ? -amt : amt;
            }

            for (WorkOrder wo : [SELECT WorkOrderNumber, Status, Thrasher_Order_Product__r.Product2Id FROM WorkOrder
                                 WHERE Thrasher_Order_Product__c IN :itemIds]) {
                Scope s = scopeByProduct.get(wo.Thrasher_Order_Product__r.Product2Id);
                if (s != null) { s.workOrderNumber = wo.WorkOrderNumber; s.workOrderStatus = wo.Status; }
            }

            Boolean allInstalled = true;
            Boolean anyInstalled = false;
            for (Scope s : scopeByProduct.values()) {
                s.owes = s.contract - s.paid;
                s.dueNow = s.invoiced - s.paid;
                js.contract += s.contract;
                js.invoiced += s.invoiced;
                js.paid += s.paid;
                js.dueNow += s.dueNow;
                Boolean done = s.workOrderStatus == 'Completed' || s.workOrderStatus == 'Closed';
                allInstalled &= done;
                anyInstalled |= done;
                js.scopes.add(s);
            }
            js.owes = js.contract - js.paid;

            Date today = Date.today();
            List<Invoice> sorted = invoices.values();
            for (Invoice inv : sorted) {
                if (inv.TotalAmountWithTax < 0) { continue; }
                InvoiceRow r = new InvoiceRow();
                r.id = inv.Id;
                r.documentNumber = inv.DocumentNumber;
                r.invoiceDate = inv.InvoiceDate;
                r.dueDate = inv.DueDate;
                r.total = inv.TotalAmountWithTax;
                r.balance = inv.Balance;
                r.isPastDue = inv.Balance > 0 && inv.DueDate != null && inv.DueDate < today;
                List<String> names = new List<String>(scopesByInvoice.get(inv.Id));
                names.sort();
                r.label = String.join(names, ', ');
                js.invoices.add(r);
            }

            for (Payment p : [SELECT PaymentNumber, EffectiveDate, Amount, Comments FROM Payment
                              WHERE AccountId = :accountId AND Status = 'Processed' ORDER BY EffectiveDate]) {
                PaymentRow pr = new PaymentRow();
                pr.paymentNumber = p.PaymentNumber;
                pr.paymentDate = p.EffectiveDate == null ? null : p.EffectiveDate.date();
                pr.amount = p.Amount;
                pr.method = p.Comments;
                js.payments.add(pr);
            }

            if (allInstalled && js.owes <= 0.005) { js.stageIndex = 4; }
            else if (allInstalled) { js.stageIndex = 3; }
            else if (anyInstalled) { js.stageIndex = 2; }
            else if (js.paid > 0) { js.stageIndex = 1; }
            else { js.stageIndex = 0; }
            js.stage = STAGES[js.stageIndex];
            return js;
        }

        JobSummary snapshot(Id accountId) {
            List<Thrasher_Project_Snapshot__c> s = [
                SELECT Payload__c, Refreshed_At__c, Last_Request_Id__c, Last_Message__c
                FROM Thrasher_Project_Snapshot__c WHERE Account__c = :accountId LIMIT 1
            ];
            if (s.isEmpty() || String.isBlank(s[0].Payload__c)) {
                JobSummary empty = new JobSummary();
                empty.accountId = accountId;
                return empty;
            }
            JobSummary js = (JobSummary) JSON.deserialize(s[0].Payload__c, JobSummary.class);
            js.refreshedAt = s[0].Refreshed_At__c;
            js.lastRequestId = s[0].Last_Request_Id__c;
            js.lastMessage = s[0].Last_Message__c;
            return js;
        }

        void saveSnapshot(Id accountId, String requestId, String message) {
            JobSummary js = job(accountId);
            List<Thrasher_Project_Snapshot__c> s = [
                SELECT Id FROM Thrasher_Project_Snapshot__c WHERE Account__c = :accountId LIMIT 1
            ];
            Thrasher_Project_Snapshot__c rec = s.isEmpty()
                ? new Thrasher_Project_Snapshot__c(Account__c = accountId)
                : s[0];
            rec.Payload__c = JSON.serialize(js);
            rec.Refreshed_At__c = System.now();
            rec.Last_Request_Id__c = requestId;
            rec.Last_Message__c = message;
            upsert rec;
        }

        List<InvoiceLine> openBalance(Id accountId, Id invoiceId) {
            List<InvoiceLine> open = [
                SELECT Id, Balance FROM InvoiceLine
                WHERE InvoiceId = :invoiceId AND Invoice.BillingAccountId = :accountId
                  AND Invoice.Status = 'Posted' AND Balance > 0
                ORDER BY Name
            ];
            if (open.isEmpty()) { throw new AuraHandledException('This invoice has nothing left to pay.'); }
            return open;
        }

        Decimal pay(Id accountId, Id invoiceId, Decimal amount) {
            List<InvoiceLine> open = openBalance(accountId, invoiceId);
            Decimal openTotal = 0;
            for (InvoiceLine l : open) { openTotal += l.Balance; }
            Decimal toPay = amount == null || amount <= 0 || amount > openTotal ? openTotal : amount;
            Payment p = new Payment(
                AccountId = accountId, Amount = toPay, Status = 'Processed', Type = 'Sale',
                ProcessingMode = 'External', EffectiveDate = System.now(),
                GatewayRefNumber = 'PORTAL-' + String.valueOf(System.now().getTime()),
                Comments = 'Card payment from customer portal');
            insert p;
            Decimal remaining = toPay;
            for (InvoiceLine l : open) {
                if (remaining <= 0) { break; }
                Decimal amt = Math.min(remaining, l.Balance);
                ConnectApi.PaymentLineApplyRequest req = new ConnectApi.PaymentLineApplyRequest();
                req.amount = amt.doubleValue();
                req.appliedToId = l.Id;
                req.comments = 'Customer portal payment';
                req.effectiveDate = System.now();
                ConnectApi.PaymentsBilling.applyPaymentLine(req, p.Id);
                remaining -= amt;
            }
            return toPay;
        }
    }

    // ------------------------------------------------------------------ CFO cockpit

    public class Bucket {
        @AuraEnabled public String label;
        @AuraEnabled public Decimal amount = 0;
        @AuraEnabled public Integer count = 0;
        Bucket(String label) { this.label = label; }
    }

    public class AccountRow {
        @AuraEnabled public String accountId;
        @AuraEnabled public String accountName;
        @AuraEnabled public Decimal balance;
        @AuraEnabled public Integer daysPastDue;
        @AuraEnabled public Date oldestDue;
    }

    public class CfoMetrics {
        @AuraEnabled public Decimal openAr = 0;
        @AuraEnabled public Decimal pastDue = 0;
        @AuraEnabled public Decimal readyToBill = 0;
        @AuraEnabled public Decimal notYetBillable = 0;
        @AuraEnabled public Decimal depositsHeld = 0;
        @AuraEnabled public Decimal billed90 = 0;
        @AuraEnabled public Decimal collected30 = 0;
        @AuraEnabled public Decimal dso = 0;
        @AuraEnabled public Decimal dailyBilling = 0;
        @AuraEnabled public Decimal annualRate = 7;
        @AuraEnabled public Decimal monthlyCostOfAr = 0;
        @AuraEnabled public Integer openJobs = 0;
        @AuraEnabled public Integer jobsAwaitingCloseout = 0;
        @AuraEnabled public List<Bucket> aging = new List<Bucket>();
        @AuraEnabled public List<AccountRow> pastDueAccounts = new List<AccountRow>();
    }

    @AuraEnabled
    public static CfoMetrics getCfoMetrics(Decimal annualRatePercent) {
        CfoMetrics m = new CfoMetrics();
        if (annualRatePercent != null && annualRatePercent > 0) { m.annualRate = annualRatePercent; }
        Date today = Date.today();
        List<Bucket> buckets = new List<Bucket>{
            new Bucket('Current'), new Bucket('1-30'), new Bucket('31-60'), new Bucket('61-90'), new Bucket('90+')
        };
        Map<Id, AccountRow> byAccount = new Map<Id, AccountRow>();
        for (Invoice inv : [SELECT Balance, DueDate, BillingAccountId, BillingAccount.Name FROM Invoice
                            WHERE Status = 'Posted' AND Balance > 0 LIMIT 5000]) {
            m.openAr += inv.Balance;
            Integer late = inv.DueDate == null ? 0 : inv.DueDate.daysBetween(today);
            Bucket b = late <= 0 ? buckets[0] : late <= 30 ? buckets[1] : late <= 60 ? buckets[2] : late <= 90 ? buckets[3] : buckets[4];
            b.amount += inv.Balance;
            b.count++;
            if (late > 0) {
                m.pastDue += inv.Balance;
                AccountRow r = byAccount.get(inv.BillingAccountId);
                if (r == null) {
                    r = new AccountRow();
                    r.accountId = inv.BillingAccountId;
                    r.accountName = inv.BillingAccount.Name;
                    r.balance = 0;
                    r.daysPastDue = 0;
                    byAccount.put(inv.BillingAccountId, r);
                }
                r.balance += inv.Balance;
                if (late > r.daysPastDue) { r.daysPastDue = late; r.oldestDue = inv.DueDate; }
            }
        }
        m.aging = buckets;
        List<AccountRow> rows = byAccount.values();
        // Largest balance first.
        for (Integer i = 0; i < rows.size(); i++) {
            for (Integer j = i + 1; j < rows.size(); j++) {
                if (rows[j].balance > rows[i].balance) { AccountRow t = rows[i]; rows[i] = rows[j]; rows[j] = t; }
            }
        }
        for (Integer i = 0; i < Math.min(8, rows.size()); i++) { m.pastDueAccounts.add(rows[i]); }

        for (AggregateResult ar : [SELECT Status s, SUM(MilestoneAmount) amt FROM BillingMilestonePlanItem
                                   WHERE Status IN (:WAITING, :READY) GROUP BY Status]) {
            Decimal amt = (Decimal) ar.get('amt');
            if ((String) ar.get('s') == READY) { m.readyToBill = amt; } else { m.notYetBillable = amt; }
        }
        for (AggregateResult ar : [SELECT SUM(TotalAmountWithTax) amt FROM Invoice
                                   WHERE Status = 'Posted' AND InvoiceDate = LAST_N_DAYS:90]) {
            m.billed90 = ar.get('amt') == null ? 0 : (Decimal) ar.get('amt');
        }
        for (AggregateResult ar : [SELECT SUM(Amount) amt FROM Payment
                                   WHERE Status = 'Processed' AND EffectiveDate = LAST_N_DAYS:30]) {
            m.collected30 = ar.get('amt') == null ? 0 : (Decimal) ar.get('amt');
        }
        m.dailyBilling = m.billed90 > 0 ? (m.billed90 / 90).setScale(2) : 0;
        m.dso = m.dailyBilling > 0 ? (m.openAr / m.dailyBilling).setScale(1) : 0;
        m.monthlyCostOfAr = (m.openAr * m.annualRate / 100 / 12).setScale(2);

        Set<Id> openOrders = new Set<Id>();
        Set<Id> awaiting = new Set<Id>();
        for (WorkOrder wo : [SELECT Status, Thrasher_Order_Product__r.OrderId FROM WorkOrder
                             WHERE Thrasher_Order_Product__c != null LIMIT 5000]) {
            Boolean done = wo.Status == 'Completed' || wo.Status == 'Closed';
            if (!done) {
                openOrders.add(wo.Thrasher_Order_Product__r.OrderId);
                awaiting.add(wo.Thrasher_Order_Product__r.OrderId);
            }
        }
        m.openJobs = openOrders.size();
        m.jobsAwaitingCloseout = awaiting.size();

        // Deposits already invoiced on scopes whose completion milestone is still waiting.
        Set<Id> waitingPlans = new Set<Id>();
        for (BillingMilestonePlanItem i : [SELECT BillingMilestonePlanId FROM BillingMilestonePlanItem
                                           WHERE MilestoneType = 'Event' AND Status = :WAITING LIMIT 5000]) {
            waitingPlans.add(i.BillingMilestonePlanId);
        }
        for (AggregateResult ar : [SELECT SUM(MilestoneAmount) amt FROM BillingMilestonePlanItem
                                   WHERE MilestoneType = 'Date' AND Status = 'Invoiced'
                                   AND BillingMilestonePlanId IN :waitingPlans]) {
            m.depositsHeld = ar.get('amt') == null ? 0 : (Decimal) ar.get('amt');
        }
        return m;
    }

    public class DsoPoint {
        @AuraEnabled public Date weekOf;
        @AuraEnabled public Decimal dso;
        @AuraEnabled public Decimal openAr;
        @AuraEnabled public Decimal pastDue;
        @AuraEnabled public Decimal dailyBilling;
        @AuraEnabled public String source;
        @AuraEnabled public String note;
    }

    public static Date weekOf(Date d) {
        // 1900-01-01 was a Monday; independent of the user's locale start of week.
        Integer offset = Math.mod(Date.newInstance(1900, 1, 1).daysBetween(d), 7);
        return d.addDays(-offset);
    }

    public static Thrasher_DSO_Snapshot__c captureWeek() {
        CfoMetrics m = getCfoMetrics(null);
        Date wk = weekOf(Date.today());
        Thrasher_DSO_Snapshot__c snap = new Thrasher_DSO_Snapshot__c(
            Week_Of__c = wk,
            Week_Key__c = String.valueOf(wk),
            DSO__c = m.dso,
            Open_AR__c = m.openAr,
            Past_Due__c = m.pastDue,
            Daily_Billing__c = m.dailyBilling,
            Collected_30__c = m.collected30,
            Source__c = 'Captured'
        );
        upsert snap Week_Key__c;
        return snap;
    }

    @AuraEnabled
    public static List<DsoPoint> getDsoTrend(Integer weeks) {
        Integer n = weeks == null || weeks <= 0 ? 26 : Math.min(weeks, 104);
        List<DsoPoint> out = new List<DsoPoint>();
        List<Thrasher_DSO_Snapshot__c> rows = [
            SELECT Week_Of__c, DSO__c, Open_AR__c, Past_Due__c, Daily_Billing__c, Source__c, Note__c
            FROM Thrasher_DSO_Snapshot__c ORDER BY Week_Of__c DESC LIMIT :n
        ];
        for (Integer i = rows.size() - 1; i >= 0; i--) {
            Thrasher_DSO_Snapshot__c r = rows[i];
            DsoPoint p = new DsoPoint();
            p.weekOf = r.Week_Of__c;
            p.dso = r.DSO__c;
            p.openAr = r.Open_AR__c;
            p.pastDue = r.Past_Due__c;
            p.dailyBilling = r.Daily_Billing__c;
            p.source = r.Source__c;
            p.note = r.Note__c;
            out.add(p);
        }
        return out;
    }

    @AuraEnabled
    public static List<DsoPoint> captureDsoSnapshot(Integer weeks) {
        captureWeek();
        return getDsoTrend(weeks);
    }
}
